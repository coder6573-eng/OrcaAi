from __future__ import annotations

import inspect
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
from backend.workspace import Workspace

PLANNER_SYSTEM = """You are the permanent Orca AI Main Agent Manager.
Analyze the development request and create a concrete execution plan.
Create expertise for this request dynamically; do not select from a fixed profession list.
Return ONLY JSON:
{"summary":"...","agents":[{"name":"...","role":"...","expertise":"...","instructions":"..."}],
"tasks":[{"title":"...","description":"...","agent":"exact agent name","depends_on":["earlier task title"],"max_attempts":2}]}
Every task must reference an agent. Prefer independent tasks for separate agents, then integration/verification tasks with explicit dependencies.
Do not invent repository facts."""

_controls: dict[str, dict[str, threading.Event]] = {}
_control_lock = threading.RLock()


def _control(run_id: str) -> dict[str, threading.Event]:
    with _control_lock:
        return _controls.setdefault(run_id, {"cancel": threading.Event(), "pause": threading.Event()})


def request_cancel(run_id: str) -> bool:
    _control(run_id)["cancel"].set()
    db.append_event(run_id, "cancellation_requested", {})
    return True


def request_pause(run_id: str) -> bool:
    _control(run_id)["pause"].set()
    db.update("runs", run_id, pause_requested=1, status="paused")
    db.append_event(run_id, "pause_requested", {})
    return True


def request_resume(run_id: str) -> bool:
    control = _control(run_id)
    if control["cancel"].is_set():
        return False
    control["pause"].clear()
    db.update("runs", run_id, pause_requested=0, status="running")
    db.append_event(run_id, "resumed", {})
    return True


def _emit(run_id: str, event_type: str, **payload: Any) -> None:
    db.append_event(run_id, event_type, payload)


class Orchestrator:
    def __init__(self, provider: OpenAICompatibleProvider | None = None,
                 runtime: AgentRuntime | None = None, max_workers: int | None = None,
                 max_retries: int = 1):
        self.provider = provider or OpenAICompatibleProvider()
        self.runtime = runtime or AgentRuntime(self.provider)
        self.max_workers = max(1, min(max_workers or settings.max_agents, settings.max_agents, 8))
        self.max_retries = max(0, min(max_retries, 4))

    @staticmethod
    def _extract_json(content: str) -> dict[str, Any]:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.I)
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Manager did not return a JSON object.")
        parsed = json.loads(cleaned[start:end + 1])
        if not isinstance(parsed, dict):
            raise ValueError("Manager response must be a JSON object.")
        return parsed

    def plan(self, run_id: str, request: str) -> dict[str, Any]:
        response = self.provider.chat([
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": request},
        ])
        plan = self._extract_json(response.get("content") or "")
        run_record = db.get("runs", run_id) or {}
        plan["request_revision"] = run_record.get("request_revision", 1)
        agent_ids, task_ids = db.save_plan(run_id, plan)
        plan["agent_ids"], plan["task_ids"] = agent_ids, task_ids
        db.update("runs", run_id, plan_json=json.dumps(plan), status="running")
        _emit(run_id, "plan_created", agents=len(agent_ids), tasks=len(task_ids), summary=plan.get("summary", ""))
        for agent in db.list_for_run("agents", run_id):
            _emit(run_id, "agent_created", agent_id=agent["id"], name=agent["name"], role=agent["role"])
        for task in db.list_for_run("tasks", run_id):
            _emit(run_id, "task_created", task_id=task["id"], title=task["title"], agent_id=task["agent_id"])
        return plan

    @staticmethod
    def _wait_for_control(run_id: str, control: dict[str, threading.Event]) -> None:
        while control["pause"].is_set():
            if control["cancel"].is_set():
                raise InterruptedError("Run cancelled while paused.")
            db.update("runs", run_id, status="paused", pause_requested=1)
            time.sleep(0.1)
        if control["cancel"].is_set():
            raise InterruptedError("Run cancellation requested.")
        run = db.get("runs", run_id)
        if run and run.get("pause_requested"):
            db.update("runs", run_id, status="paused")
            control["pause"].set()
            return Orchestrator._wait_for_control(run_id, control)

    def _execute_runtime(self, run_id: str, agent: dict[str, Any], task: dict[str, Any],
                         control: dict[str, threading.Event]) -> str:
        execute = self.runtime.execute
        parameters = inspect.signature(execute).parameters
        kwargs = {}
        if "cancel_event" in parameters:
            kwargs["cancel_event"] = control["cancel"]
        if "pause_event" in parameters:
            kwargs["pause_event"] = control["pause"]
        return execute(run_id, agent, task, **kwargs)

    def _execute_one(self, run_id: str, task: dict[str, Any],
                     control: dict[str, threading.Event]) -> tuple[str, str]:
        agent = db.get("agents", task["agent_id"])
        if agent is None:
            raise RuntimeError(f"Assigned agent not found: {task['agent_id']}")
        max_attempts = min(max(1, int(task.get("max_attempts", self.max_retries + 1))), 5)
        for attempt in range(max_attempts):
            self._wait_for_control(run_id, control)
            db.update("tasks", task["id"], status="running", error=None, attempts=attempt + 1)
            db.update("agents", agent["id"], status="working")
            db.add_message(run_id, "manager", agent["id"], "task_assignment",
                           f"Assigned task: {task['title']} (attempt {attempt + 1}/{max_attempts})")
            _emit(run_id, "task_started", task_id=task["id"], agent_id=agent["id"], attempt=attempt + 1)
            try:
                result = self._execute_runtime(run_id, agent, task, control)
                self._wait_for_control(run_id, control)
                db.update("tasks", task["id"], status="completed", result=result, error=None)
                db.update("agents", agent["id"], status="idle")
                db.add_message(run_id, agent["id"], None, "task_result", result)
                _emit(run_id, "task_completed", task_id=task["id"], agent_id=agent["id"], result=result)
                return task["title"], result
            except InterruptedError:
                db.update("tasks", task["id"], status="cancelled", error="Cancelled")
                db.update("agents", agent["id"], status="cancelled")
                _emit(run_id, "task_cancelled", task_id=task["id"], agent_id=agent["id"])
                raise
            except Exception as exc:
                db.add_message(run_id, agent["id"], "manager",
                               "task_retry" if attempt + 1 < max_attempts else "task_failure",
                               f"{task['title']}: {exc}")
                _emit(run_id, "task_attempt_failed", task_id=task["id"], attempt=attempt + 1,
                      retrying=attempt + 1 < max_attempts, error=str(exc))
                if attempt + 1 >= max_attempts:
                    db.update("tasks", task["id"], status="failed", error=str(exc))
                    db.update("agents", agent["id"], status="failed")
                    _emit(run_id, "task_failed", task_id=task["id"], agent_id=agent["id"], error=str(exc))
                    raise
        raise RuntimeError("Task exhausted its retry budget.")

    def evaluate(self, request: str, plan: dict[str, Any]) -> dict[str, Any]:
        response = self.provider.chat([
            {"role": "system", "content": (
                "You are the Orca Main Manager's independent integration reviewer. Inspect the task reports "
                "and actual workspace file contents. Approve only if the requested result is coherent and "
                "the evidence supports completion. Return ONLY JSON: "
                "{\"approved\":true|false,\"summary\":\"...\",\"checks\":[...],\"issues\":[...]}. "
                "Never claim tests ran unless evidence says so."
            )},
            {"role": "user", "content": json.dumps({
                "request": request, "plan": plan.get("summary"),
                "task_results": plan.get("task_results", []),
                "workspace_files": plan.get("workspace_files", []),
                "workspace_snapshot": plan.get("workspace_snapshot", {})
            })},
        ])
        evaluation = self._extract_json(response.get("content") or "")
        if not isinstance(evaluation.get("approved"), bool):
            raise ValueError("Manager evaluation must include a boolean approved field.")
        if not isinstance(evaluation.get("summary", ""), str):
            raise ValueError("Manager evaluation summary must be text.")
        if not isinstance(evaluation.get("checks", []), list) or not isinstance(evaluation.get("issues", []), list):
            raise ValueError("Manager evaluation checks and issues must be arrays.")
        evaluation.setdefault("summary", "")
        evaluation.setdefault("checks", [])
        evaluation.setdefault("issues", [])
        return evaluation

    def run(self, run_id: str, request: str, await_approval: bool = False, approved: bool = False) -> None:
        control = _control(run_id)
        _emit(run_id, "run_started", request=request)
        try:
            self._wait_for_control(run_id, control)
            if approved:
                run_record = db.get("runs", run_id)
                if not run_record or run_record.get("status") not in {"running", "paused"} or not run_record.get("plan_json"):
                    raise ValueError("A persisted plan awaiting approval is required.")
                plan = json.loads(run_record["plan_json"])
                _emit(run_id, "plan_approved", request_revision=run_record.get("request_revision", 1))
            else:
                plan = self.plan(run_id, request)
                if await_approval:
                    if control["cancel"].is_set():
                        raise InterruptedError("Run cancelled during planning.")
                    db.update("runs", run_id, status="awaiting_approval")
                    _emit(run_id, "plan_awaiting_approval", request_revision=plan.get("request_revision", 1))
                    return
                db.update("runs", run_id, status="running")
                _emit(run_id, "plan_auto_approved")
            pending = {task["id"]: task for task in db.list_for_run("tasks", run_id)
                       if task["status"] != "superseded"}
            completed_titles: set[str] = set()
            results: dict[str, str] = {}
            with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="orca-agent") as pool:
                while pending:
                    self._wait_for_control(run_id, control)
                    ready = [task for task in pending.values()
                             if all(dep in completed_titles for dep in task["depends_on"])]
                    if not ready:
                        unresolved = {task["title"]: task["depends_on"] for task in pending.values()}
                        raise RuntimeError(f"No runnable tasks; unresolved dependency graph: {unresolved}")
                    batch, used_agents = [], set()
                    for task in ready:
                        if task["agent_id"] not in used_agents:
                            batch.append(task)
                            used_agents.add(task["agent_id"])
                    futures = {pool.submit(self._execute_one, run_id, task, control): task for task in batch}
                    errors: list[BaseException] = []
                    for future in as_completed(futures):
                        task = futures[future]
                        try:
                            title, result = future.result()
                            completed_titles.add(title)
                            results[title] = result
                            pending.pop(task["id"], None)
                        except BaseException as exc:
                            errors.append(exc)
                            control["cancel"].set()
                    if errors:
                        substantive = [error for error in errors if not isinstance(error, InterruptedError)]
                        raise (substantive or errors)[0]
            self._wait_for_control(run_id, control)
            run = db.get("runs", run_id)
            project = db.get_project(run["project_id"])
            workspace = Workspace(settings.workspace_root / "projects" / project["workspace_key"],
                                  project_id=run["project_id"], run_id=run_id)
            plan["task_results"] = [{"title": title, "result": result} for title, result in results.items()]
            plan["workspace_files"] = workspace.list_files()
            plan["workspace_snapshot"] = {path: workspace.read_file(path)[:8000]
                                          for path in plan["workspace_files"][:30]}
            evaluation = self.evaluate(request, plan)
            report = {"summary": plan.get("summary", ""), "evaluation": evaluation,
                      "workspace_files": plan["workspace_files"],
                      "tasks": db.list_for_run("tasks", run_id),
                      "agents": db.list_for_run("agents", run_id)}
            if evaluation["approved"]:
                for agent in db.list_for_run("agents", run_id):
                    if agent["status"] == "idle":
                        db.update("agents", agent["id"], status="completed")
                db.update("runs", run_id, status="completed", result=json.dumps(report), error=None)
                _emit(run_id, "manager_evaluation", evaluation=evaluation)
                _emit(run_id, "run_completed", result=report)
            else:
                db.update("runs", run_id, status="failed", result=json.dumps(report),
                          error="Manager evaluation rejected the integrated result.")
                _emit(run_id, "manager_evaluation", evaluation=evaluation)
                _emit(run_id, "run_failed", error="Manager evaluation rejected the integrated result.")
        except InterruptedError as exc:
            for task in db.list_for_run("tasks", run_id):
                if task["status"] in {"pending", "running"}:
                    db.update("tasks", task["id"], status="cancelled", error=str(exc))
            for agent in db.list_for_run("agents", run_id):
                if agent["status"] in {"created", "idle", "working"}:
                    db.update("agents", agent["id"], status="cancelled")
            db.update("runs", run_id, status="cancelled", error=str(exc), pause_requested=0)
            _emit(run_id, "run_cancelled", reason=str(exc))
        except Exception as exc:
            for task in db.list_for_run("tasks", run_id):
                if task["status"] == "pending":
                    db.update("tasks", task["id"], status="blocked", error="Blocked by another task failure.")
            for agent in db.list_for_run("agents", run_id):
                if agent["status"] in {"created", "idle", "working"}:
                    db.update("agents", agent["id"], status="failed")
            db.update("runs", run_id, status="failed", error=str(exc), pause_requested=0)
            _emit(run_id, "run_failed", error=str(exc))
            raise
        finally:
            with _control_lock:
                _controls.pop(run_id, None)
