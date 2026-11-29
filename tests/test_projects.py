from dataclasses import replace
from pathlib import Path

import pytest

from backend import db
from backend.config import settings


@pytest.fixture
def project_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    isolated = replace(settings, database_path=tmp_path / ".orca" / "test.db")
    monkeypatch.setattr(db, "settings", isolated)
    db.initialize()
    return db


def test_create_and_list_project(project_db):
    project = project_db.create_project("  Orca workspace  ", "A test project", "Use Python.")
    assert project["name"] == "Orca workspace"
    assert project["description"] == "A test project"
    assert project["instructions"] == "Use Python."
    assert project["status"] == "active"
    listed = project_db.list_projects()
    assert len(listed) == 1
    assert listed[0]["id"] == project["id"]
    assert listed[0]["run_count"] == 0


def test_project_updates_and_archive_preserve_history(project_db):
    project = project_db.create_project("Website")
    project_db.update_project(project["id"], name="New website", instructions="Keep it accessible.")
    run_id = project_db.create_run("Add a landing page", project_id=project["id"])
    project_db.archive_project(project["id"])

    assert project_db.get_project(project["id"])["name"] == "New website"
    assert project_db.get_project(project["id"])["status"] == "archived"
    assert project_db.list_projects() == []
    assert project_db.list_projects(include_archived=True)[0]["run_count"] == 1
    assert project_db.list_project_runs(project["id"])[0]["id"] == run_id
    with pytest.raises(ValueError, match="archived"):
        project_db.create_run("Another request", project_id=project["id"])


def test_project_run_requires_existing_project(project_db):
    with pytest.raises(KeyError, match="Project not found"):
        project_db.create_run("A sufficiently long request", project_id="missing")


def test_project_migration_adds_run_project_id_to_existing_database(tmp_path: Path, monkeypatch):
    import sqlite3

    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE runs (
            id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
            plan_json TEXT, result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")
    monkeypatch.setattr(db, "settings", replace(settings, database_path=path))
    db.initialize()
    with db.connect() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(runs)")}
    assert "project_id" in columns
    assert "request_revision" in columns
