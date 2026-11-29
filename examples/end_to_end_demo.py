"""Run a deterministic, no-API-key demonstration of Orca's multi-agent workflow.

Run from the repository root:
    python examples/end_to_end_demo.py
"""
from __future__ import annotations

import json
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

from backend import db
import backend.orchestrator as orchestrator_module
from backend.orchestrator import Orchestrator
from backend.workspace import Workspace


class DemoProvider:
    def chat(self, messages, tools=None):
        if "permanent Orca AI Main Agent Manager" in messages[0]["content"]:
            return {"content": json.dumps({
                "summary": "Create a two-file calculator.",
                "agents": [
                    {"name": "Arithmetic specialist", "role": "Implements arithmetic",
                     "expertise": "Python functions", "instructions": "Create the arithmetic module."},
                    {"name": "Interface specialist", "role": "Builds public interface",
                     "expertise": "Python module integration", "instructions": "Create the calculator interface."}
                ],
                "tasks": [
                    {"title": "Write arithmetic module", "description": "Create arithmetic.py with add().",
                     "agent": "Arithmetic specialist", "depends_on": []},
                    {"title": "Write calculator interface", "description": "Create calculator.py importing add().",
                     "agent": "Interface specialist", "depends_on": []}
                ]
            })}
        review = json.loads(messages[1]["content"])
        files = set(review.get("workspace_files", []))
        approved = {"arithmetic.py", "calculator.py"}.issubset(files)
        return {"content": json.dumps({
            "approved": approved,
            "summary": "Reviewed the observed workspace files and agent reports.",
            "checks": [f"Observed files: {sorted(files)}"],
            "issues": [] if approved else ["Expected files were not found."]
        })}


class DemoRuntime:
    def __init__(self, root: Path):
        self.root = root
        self.ready = threading.Barrier(2)

    def execute(self, run_id, agent, task):
        # Both tasks must reach this barrier together: it proves parallel dispatch.
        self.ready.wait(timeout=5)
        run = db.get("runs", run_id)
        project = db.get_project(run["project_id"])
        workspace = Workspace(self.root / "projects" / project["workspace_key"],
                              project_id=run["project_id"], run_id=run_id)
        if task["title"] == "Write arithmetic module":
            path, source = "arithmetic.py", "def add(a, b):\n    return a + b\n"
        else:
            path, source = "calculator.py", (
                "from arithmetic import add\n\n"
                "def calculate(a, b):\n    return add(a, b)\n"
            )
        workspace.write_file(path, source, owner_id=agent["id"])
        db.add_message(run_id, agent["id"], None, "handoff", f"Created {path}")
        return f"Created {path}"


def main():
    with tempfile.TemporaryDirectory(prefix="orca-demo-") as temporary:
        root = Path(temporary)
        workspace_root = root / "workspaces"
        db.settings = SimpleNamespace(database_path=root / "orca.db")
        orchestrator_module.settings = SimpleNamespace(max_agents=8, workspace_root=workspace_root)
        db.initialize()

        request = "Build a small Python calculator with separate arithmetic and interface modules."
        run_id = db.create_run(request)
        orchestrator = Orchestrator(provider=DemoProvider(), runtime=DemoRuntime(workspace_root), max_workers=2)
        orchestrator.run(run_id, request)

        run = db.get("runs", run_id)
        agents = db.list_for_run("agents", run_id)
        tasks = db.list_for_run("tasks", run_id)
        messages = db.list_for_run("messages", run_id)
        project = db.get_project(run["project_id"])
        files = Workspace(workspace_root / "projects" / project["workspace_key"]).list_files()

        print(f"Run: {run_id}")
        print(f"Status: {run['status']}")
        print("Dynamically created agents:")
        for agent in agents:
            print(f"  - {agent['name']} ({agent['role']})")
        print("Tasks:")
        for task in tasks:
            print(f"  - {task['title']}: {task['status']}")
        print(f"Collaboration messages: {len(messages)}")
        print(f"Files written: {files}")
        print(f"Manager evaluation: {json.loads(run['result'])['evaluation']}")
        if run["status"] != "completed":
            raise SystemExit(run.get("error") or "Demo did not complete successfully.")


if __name__ == "__main__":
    main()
