from __future__ import annotations

import json
from typing import Any

from backend import db
from backend.config import settings
from backend.providers import OpenAICompatibleProvider
from backend.workspace import TOOL_DEFINITIONS, Workspace


class AgentRuntime:
    def __init__(self, provider: OpenAICompatibleProvider | None = None,
                 workspace: Workspace | None = None):
        self.provider = provider or OpenAICompatibleProvider()
        self.workspace = workspace or Workspace()

    def _dispatch(self, name: str, arguments: dict[str, Any]) -> str:
        if name == "list_files":
            return json.dumps(self.workspace.list_files(arguments.get("path", ".")))
        if name == "read_file":
            return self.workspace.read_file(arguments["path"])
        if name == "write_file":
            return self.workspace.write_file(arguments["path"], arguments["content"])
        if name == "run_command":
            return self.workspace.run_command(arguments["command"])
        raise ValueError(f"Unknown tool: {name}")

    def execute(self, run_id: str, agent: dict[str, Any], task: dict[str, Any]) -> str:
        shared = db.get_knowledge(run_id)
        shared_text = "\n".join(f"- {item['key']}: {item['value']}" for item in shared) or "(none yet)"
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": agent["instructions"] + (
                "\nYou are one member of a software engineering team. Use tools to inspect and modify "
                "the actual project workspace. Never claim an operation succeeded unless its tool result "
                "confirms it. Respect the task scope.\nShared project knowledge:\n" + shared_text)},
            {"role": "user", "content": f"Task: {task['title']}\n\n{task['description']}\n\n"
                                         "Complete the task in the workspace. Report files changed, tests run, "
                                         "results, and blockers."},
        ]
        for _ in range(settings.max_tool_rounds):
            response = self.provider.chat(messages, TOOL_DEFINITIONS)
            calls = response.get("tool_calls") or []
            if not calls:
                return response.get("content") or "Agent returned no textual result."
            messages.append(response)
            for call in calls:
                fn = call.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                    output = self._dispatch(fn.get("name", ""), args)
                except Exception as exc:
                    output = f"Tool error: {exc}"
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": str(output)[:12000]})
        raise RuntimeError(f"Agent exceeded the {settings.max_tool_rounds}-round tool limit.")
