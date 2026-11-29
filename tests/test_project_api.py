from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend import db
import backend.api as api
import backend.workspace as workspace_module
from backend.workspace import Workspace


def _configure(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=tmp_path / "orca.db"))
    monkeypatch.setattr(workspace_module, "settings", SimpleNamespace(workspace_root=root))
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
