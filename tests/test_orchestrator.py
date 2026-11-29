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
        workspace = Workspace(self.root / run_id)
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
    workspace = workspace_root / run_id

    assert run["status"] == "completed"
    assert len(agents) == 2
    assert {task["status"] for task in tasks} == {"completed"}
    assert (workspace / "arithmetic.py").is_file()
    assert (workspace / "calculator.py").is_file()
    assert len([message for message in messages if message["kind"] == "handoff"]) == 2
    assert json.loads(run["result"])["evaluation"]["approved"] is True


def test_workspace_rejects_other_agents_overwriting_owned_file(tmp_path):
    workspace = Workspace(tmp_path)
    workspace.write_file("shared.py", "value = 1\n", owner_id="agent-a")
    try:
        workspace.write_file("shared.py", "value = 2\n", owner_id="agent-b")
    except Exception as exc:
        assert "ownership conflict" in str(exc)
    else:
        raise AssertionError("A second agent must not overwrite a file owned by another agent.")
    assert workspace.read_file("shared.py") == "value = 1\n"
