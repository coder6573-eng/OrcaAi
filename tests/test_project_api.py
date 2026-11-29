from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend import db
import backend.api as api
import backend.orchestrator as orchestrator_module
import backend.workspace as workspace_module
from backend.workspace import Workspace


def _configure(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=tmp_path / "orca.db"))
    monkeypatch.setattr(workspace_module, "settings", SimpleNamespace(workspace_root=root))
    monkeypatch.setattr(orchestrator_module, "settings",
                        SimpleNamespace(max_agents=8, workspace_root=root))
    monkeypatch.setattr(api, "settings", SimpleNamespace(
        database_path=tmp_path / "orca.db", workspace_root=root,
        api_token="", cors_origins=(), api_key=""))
    db.initialize()
    return root


def test_project_and_run_api_contract_with_polling_and_sse(tmp_path, monkeypatch):
    root = _configure(tmp_path, monkeypatch)
    project_id = db.create_project("API project", "Description", "Project rules")
    run_id = db.create_run("Build an API integration test.", project_id)
    db.update("runs", run_id, status="completed")
    project = db.get_project(project_id)
    Workspace(root / "projects" / project["workspace_key"], project_id, run_id).write_file(
        "src/main.py", "print('ok')\n", owner_id="test-agent")
    db.append_event(run_id, "test_event", {"ok": True})

    with TestClient(api.app) as client:
        projects = client.get("/api/projects?include_archived=true")
        assert projects.status_code == 200
        assert projects.json()[0]["id"] == project_id
        assert projects.json()[0]["instructions"] == "Project rules"

        runs = client.get("/api/runs?limit=20&offset=0&project_id=" + project_id)
        assert runs.status_code == 200
        assert runs.json()[0]["id"] == run_id

        files = client.get(f"/api/projects/{project_id}/files")
        assert files.json() == [{"run_id": run_id, "path": "src/main.py"}]
        run_files = client.get(f"/api/runs/{run_id}/files")
        assert run_files.json() == [{"path": "src/main.py"}]
        file_body = client.get(f"/api/runs/{run_id}/files/src/main.py")
        assert file_body.json()["content"] == "print('ok')\n"

        events = client.get(f"/api/runs/{run_id}/events")
        assert events.status_code == 200
        assert events.json()[-1]["event_type"] == "test_event"
        stream = client.get(f"/api/runs/{run_id}/events/stream")
        assert stream.status_code == 200
        assert "event: test_event" in stream.text
        assert "event: stream_end" in stream.text

        updated = client.patch(f"/api/projects/{project_id}",
                               json={"name": "Updated project", "instructions": "New rules"})
        assert updated.status_code == 200
        assert updated.json()["name"] == "Updated project"
        assert updated.json()["instructions"] == "New rules"

        archived = client.delete(f"/api/projects/{project_id}")
        assert archived.status_code == 200
        assert client.get("/api/projects").json() == []
        assert client.get("/api/projects?include_archived=true").json()[0]["status"] == "archived"


def test_remote_api_requires_bearer_token(tmp_path, monkeypatch):
    _configure(tmp_path, monkeypatch)
    monkeypatch.setattr(api, "settings", SimpleNamespace(
        database_path=tmp_path / "orca.db", workspace_root=tmp_path / "workspace",
        api_token="secret-token", cors_origins=(), api_key=""))
    with TestClient(api.app, client=("198.51.100.22", 12345)) as client:
        assert client.get("/api/projects").status_code == 401
        assert client.get("/api/projects", headers={"Authorization": "Bearer secret-token"}).status_code == 200


def test_remote_api_is_blocked_when_token_not_configured(tmp_path, monkeypatch):
    _configure(tmp_path, monkeypatch)
    with TestClient(api.app, client=("198.51.100.23", 12345)) as client:
        response = client.get("/api/projects")
        assert response.status_code == 403
        assert "ORCA_API_TOKEN" in response.json()["detail"]



def test_plan_edit_approval_and_rejection_lifecycle(tmp_path, monkeypatch):
    from backend.orchestrator import Orchestrator

    root = _configure(tmp_path, monkeypatch)

    class Provider:
        def chat(self, messages, tools=None):
            if "permanent Orca AI Main Agent Manager" in messages[0]["content"]:
                return {"content": __import__("json").dumps({
                    "summary": "Create two small modules.",
                    "agents": [
                        {"name": "Module A", "role": "Writes A", "expertise": "Python", "instructions": "Write A."},
                        {"name": "Module B", "role": "Writes B", "expertise": "Python", "instructions": "Write B."}
                    ],
                    "tasks": [
                        {"title": "Write A", "description": "Create a.py", "agent": "Module A", "depends_on": []},
                        {"title": "Write B", "description": "Create b.py", "agent": "Module B", "depends_on": []}
                    ]
                })}
            return {"content": __import__("json").dumps({
                "approved": True, "summary": "Reviewed workspace.", "checks": ["Both files exist"], "issues": []
            })}

    class Runtime:
        def execute(self, run_id, agent, task):
            run = db.get("runs", run_id)
            project = db.get_project(run["project_id"])
            filename = "a.py" if task["title"] == "Write A" else "b.py"
            Workspace(root / "projects" / project["workspace_key"],
                      project_id=run["project_id"], run_id=run_id).write_file(
                          filename, "# module\n", owner_id=agent["id"])
            return f"Wrote {filename}"

    class InlineExecutor:
        def submit(self, fn, *args):
            fn(*args)

    monkeypatch.setattr(api, "_executor", InlineExecutor())
    monkeypatch.setattr(api, "Orchestrator", lambda: Orchestrator(
        provider=Provider(), runtime=Runtime(), max_workers=2))

    with TestClient(api.app) as client:
        project = client.post("/api/projects", json={
            "name": "Lifecycle project", "description": "Test", "instructions": "Use Python."
        }).json()
        project_id = project["id"]

        created = client.post(f"/api/projects/{project_id}/runs", json={
            "request": "Build two cooperating Python modules."
        })
        assert created.status_code == 202
        run_id = created.json()["run_id"]
        run = client.get(f"/api/runs/{run_id}").json()
        assert run["status"] == "awaiting_approval"
        assert len(run["plan"]["agents"]) == 2

        edited = client.patch(f"/api/runs/{run_id}", json={
            "request": "Build two revised cooperating Python modules."
        })
        assert edited.status_code == 200
        assert edited.json()["request_revision"] == 2
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "awaiting_approval"

        approved = client.post(f"/api/runs/{run_id}/approve")
        assert approved.status_code == 202
        final_run = client.get(f"/api/runs/{run_id}").json()
        assert final_run["status"] == "completed"
        assert final_run["request_revision"] == 2
        assert len([task for task in client.get(f"/api/runs/{run_id}/tasks").json()
                    if task["status"] == "completed"]) == 2
        assert client.post(f"/api/runs/{run_id}/approve").status_code == 409

        rejected = client.post(f"/api/projects/{project_id}/runs", json={
            "request": "Create a separate plan that will be rejected."
        })
        rejected_id = rejected.json()["run_id"]
        assert client.get(f"/api/runs/{rejected_id}").json()["status"] == "awaiting_approval"
        assert client.post(f"/api/runs/{rejected_id}/reject?reason=Not%20needed").status_code == 200
        assert client.get(f"/api/runs/{rejected_id}").json()["status"] == "rejected"

        cancelled = client.post(f"/api/projects/{project_id}/runs", json={
            "request": "Create another plan and cancel before approval."
        })
        cancelled_id = cancelled.json()["run_id"]
        assert client.post(f"/api/runs/{cancelled_id}/cancel").status_code == 202
        assert client.get(f"/api/runs/{cancelled_id}").json()["status"] == "cancelled"
