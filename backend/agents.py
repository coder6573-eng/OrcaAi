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

    def _dispatch(self, name: str, arguments: dict[str, Any], run_id: str,
                  agent: dict[str, Any]) -> str:
        # Each run has an isolated root; agents in the run share files with ownership checks.
        run_record = db.get("runs", run_id)
        project_id = run_record.get("project_id") if run_record else None
        from backend.workspace import workspace_root_for_run
        workspace = Workspace(workspace_root_for_run(run_id, project_id, self.workspace.root))
        if name == "list_files":
            return json.dumps(workspace.list_files(arguments.get("path", ".")))
        if name == "read_file":
            return workspace.read_file(arguments["path"])
        if name == "write_file":
            result = workspace.write_file(arguments["path"], arguments["content"], owner_id=agent["id"])
            db.add_event(run_id, "file_written", {"path": arguments["path"], "agent_id": agent["id"]})
            return result
        if name == "run_command":
            result = workspace.run_command(arguments["command"])
            db.add_event(run_id, "command_executed", {"command": arguments["command"], "result": result[:2000], "agent_id": agent["id"]})
            return result
        if name == "send_message":
            message_id = db.add_message(run_id, agent["id"], arguments.get("recipient_id"),
                                        arguments.get("kind", "discussion"), arguments["content"])
            return f"Message delivered to the shared collaboration log. id={message_id}"
        if name == "read_messages":
            return json.dumps(db.list_for_run("messages", run_id)[-100:])
        if name == "read_shared_knowledge":
            return json.dumps(db.get_knowledge(run_id))
        if name == "publish_knowledge":
            db.put_knowledge(run_id, arguments["key"], arguments["value"], agent["id"])
            return f"Published shared knowledge: {arguments['key']}"
        raise ValueError(f"Unknown tool: {name}")

    def execute(self, run_id: str, agent: dict[str, Any], task: dict[str, Any]) -> str:
        shared = db.get_knowledge(run_id)
        shared_text = "\n".join(f"- {item['key']}: {item['value']}" for item in shared) or "(none yet)"
        roster = db.list_for_run("agents", run_id)
        roster_text = "\n".join(
            f"- {item['name']} ({item['role']}), agent_id={item['id']}" for item in roster)
        history = db.list_for_run("messages", run_id)[-50:]
        history_text = "\n".join(
            f"{item['sender_id']} -> {item['recipient_id'] or 'team'} [{item['kind']}]: {item['content']}"
            for item in history) or "(no messages yet)"
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": agent["instructions"] + (
                "\nYou are one member of a software engineering team. You can message teammates, "
                "read the collaboration history and publish shared findings. Use tools to inspect and "
                "modify the actual project workspace. Never claim an operation succeeded unless its tool "
                "result confirms it. Respect the task scope.\nTeam roster:\n" + roster_text +
                "\nShared project knowledge:\n" + shared_text +
                "\nRecent collaboration history:\n" + history_text)},
            {"role": "user", "content": f"Task: {task['title']}\n\n{task['description']}\n\n"
                                         "Complete the task in the workspace. Coordinate with relevant teammates "
                                         "when interfaces or dependencies are unclear. Report files changed, "
                                         "tests run, results, and blockers."},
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
                    output = self._dispatch(fn.get("name", ""), args, run_id, agent)
                except Exception as exc:
                    output = f"Tool error: {exc}"
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": str(output)[:12000]})
        raise RuntimeError(f"Agent exceeded the {settings.max_tool_rounds}-round tool limit.")
