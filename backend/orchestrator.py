from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from backend import db
from backend.agents import AgentRuntime
from backend.config import settings
from backend.providers import OpenAICompatibleProvider

PLANNER_SYSTEM = """You are the permanent Orca AI Main Agent Manager.
Analyze the development request and create a concrete execution plan.
Create expertise for this request dynamically; do not select from a fixed profession list.
Return ONLY JSON:
{"summary":"...","agents":[{"name":"...","role":"...","expertise":"...","instructions":"..."}],
"tasks":[{"title":"...","description":"...","agent":"exact agent name","depends_on":["earlier task title"]}]}
Every task must reference an agent. Prefer independent tasks for separate agents, then an integration/verification task with explicit dependencies.
Do not invent repository facts."""

_cancel_events: dict[str, threading.Event] = {}
_pause_events: dict[str, threading.Event] = {}
_cancel_lock = threading.Lock()


def request_pause(run_id: str) -> bool:
    with _cancel_lock:
        _pause_events.setdefault(run_id, threading.Event()).set()
    return True


def resume_run(run_id: str) -> bool:
    with _cancel_lock:
        _pause_events.setdefault(run_id, threading.Event()).clear()
    return True


def _wait_if_paused(run_id: str, cancel: threading.Event) -> None:
    while True:
        with _cancel_lock:
            paused = _pause_events.get(run_id)
        if paused is None or not paused.is_set():
            return
        if cancel.is_set():
            raise InterruptedError("Run cancelled while paused.")
        time.sleep(0.1)


def request_cancel(run_id: str) -> bool:
    with _cancel_lock:
        event = _cancel_events.setdefault(run_id, threading.Event())
        event.set()
        return True


class Orchestrator:
    def __init__(self, provider: OpenAICompatibleProvider | None = None,
                 runtime: AgentRuntime | None = None, max_workers: int | None = None,
                 max_retries: int = 1):
        self.provider = provider or OpenAICompatibleProvider()
        self.runtime = runtime or AgentRuntime(self.provider)
        self.max_workers = max_workers or min(settings.max_agents, 8)
        self.max_retries = max(0, max_retries)

    @staticmethod
    def _extract_json(content: str) -> dict[str, Any]:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.I)
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Manager did not return a JSON object.")
        return json.loads(cleaned[start:end + 1])

    def plan(self, run_id: str, request: str) -> dict[str, Any]:
        response = self.provider.chat([
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": request},
        ])
        plan = self._extract_json(response.get("content") or "")
        agents, tasks = plan.get("agents", []), plan.get("tasks", [])
        if not agents or not tasks:
            raise ValueError("A development plan must create at least one agent and one task.")
        if len(agents) > settings.max_agents:
            raise ValueError(f"Planner proposed {len(agents)} agents; maximum is {settings.max_agents}.")
        agent_ids: dict[str, str] = {}
        for item in agents:
            for key in ("name", "role", "expertise", "instructions"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError(f"Invalid agent definition: missing {key}.")
            if item["name"] in agent_ids:
                raise ValueError(f"Duplicate agent name: {item['name']}")
            agent_ids[item["name"]] = db.create_agent(run_id, item)
        task_ids: dict[str, str] = {}
        for item in tasks:
            if item.get("agent") not in agent_ids:
                raise ValueError(f"Task references unknown agent: {item.get('agent')}")
            if not item.get("title") or not item.get("description"):
                raise ValueError("Every task requires a title and description.")
            if item["title"] in task_ids:
                raise ValueError(f"Duplicate task title: {item['title']}")
            task_ids[item["title"]] = db.create_task(run_id, item, agent_ids[item["agent"]])
        known_titles = set(task_ids)
        for item in tasks:
            unknown = set(item.get("depends_on", [])) - known_titles
            if unknown:
                raise ValueError(f"Unknown task dependencies: {sorted(unknown)}")
        plan["agent_ids"], plan["task_ids"] = agent_ids, task_ids
        run_record = db.get("runs", run_id) or {}
        plan["request_revision"] = run_record.get("request_revision", 1)
        db.update("runs", run_id, plan_json=json.dumps(plan), status="awaiting_approval")
        db.add_event(run_id, "plan_ready", {"summary": plan.get("summary", ""), "request_revision": plan["request_revision"]})
        return plan

    def _execute_one(self, run_id: str, task: dict[str, Any], cancel: threading.Event) -> tuple[str, str]:
        agent = db.get("agents", task["agent_id"])
        if agent is None:
            raise RuntimeError(f"Assigned agent not found: {task['agent_id']}")
        last_error = ""
        for attempt in range(self.max_retries + 1):
            if cancel.is_set():
                raise InterruptedError("Run cancellation requested.")
            db.update("tasks", task["id"], status="running", error=None)
            db.update("agents", agent["id"], status="working")
            db.add_message(run_id, "manager", agent["id"], "task_assignment",
                           f"Assigned task: {task['title']} (attempt {attempt + 1})")
            db.add_event(run_id, "task_assigned", {"task_id": task["id"], "agent_id": agent["id"], "attempt": attempt + 1})
            try:
                result = self.runtime.execute(run_id, agent, task)
                if cancel.is_set():
                    raise InterruptedError("Run cancellation requested.")
                db.update("tasks", task["id"], status="completed", result=result, error=None)
                db.update("agents", agent["id"], status="idle")
                db.add_message(run_id, agent["id"], None, "task_result", result)
                return task["title"], result
            except InterruptedError:
                db.update("tasks", task["id"], status="cancelled")
                db.update("agents", agent["id"], status="cancelled")
                raise
            except Exception as exc:
                last_error = str(exc)
                db.add_message(run_id, agent["id"], "manager", "task_retry" if attempt < self.max_retries else "task_failure",
                               f"{task['title']}: {last_error}")
                if attempt >= self.max_retries:
                    db.update("tasks", task["id"], status="failed", error=last_error)
                    db.update("agents", agent["id"], status="failed")
                    raise
        raise RuntimeError(last_error)

    def evaluate(self, request: str, plan: dict[str, Any]) -> dict[str, Any]:
        task_rows = plan.get("task_results", [])
        response = self.provider.chat([
            {"role": "system", "content": (
                "You are the Orca Main Manager's independent integration reviewer. "
                "Judge whether the requested development work is complete based on task reports. "
                "Return ONLY JSON: {\"approved\":true|false,\"summary\":\"...\","
                "\"checks\":[\"...\"],\"issues\":[\"...\"]}. Do not claim tests ran unless reports say so."
            )},
            {"role": "user", "content": json.dumps({"request": request, "plan": plan.get("summary"),
                                                    "task_results": task_rows,
                                                    "workspace_files": plan.get("workspace_files", []),
                                                    "workspace_snapshot": plan.get("workspace_snapshot", {})})},
        ])
        evaluation = self._extract_json(response.get("content") or "")
        if not isinstance(evaluation.get("approved"), bool):
            raise ValueError("Manager evaluation must include a boolean approved field.")
        evaluation.setdefault("summary", "")
        evaluation.setdefault("checks", [])
        evaluation.setdefault("issues", [])
        return evaluation

    def run(self, run_id: str, request: str, await_approval: bool = False, approved: bool = False) -> None:
        cancel = threading.Event()
        with _cancel_lock:
            cancel = _cancel_events.setdefault(run_id, cancel)
            _pause_events.setdefault(run_id, threading.Event())
        try:
            if cancel.is_set():
                raise InterruptedError("Run cancelled before execution started.")
            if approved:
                run_record = db.get("runs", run_id)
                if not run_record or run_record.get("status") != "awaiting_approval" or not run_record.get("plan_json"):
                    raise ValueError("A persisted plan awaiting approval is required.")
                plan = json.loads(run_record["plan_json"])
                db.update("runs", run_id, status="running")
                db.add_event(run_id, "plan_approved", {"request_revision": run_record.get("request_revision", 1)})
            else:
                plan = self.plan(run_id, request)
                if await_approval:
                    if cancel.is_set():
                        raise InterruptedError("Run cancelled during planning.")
                    return
                db.update("runs", run_id, status="running")
                db.add_event(run_id, "plan_auto_approved", {"request_revision": plan.get("request_revision", 1)})
            pending = {task["id"]: task for task in db.list_for_run("tasks", run_id) if task["status"] != "superseded"}
            completed_titles: set[str] = set()
            results: dict[str, str] = {}
            with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="orca-agent") as pool:
                while pending:
                    if cancel.is_set():
                        raise InterruptedError("Run cancelled by user.")
                    _wait_if_paused(run_id, cancel)
                    if cancel.is_set():
                        raise InterruptedError("Run cancelled by user.")
                    ready = [task for task in pending.values()
                             if all(dep in completed_titles for dep in task["depends_on"])]
                    if not ready:
                        raise RuntimeError("Task dependency cycle or unresolved dependency detected.")
                    # Avoid running two tasks assigned to the same agent at once.
                    batch, used_agents = [], set()
                    for task in ready:
                        if task["agent_id"] not in used_agents:
                            batch.append(task)
                            used_agents.add(task["agent_id"])
                    futures = {pool.submit(self._execute_one, run_id, task, cancel): task for task in batch}
                    errors: list[BaseException] = []
                    for future in as_completed(futures):
                        task = futures[future]
                        try:
                            title, result = future.result()
                            completed_titles.add(title)
                            results[title] = result
                            del pending[task["id"]]
                        except BaseException as exc:
                            errors.append(exc)
                            cancel.set()
                    if errors:
                        raise errors[0]
            _wait_if_paused(run_id, cancel)
            if cancel.is_set():
                raise InterruptedError("Run cancelled before manager review.")
            plan["task_results"] = [{"title": title, "result": value} for title, value in results.items()]
            # The Manager receives a filesystem manifest from the actual run workspace,
            # not just agent claims, before approving the integrated result.
            from backend.workspace import Workspace
            runtime_workspace = getattr(self.runtime, "workspace", None)
            workspace_root = runtime_workspace.root if runtime_workspace is not None else settings.workspace_root
            run_record = db.get("runs", run_id) or {}
            from backend.workspace import workspace_root_for_run
            verified_workspace = Workspace(workspace_root_for_run(run_id, run_record.get("project_id"), workspace_root))
            plan["workspace_files"] = verified_workspace.list_files()
            plan["workspace_snapshot"] = {
                path: verified_workspace.read_file(path)[:8000]
                for path in plan["workspace_files"][:20]
            }
            evaluation = self.evaluate(request, plan)
            _wait_if_paused(run_id, cancel)
            if cancel.is_set():
                raise InterruptedError("Run cancelled during manager review.")
            db.add_event(run_id, "manager_evaluation", {"approved": evaluation["approved"], "summary": evaluation.get("summary", "")})
            report = {"summary": plan.get("summary", ""), "evaluation": evaluation,
                      "tasks": db.list_for_run("tasks", run_id), "agents": db.list_for_run("agents", run_id)}
            if not evaluation["approved"]:
                db.update("runs", run_id, status="failed", result=json.dumps(report),
                          error="Manager evaluation did not approve the integrated result.")
                db.add_event(run_id, "manager_rejected_result", {"evaluation": evaluation})
            else:
                db.update("runs", run_id, status="completed", result=json.dumps(report), error=None)
                db.add_event(run_id, "run_completed", {"evaluation": evaluation})
        except InterruptedError as exc:
            for task in db.list_for_run("tasks", run_id):
                if task["status"] in {"pending", "running"}:
                    db.update("tasks", task["id"], status="cancelled", error=str(exc))
            for agent in db.list_for_run("agents", run_id):
                if agent["status"] in {"idle", "working"}:
                    db.update("agents", agent["id"], status="cancelled")
            db.update("runs", run_id, status="cancelled", error=str(exc))
            db.add_event(run_id, "run_cancelled", {"reason": str(exc)})
        except Exception as exc:
            db.update("runs", run_id, status="failed", error=str(exc))
            db.add_event(run_id, "run_failed", {"error": str(exc)})
            raise
        finally:
            with _cancel_lock:
                _cancel_events.pop(run_id, None)
                _pause_events.pop(run_id, None)
