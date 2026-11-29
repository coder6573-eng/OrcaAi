from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import api, db
from backend.config import settings


class InlineTestExecutor:
    def __init__(self):
        self.submissions = []

    def submit(self, function, *args):
        self.submissions.append((function, args))

    def shutdown(self, wait=False, cancel_futures=False):
        return None


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    isolated = replace(
        settings,
        database_path=tmp_path / ".orca" / "api-test.db",
        workspace_root=tmp_path / "workspace",
    )
    monkeypatch.setattr(db, "settings", isolated)
    monkeypatch.setattr(api, "settings", isolated)
    executor = InlineTestExecutor()
    monkeypatch.setattr(api, "_executor", executor)
    with TestClient(api.app) as test_client:
        test_client.executor = executor
        yield test_client


def test_project_crud_and_archive(client):
    created = client.post("/api/projects", json={
        "name": "  Demo project  ",
        "description": "A sample project",
        "instructions": "Prefer small, tested changes.",
    })
    assert created.status_code == 201
    project = created.json()
    assert project["name"] == "Demo project"

    updated = client.patch(f"/api/projects/{project['id']}", json={"description": "Updated"})
    assert updated.status_code == 200
    assert updated.json()["description"] == "Updated"

    archived = client.delete(f"/api/projects/{project['id']}")
    assert archived.status_code == 200
    assert archived.json()["archived"] is True
    assert client.get("/api/projects").json() == []
    assert len(client.get("/api/projects?include_archived=true").json()) == 1


def test_project_run_uses_project_context_and_is_persisted(client):
    project = client.post("/api/projects", json={
        "name": "Orca",
        "description": "Engineering platform",
        "instructions": "Keep APIs backward compatible.",
    }).json()

    response = client.post(f"/api/projects/{project['id']}/runs", json={
        "request": "Add project history support",
    })
    assert response.status_code == 202
    payload = response.json()
    run = db.get("runs", payload["run_id"])
    assert run["project_id"] == project["id"]
    assert run["request"] == "Add project history support"

    function, args = client.executor.submissions[0]
    assert args[0] == payload["run_id"]
    assert "Keep APIs backward compatible." in args[1]
    assert "Add project history support" in args[1]
    assert client.get(f"/api/projects/{project['id']}/runs").json()[0]["id"] == payload["run_id"]


def test_archived_project_rejects_new_runs(client):
    project = client.post("/api/projects", json={"name": "Archived"}).json()
    client.delete(f"/api/projects/{project['id']}")
    response = client.post(f"/api/projects/{project['id']}/runs", json={
        "request": "This request must not start",
    })
    assert response.status_code == 409
