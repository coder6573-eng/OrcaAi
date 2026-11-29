from __future__ import annotations

import json
import re
from typing import Any

from backend import db
from backend.agents import AgentRuntime
from backend.config import settings
from backend.providers import OpenAICompatibleProvider


PLANNER_SYSTEM = """You are the permanent Orca AI Main Agent Manager.
Analyze the development request and create a concrete execution plan.
Create only the expertise needed for this request; agent roles must be invented for the current task,
not selected from a fixed profession list. Keep the team small and tasks independently actionable.
Return ONLY valid JSON with this shape:
{"summary":"...","agents":[{"name":"...","role":"...","expertise":"...","instructions":"..."}],
"tasks":[{"title":"...","description":"...","agent":"exact agent name","depends_on":["earlier task title"]}]}
Every task must reference an agent name from agents. Include implementation, integration and verification work where appropriate.
Limit the plan to the requested scope. Do not invent repository facts."""


class Orchestrator:
    def __init__(self, provider: OpenAICompatibleProvider | None = None,
                 runtime: AgentRuntime | None = None):
        self.provider = provider or OpenAICompatibleProvider()
        self.runtime = runtime or AgentRuntime(self.provider)

    @staticmethod
    def _extract_json(content: str) -> dict[str, Any]:
        cleaned = re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", content.strip(), flags=re.I)
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Planner did not return a JSON plan.")
        return json.loads(cleaned[start:end + 1])

    def plan(self, run_id: str, request: str) -> dict[str, Any]:
        response = self.provider.chat([
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": request},
        ])
        plan = self._extract_json(response.get("content") or "")
        agents, tasks = plan.get("agents", []), plan.get("tasks", [])
        if not agents or not tasks:
            raise ValueError("Planner must return at least one agent and one task.")
        if len(agents) > settings.max_agents:
            raise ValueError(f"Planner proposed {len(agents)} agents; maximum is {settings.max_agents}.")
        agent_ids: dict[str, str] = {}
        for item in agents:
            for key in ("name", "role", "expertise", "instructions"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError(f"Invalid agent definition: missing {key}.")
            agent_ids[item["name"]] = db.create_agent(run_id, item)
        task_ids: dict[str, str] = {}
        for item in tasks:
            if item.get("agent") not in agent_ids:
                raise ValueError(f"Task references unknown agent: {item.get('agent')}")
            if not item.get("title") or not item.get("description"):
                raise ValueError("Every task requires a title and description.")
            task_ids[item["title"]] = db.create_task(run_id, item, agent_ids[item["agent"]])
        plan["agent_ids"], plan["task_ids"] = agent_ids, task_ids
        db.update("runs", run_id, plan_json=json.dumps(plan), status="running")
        return plan

    def run(self, run_id: str, request: str) -> None:
        try:
            plan = self.plan(run_id, request)
            pending = {task["id"]: task for task in db.list_for_run("tasks", run_id)}
            completed_titles: set[str] = set()
            while pending:
                ready = [task for task in pending.values()
                         if all(dep in completed_titles for dep in task["depends_on"])]
                if not ready:
                    raise RuntimeError("Task dependency cycle or unresolved dependency detected.")
                for task in ready:
                    agent = db.get("agents", task["agent_id"])
                    db.update("tasks", task["id"], status="running")
                    db.update("agents", agent["id"], status="working")
                    db.add_message(run_id, "manager", agent["id"], "task_assignment", f"Assigned: {task['title']}")
                    try:
                        result = self.runtime.execute(run_id, agent, task)
                    except Exception as task_error:
                        db.update("tasks", task["id"], status="failed", error=str(task_error))
                        db.update("agents", agent["id"], status="failed")
                        db.add_message(run_id, agent["id"], "manager", "task_failure", str(task_error))
                        raise
                    db.update("tasks", task["id"], status="completed", result=result)
                    db.update("agents", agent["id"], status="idle")
                    db.add_message(run_id, agent["id"], None, "task_result", result)
                    completed_titles.add(task["title"])
                    del pending[task["id"]]
            report = {"summary": plan.get("summary", ""), "tasks": db.list_for_run("tasks", run_id),
                      "agents": db.list_for_run("agents", run_id)}
            db.update("runs", run_id, status="completed", result=json.dumps(report))
        except Exception as exc:
            db.update("runs", run_id, status="failed", error=str(exc))
            raise
