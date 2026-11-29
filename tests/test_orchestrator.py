import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from backend import db
import backend.orchestrator as orchestrator_module
from backend.orchestrator import Orchestrator
from backend.workspace import Workspace


class DemoProvider:
    def chat(self, messages, tools=None):
        if tools is not None:
            raise AssertionError("The demo runtime writes files directly for deterministic integration testing.")
        if "permanent Orca AI Main Agent Manager" in messages[0]["content"]:
            return {"content": json.dumps({
                "summary": "Build a tiny two-module calculator.",
                "agents": [
                    {"name": "Arithmetic specialist", "role": "Implements arithmetic",
                     "expertise": "Python functions", "instructions": "Implement arithmetic."},
                    {"name": "Interface specialist", "role": "Implements public interface",
                     "expertise": "Python module design", "instructions": "Implement interface."}
                ],
                "tasks": [
                    {"title": "Implement arithmetic", "description": "Create arithmetic.py.",
                     "agent": "Arithmetic specialist", "depends_on": []},
                    {"title": "Implement interface", "description": "Create calculator.py.",
                     "agent": "Interface specialist", "depends_on": []}
                ]
            })}
        review_input = json.loads(messages[1]["content"])
        observed = set(review_input.get("workspace_files", []))
        approved = {"arithmetic.py", "calculator.py"}.issubset(observed)
        return {"content": json.dumps({
            "approved": approved,
            "summary": "Manager checked the actual workspace manifest and task reports.",
            "checks": ["Two independent agent tasks completed",
                       f"Observed workspace files: {sorted(observed)}"],
            "issues": [] if approved else ["Expected integrated files are missing."]
        })}


class DemoRuntime:
    def __init__(self, root: Path):
        self.root = root
        self.barrier = threading.Barrier(2)
        self.elapsed = None

    def execute(self, run_id, agent, task):
        started = time.monotonic()
        self.barrier.wait(timeout=3)
        self.elapsed = time.monotonic() - started
        run = db.get("runs", run_id)
        project = db.get_project(run["project_id"])
        workspace = Workspace(self.root / "projects" / project["workspace_key"],
                               project_id=run["project_id"], run_id=run_id)
        filename = "arithmetic.py" if task["title"] == "Implement arithmetic" else "calculator.py"
        body = "def add(a, b):\n    return a + b\n" if filename == "arithmetic.py" else (
            "from arithmetic import add\n\ndef calculate(a, b):\n    return add(a, b)\n"
        )
        workspace.write_file(filename, body, owner_id=agent["id"])
        db.add_message(run_id, agent["id"], None, "handoff", f"Created {filename}")
        return f"Created {filename}"


def test_manager_runs_two_agents_in_parallel_and_evaluates(tmp_path, monkeypatch):
    workspace_root = tmp_path / "workspaces"
    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=tmp_path / "orca.db"))
    monkeypatch.setattr(orchestrator_module, "settings",
                        SimpleNamespace(max_agents=8, workspace_root=workspace_root))
    db.initialize()
    request = "Build a small calculator with arithmetic and interface modules."
    run_id = db.create_run(request)
    runtime = DemoRuntime(workspace_root)
    Orchestrator(provider=DemoProvider(), runtime=runtime, max_workers=2).run(run_id, request)

    run = db.get("runs", run_id)
    agents = db.list_for_run("agents", run_id)
    tasks = db.list_for_run("tasks", run_id)
    messages = db.list_for_run("messages", run_id)
    project = db.get_project(run["project_id"])
    workspace = workspace_root / "projects" / project["workspace_key"]

    assert run["status"] == "completed"
    assert len(agents) == 2
    assert {task["status"] for task in tasks} == {"completed"}
    assert (workspace / "arithmetic.py").is_file()
    assert (workspace / "calculator.py").is_file()
    assert len([message for message in messages if message["kind"] == "handoff"]) == 2
    assert json.loads(run["result"])["evaluation"]["approved"] is True


def test_workspace_rejects_other_agents_overwriting_owned_file(tmp_path):
    monkeypatch = __import__("pytest").MonkeyPatch()
    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=tmp_path / "ownership.db"))
    db.initialize()
    project_id = db.create_project("Ownership test")
    run_id = db.create_run("Create a shared file for ownership test.", project_id)
    workspace = Workspace(tmp_path / "project", project_id=project_id, run_id=run_id)
    workspace.write_file("shared.py", "value = 1\n", owner_id="agent-a")
    try:
        workspace.write_file("shared.py", "value = 2\n", owner_id="agent-b")
    except Exception as exc:
        assert "ownership conflict" in str(exc)
    else:
        raise AssertionError("A second agent must not overwrite a file owned by another agent.")
    assert workspace.read_file("shared.py") == "value = 1\n"
    monkeypatch.undo()



def _configure_test_environment(tmp_path, monkeypatch):
    workspace_root = tmp_path / "workspaces"
    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=tmp_path / "orca.db"))
    monkeypatch.setattr(orchestrator_module, "settings",
                        SimpleNamespace(max_agents=8, workspace_root=workspace_root))
    db.initialize()
    return workspace_root


def test_failed_agent_task_is_retried_once(tmp_path, monkeypatch):
    workspace_root = _configure_test_environment(tmp_path, monkeypatch)
    request = "Build a small calculator with arithmetic and interface modules."
    run_id = db.create_run(request)

    class FlakyRuntime:
        def __init__(self):
            self.attempts = {}

        def execute(self, run_id, agent, task):
            count = self.attempts.get(task["id"], 0) + 1
            self.attempts[task["id"]] = count
            if count == 1:
                raise RuntimeError("temporary simulated failure")
            filename = "arithmetic.py" if task["title"] == "Implement arithmetic" else "calculator.py"
            run = db.get("runs", run_id)
            project = db.get_project(run["project_id"])
            Workspace(workspace_root / "projects" / project["workspace_key"],
                      project_id=run["project_id"], run_id=run_id).write_file(
                          filename, "# generated\n", owner_id=agent["id"])
            return f"Created {filename} on attempt {count}"

    orchestrator = Orchestrator(provider=DemoProvider(), runtime=FlakyRuntime(), max_workers=2, max_retries=1)
    orchestrator.run(run_id, request)

    tasks = db.list_for_run("tasks", run_id)
    messages = db.list_for_run("messages", run_id)
    assert db.get("runs", run_id)["status"] == "completed"
    assert {task["status"] for task in tasks} == {"completed"}
    assert len([message for message in messages if message["kind"] == "task_retry"]) == 2


def test_active_run_can_be_cancelled(tmp_path, monkeypatch):
    import threading
    from backend.orchestrator import request_cancel

    workspace_root = _configure_test_environment(tmp_path, monkeypatch)
    request = "Build a small calculator with arithmetic and interface modules."
    run_id = db.create_run(request)
    started = threading.Event()
    release = threading.Event()

    class BlockingRuntime:
        def execute(self, run_id, agent, task, cancel_event=None):
            started.set()
            while cancel_event and not cancel_event.wait(0.02):
                release.wait(timeout=0.02)
            raise InterruptedError("Agent observed cancellation.")

    orchestrator = Orchestrator(provider=DemoProvider(), runtime=BlockingRuntime(), max_workers=2)
    worker = threading.Thread(target=orchestrator.run, args=(run_id, request))
    worker.start()
    assert started.wait(timeout=3)
    assert request_cancel(run_id) is True
    release.set()
    worker.join(timeout=5)

    assert not worker.is_alive()
    assert db.get("runs", run_id)["status"] == "cancelled"



def test_project_files_and_ownership_persist_across_runs(tmp_path, monkeypatch):
    workspace_root = _configure_test_environment(tmp_path, monkeypatch)
    project_id = db.create_project("Persistent project")
    first_run = db.create_run("Create the first project file safely.", project_id)
    first_agent = "agent-from-first-run"
    project = db.get_project(project_id)
    project_root = workspace_root / "projects" / project["workspace_key"]
    first_workspace = Workspace(project_root, project_id=project_id, run_id=first_run)
    first_workspace.write_file("src/core.py", "value = 1\n", owner_id=first_agent)

    second_run = db.create_run("Continue the same project in another run.", project_id)
    second_workspace = Workspace(project_root, project_id=project_id, run_id=second_run)
    assert second_workspace.read_file("src/core.py") == "value = 1\n"
    try:
        second_workspace.write_file("src/core.py", "value = 2\n", owner_id="agent-from-second-run")
    except Exception as exc:
        assert "ownership conflict" in str(exc)
    else:
        raise AssertionError("An active prior run's file ownership must be enforced across runs.")

    db.update("runs", first_run, status="completed")
    second_workspace.write_file("src/core.py", "value = 2\n", owner_id="agent-from-second-run")
    assert second_workspace.read_file("src/core.py") == "value = 2\n"


def test_dependency_cycle_is_rejected_before_partial_plan_persistence(tmp_path, monkeypatch):
    _configure_test_environment(tmp_path, monkeypatch)
    request = "Build a calculator with cyclic dependencies for validation."
    run_id = db.create_run(request)

    class CyclicProvider:
        def chat(self, messages, tools=None):
            return {"content": json.dumps({
                "summary": "Invalid cycle",
                "agents": [
                    {"name": "A", "role": "A", "expertise": "A", "instructions": "A"},
                    {"name": "B", "role": "B", "expertise": "B", "instructions": "B"}
                ],
                "tasks": [
                    {"title": "A task", "description": "A", "agent": "A", "depends_on": ["B task"]},
                    {"title": "B task", "description": "B", "agent": "B", "depends_on": ["A task"]}
                ]
            })}

    orchestrator = Orchestrator(provider=CyclicProvider(), runtime=DemoRuntime(tmp_path / "workspaces"))
    try:
        orchestrator.plan(run_id, request)
    except ValueError as exc:
        assert "cycle" in str(exc).lower()
    else:
        raise AssertionError("Dependency cycles must be rejected.")
    assert db.list_for_run("agents", run_id) == []
    assert db.list_for_run("tasks", run_id) == []



def test_pause_and_resume_cooperatively_controls_active_agents(tmp_path, monkeypatch):
    from backend.orchestrator import request_pause, request_resume

    workspace_root = _configure_test_environment(tmp_path, monkeypatch)
    request = "Build a small calculator with arithmetic and interface modules."
    run_id = db.create_run(request)
    started = threading.Event()
    paused = threading.Event()
    lock = threading.Lock()
    count = {"value": 0}

    class PausableRuntime:
        def execute(self, run_id, agent, task, cancel_event=None, pause_event=None):
            with lock:
                count["value"] += 1
                started.set()
            while pause_event and pause_event.is_set():
                paused.set()
                if cancel_event and cancel_event.is_set():
                    raise InterruptedError("Cancelled while paused.")
                time.sleep(0.01)
            run = db.get("runs", run_id)
            project = db.get_project(run["project_id"])
            filename = "arithmetic.py" if task["title"] == "Implement arithmetic" else "calculator.py"
            Workspace(workspace_root / "projects" / project["workspace_key"],
                      project_id=run["project_id"], run_id=run_id).write_file(
                          filename, "# resumed\n", owner_id=agent["id"])
            return f"Completed after resume: {filename}"

    worker = threading.Thread(
        target=Orchestrator(provider=DemoProvider(), runtime=PausableRuntime(), max_workers=2).run,
        args=(run_id, request))
    worker.start()
    assert started.wait(timeout=3)
    request_pause(run_id)
    assert paused.wait(timeout=3)
    assert db.get("runs", run_id)["status"] == "paused"
    assert request_resume(run_id) is True
    worker.join(timeout=5)

    assert not worker.is_alive()
    assert db.get("runs", run_id)["status"] == "completed"



def test_task_dependencies_execute_in_order(tmp_path, monkeypatch):
    workspace_root = _configure_test_environment(tmp_path, monkeypatch)
    request = "Build a two-step project where the interface depends on the core module."
    run_id = db.create_run(request)

    class DependencyProvider:
        def chat(self, messages, tools=None):
            if "permanent Orca AI Main Agent Manager" in messages[0]["content"]:
                return {"content": json.dumps({
                    "summary": "Two-step build.",
                    "agents": [
                        {"name": "Core", "role": "Core", "expertise": "Python", "instructions": "Core."},
                        {"name": "Interface", "role": "Interface", "expertise": "Python", "instructions": "Interface."}
                    ],
                    "tasks": [
                        {"title": "Build core", "description": "Build core module.", "agent": "Core",
                         "depends_on": []},
                        {"title": "Build interface", "description": "Build interface module.", "agent": "Interface",
                         "depends_on": ["Build core"]}
                    ]
                })}
            return {"content": json.dumps({"approved": True, "summary": "Verified.", "checks": [], "issues": []})}

    class OrderedRuntime:
        def __init__(self):
            self.order = []

        def execute(self, run_id, agent, task):
            self.order.append(task["title"])
            return task["title"] + " complete"

    runtime = OrderedRuntime()
    Orchestrator(provider=DependencyProvider(), runtime=runtime, max_workers=2).run(run_id, request)
    assert runtime.order == ["Build core", "Build interface"]
    assert db.get("runs", run_id)["status"] == "completed"


def test_exhausted_task_failure_blocks_dependents(tmp_path, monkeypatch):
    _configure_test_environment(tmp_path, monkeypatch)
    request = "Build two modules with a required first step."
    run_id = db.create_run(request)

    class FailingProvider:
        def chat(self, messages, tools=None):
            if "permanent Orca AI Main Agent Manager" in messages[0]["content"]:
                return {"content": json.dumps({
                    "summary": "Failure scenario.",
                    "agents": [
                        {"name": "Builder", "role": "Builder", "expertise": "Python", "instructions": "Build."},
                        {"name": "Integrator", "role": "Integrator", "expertise": "Python", "instructions": "Integrate."}
                    ],
                    "tasks": [
                        {"title": "Build dependency", "description": "First step.", "agent": "Builder",
                         "depends_on": [], "max_attempts": 1},
                        {"title": "Integrate dependent", "description": "Second step.", "agent": "Integrator",
                         "depends_on": ["Build dependency"], "max_attempts": 1}
                    ]
                })}
            return {"content": json.dumps({"approved": False, "summary": "Should not be reached.",
                                           "checks": [], "issues": ["Task failure"]})}

    class AlwaysFail:
        def execute(self, run_id, agent, task):
            raise RuntimeError("deliberate failure")

    try:
        Orchestrator(provider=FailingProvider(), runtime=AlwaysFail(), max_workers=2).run(run_id, request)
    except RuntimeError as exc:
        assert "deliberate failure" in str(exc)
    else:
        raise AssertionError("A task that exhausts its retry budget must fail the run.")

    tasks = {task["title"]: task for task in db.list_for_run("tasks", run_id)}
    assert db.get("runs", run_id)["status"] == "failed"
    assert tasks["Build dependency"]["status"] == "failed"
    assert tasks["Integrate dependent"]["status"] == "blocked"
