"""Run a deterministic, no-API-key demonstration of the real Orca AgentRuntime.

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
from backend.agents import AgentRuntime
from backend.orchestrator import Orchestrator
from backend.workspace import Workspace


class DemoProvider:
    def __init__(self):
        self.stages = {}
        self.lock = threading.Lock()
        self.read_barrier = threading.Barrier(2)

    def chat(self, messages, tools=None):
        system = messages[0]["content"]
        if tools is None and "permanent Orca AI Main Agent Manager" in system:
            return {"content": json.dumps({
                "summary": "Create a two-file calculator using two collaborating agents.",
                "agents": [
                    {"name": "Arithmetic specialist", "role": "Implements arithmetic",
                     "expertise": "Python arithmetic", "instructions": "ARITHMETIC_AGENT: write arithmetic.py."},
                    {"name": "Interface specialist", "role": "Builds public interface",
                     "expertise": "Python integration", "instructions": "INTERFACE_AGENT: write calculator.py."}
                ],
                "tasks": [
                    {"title": "Implement arithmetic", "description": "Write arithmetic.py with add(a, b).",
                     "agent": "Arithmetic specialist", "depends_on": []},
                    {"title": "Implement interface", "description": "Write calculator.py importing add.",
                     "agent": "Interface specialist", "depends_on": []}
                ]
            })}
        if tools is None and "independent integration reviewer" in system:
            review = json.loads(messages[1]["content"])
            files = set(review.get("workspace_files", []))
            source = review.get("workspace_snapshot", {})
            approved = ("arithmetic.py" in files and "calculator.py" in files
                        and "def add" in source.get("arithmetic.py", "")
                        and "from arithmetic import add" in source.get("calculator.py", ""))
            return {"content": json.dumps({
                "approved": approved,
                "summary": "Reviewed actual workspace files and import relationship.",
                "checks": [f"Observed files: {sorted(files)}"],
                "issues": [] if approved else ["Expected files or import relationship missing."]
            })}

        agent = "arithmetic" if "ARITHMETIC_AGENT" in system else "interface"
        with self.lock:
            stage = self.stages.get(agent, 0) + 1
            self.stages[agent] = stage
        if stage == 1:
            finding = "I will export add(a, b)." if agent == "arithmetic" else (
                "I will import add(a, b) from arithmetic."
            )
            return {"tool_calls": [{
                "id": f"{agent}-send", "type": "function",
                "function": {"name": "send_message", "arguments": json.dumps({
                    "recipient_id": None, "kind": "finding", "content": finding
                })}
            }]}
        if stage == 2:
            self.read_barrier.wait(timeout=5)
            return {"tool_calls": [{
                "id": f"{agent}-read", "type": "function",
                "function": {"name": "read_messages", "arguments": "{}"}
            }]}
        if stage == 3:
            findings = [m for m in json.loads(messages[-1]["content"]) if m["kind"] == "finding"]
            if len(findings) < 2:
                raise RuntimeError("Agents did not exchange findings.")
            if agent == "arithmetic":
                path, body = "arithmetic.py", "def add(a, b):\n    return a + b\n"
            else:
                path, body = "calculator.py", (
                    "from arithmetic import add\n\n"
                    "def calculate(a, b):\n    return add(a, b)\n"
                )
            return {"tool_calls": [{
                "id": f"{agent}-write", "type": "function",
                "function": {"name": "write_file", "arguments": json.dumps({
                    "path": path, "content": body
                })}
            }]}
        return {"content": f"{agent} completed its task after reading team findings."}


def main():
    with tempfile.TemporaryDirectory(prefix="orca-demo-") as temporary:
        root = Path(temporary)
        workspace_root = root / "workspace"
        db.settings = SimpleNamespace(database_path=root / "orca.db")
        orchestrator_module.settings = SimpleNamespace(max_agents=8, workspace_root=workspace_root)
        db.initialize()

        request = "Build a small Python calculator with separate arithmetic and interface modules."
        run_id = db.create_run(request)
        provider = DemoProvider()
        runtime = AgentRuntime(provider=provider, workspace=Workspace(workspace_root))
        Orchestrator(provider=provider, runtime=runtime, max_workers=2).run(run_id, request)

        run = db.get("runs", run_id)
        project = db.get_project(run["project_id"])
        workspace = Workspace(workspace_root / "projects" / project["workspace_key"])
        agents = db.list_for_run("agents", run_id)
        tasks = db.list_for_run("tasks", run_id)
        messages = db.list_for_run("messages", run_id)

        print(f"Run ID: {run_id}")
        print(f"Project ID: {run['project_id']}")
        print(f"Final status: {run['status']}")
        print("Dynamically created agents:")
        for agent in agents:
            print(f"  - {agent['name']} ({agent['role']}): {agent['status']}")
        print("Tasks:")
        for task in tasks:
            print(f"  - {task['title']}: {task['status']}")
        print(f"Agent findings exchanged: {len([m for m in messages if m['kind'] == 'finding'])}")
        print(f"Real project files: {workspace.list_files()}")
        print(f"Manager evaluation: {json.loads(run['result'])['evaluation']}")
        if run["status"] != "completed":
            raise SystemExit(run.get("error") or "Demo did not complete successfully.")


if __name__ == "__main__":
    main()
