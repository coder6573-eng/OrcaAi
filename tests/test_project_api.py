from dataclasses import replace
from pathlib import Path
import json

import pytest
from fastapi.testclient import TestClient

from backend import api, db
from backend.config import settings
from backend.agents import AgentRuntime
from backend.orchestrator import Orchestrator
from backend.workspace import Workspace, workspace_root_for_run


class QueueExecutor:
    def __init__(self):
        self.jobs = []

    def submit(self, fn, *args):
        self.jobs.append((fn, args))

    def run_next(self):
        fn, args = self.jobs.pop(0)
        return fn(*args)

    def shutdown(self, wait=False, cancel_futures=False):
        return None


class RuntimeProvider:
    """Deterministic model boundary; the real planner, AgentRuntime, tools and Workspace execute."""
    def chat(self, messages, tools=None):
        if tools is None:
            system = messages[0]["content"]
            if "permanent Orca AI Main Agent Manager" in system:
                return {"content": json.dumps({
                    "summary": "Create two project modules.",
                    "agents": [
                        {"name": "Module specialist", "role": "Writes a module", "expertise": "Python", "instructions": "Write the assigned module."},
                        {"name": "Test specialist", "role": "Writes a test module", "expertise": "Python tests", "instructions": "Write the assigned test module."}
                    ],
                    "tasks": [
                        {"title": "Create module", "description": "Create src/module.txt.", "agent": "Module specialist", "depends_on": []},
                        {"title": "Create test", "description": "Create tests/test_module.txt.", "agent": "Test specialist", "depends_on": []}
                    ]
                })}
            return {"content": json.dumps({
                "approved": bool(json.loads(messages[1]["content"]).get("workspace_files")),
                "summary": "Reviewed persisted task reports and the actual workspace manifest.",
                "checks": ["Actual workspace files were inspected."],
                "issues": []
            })}
        if any(message.get("role") == "tool" for message in messages):
            return {"role": "assistant", "content": "Workspace tool completed; result recorded."}
        user_message = next(message["content"] for message in messages if message["role"] == "user")
        filename = "src/module.txt" if "Create module" in user_message else "tests/test_module.txt"
        return {"role": "assistant", "tool_calls": [{
            "id": "tool-write-" + filename.replace("/", "-"),
            "type": "function",
            "function": {"name": "write_file", "arguments": json.dumps({
                "path": filename, "content": "created by actual AgentRuntime integration test\n"
            })}
        }]}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    isolated = replace(
        settings,
        database_path=tmp_path / ".orca" / "api-test.db",
        workspace_root=tmp_path / "workspace",
        max_agents=8,
        max_tool_rounds=4,
    )
    monkeypatch.setattr(db, "settings", isolated)
    monkeypatch.setattr(api, "settings", isolated)
    import backend.orchestrator as orchestrator_module
    import backend.agents as agents_module
    monkeypatch.setattr(orchestrator_module, "settings", isolated)
    monkeypatch.setattr(agents_module, "settings", isolated)
    queue = QueueExecutor()
    monkeypatch.setattr(api, "_executor", queue)
    monkeypatch.setattr(api, "Orchestrator", lambda: Orchestrator(
        provider=RuntimeProvider(), runtime=AgentRuntime(provider=RuntimeProvider(),
        workspace=Workspace(isolated.workspace_root)), max_workers=2
    ))
    with TestClient(api.app) as test_client:
        test_client.queue = queue
        yield test_client


def test_complete_project_request_edit_review_approve_and_workspace_flow(client):
    created = client.post("/api/projects", json={
        "name": "Orca core", "description": "Core feature project",
        "instructions": "Preserve existing records and use the project workspace."
    })
    assert created.status_code == 201
    project = created.json()

    request = client.post(f"/api/projects/{project['id']}/runs", json={
        "request": "Build the first version of the project modules."
    })
    assert request.status_code == 202
    run_id = request.json()["run_id"]
    client.queue.run_next()
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "awaiting_approval"
    first_agent_ids = {agent["id"] for agent in client.get(f"/api/runs/{run_id}/agents").json()}
    first_task_ids = {task["id"] for task in client.get(f"/api/runs/{run_id}/tasks").json()}
    assert len(first_agent_ids) == 2 and len(first_task_ids) == 2

    edited = client.patch(f"/api/runs/{run_id}", json={
        "request": "Build the revised project modules and tests."
    })
    assert edited.status_code == 200
    assert edited.json()["request_revision"] == 2
    client.queue.run_next()
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "awaiting_approval"
    assert run["request_revision"] == 2
    agents = client.get(f"/api/runs/{run_id}/agents").json()
    tasks = client.get(f"/api/runs/{run_id}/tasks").json()
    assert {a["status"] for a in agents if a["id"] in first_agent_ids} == {"superseded"}
    assert {t["status"] for t in tasks if t["id"] in first_task_ids} == {"superseded"}

    approved = client.post(f"/api/runs/{run_id}/approve")
    assert approved.status_code == 202
    assert client.post(f"/api/runs/{run_id}/approve").status_code == 409
    assert client.patch(f"/api/runs/{run_id}", json={
        "request": "This edit must be rejected after approval."
    }).status_code == 409
    client.queue.run_next()
    run = client.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "completed"
    assert run["plan"]["request_revision"] == 2
    assert len(client.get(f"/api/runs/{run_id}/agents").json()) == 4
    assert len(client.get(f"/api/runs/{run_id}/tasks").json()) == 4
    files = client.get(f"/api/runs/{run_id}/files").json()
    assert {item["path"] for item in files} == {"src/module.txt", "tests/test_module.txt"}
    assert client.get(f"/api/runs/{run_id}/files/src/module.txt").json()["content"].startswith("created by actual")
    assert client.get(f"/api/projects/{project['id']}/files").json()
    assert client.get(f"/api/projects/{project['id']}/runs").json()[0]["id"] == run_id
    assert client.get("/api/runs", params={"project_id": project["id"]}).json()[0]["id"] == run_id
    events = [event["event_type"] for event in client.get(f"/api/runs/{run_id}/events").json()]
    assert "plan_ready" in events and "request_edited" in events and "plan_approved" in events
    assert "file_written" in events and "run_completed" in events
    assert len(client.get(f"/api/runs/{run_id}/messages").json()) >= 4


def test_project_workspaces_are_isolated(client):
    first = client.post("/api/projects", json={"name": "Project A"}).json()
    second = client.post("/api/projects", json={"name": "Project B"}).json()
    run_a = db.create_run("A sufficiently long request", first["id"])
    run_b = db.create_run("A sufficiently long request", second["id"])
    path_a = workspace_root_for_run(run_a, first["id"], api.settings.workspace_root)
    path_b = workspace_root_for_run(run_b, second["id"], api.settings.workspace_root)
    Workspace(path_a).write_file("same.txt", "project A")
    Workspace(path_b).write_file("same.txt", "project B")
    assert Workspace(path_a).read_file("same.txt") == "project A"
    assert Workspace(path_b).read_file("same.txt") == "project B"
    assert path_a != path_b


def test_reject_pause_resume_cancel_and_invalid_transitions(client):
    project = client.post("/api/projects", json={"name": "Lifecycle"}).json()
    run_id = db.create_run("A sufficiently long request", project["id"])
    db.update("runs", run_id, status="awaiting_approval", plan_json=json.dumps({"tasks": []}))
    rejected = client.post(f"/api/runs/{run_id}/reject", params={"reason": "Needs a smaller scope"})
    assert rejected.status_code == 200
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "rejected"
    assert client.post(f"/api/runs/{run_id}/approve").status_code == 409

    active_id = db.create_run("Another sufficiently long request", project["id"])
    db.update("runs", active_id, status="running")
    assert client.post(f"/api/runs/{active_id}/pause").json()["status"] == "paused"
    assert client.post(f"/api/runs/{active_id}/resume").json()["status"] == "running"
    assert client.post(f"/api/runs/{active_id}/cancel").status_code == 202
    assert client.post(f"/api/runs/{active_id}/pause").status_code == 409


def test_archived_project_rejects_new_requests_and_preserves_history(client):
    project = client.post("/api/projects", json={"name": "Archive me"}).json()
    run_id = db.create_run("A sufficiently long request", project["id"])
    client.delete(f"/api/projects/{project['id']}")
    assert client.post(f"/api/projects/{project['id']}/runs", json={
        "request": "A different sufficiently long request"
    }).status_code == 409
    assert client.get(f"/api/projects/{project['id']}/runs").json()[0]["id"] == run_id


def test_cors_preflight_allows_configured_development_frontend(client):
    response = client.options("/api/projects", headers={
        "Origin": "http://localhost:4319",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:4319"
