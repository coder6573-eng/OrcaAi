import sqlite3
from types import SimpleNamespace

from backend import db
import backend.workspace as workspace_module
from backend.workspace import migrate_legacy_workspaces


def test_additive_migration_preserves_existing_run_and_task_records(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(database_path)
    conn.executescript("""
    CREATE TABLE runs (
      id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
      plan_json TEXT, result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE TABLE tasks (
      id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
      title TEXT NOT NULL, description TEXT NOT NULL, status TEXT NOT NULL, agent_id TEXT,
      depends_on TEXT NOT NULL DEFAULT '[]', result TEXT, error TEXT,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    """)
    conn.execute(
        "INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)",
        ("legacy-run", "Keep this request", "completed", None, None, None, "created", "updated"))
    conn.execute(
        "INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        ("legacy-task", "legacy-run", "Old task", "Keep this task", "completed",
         None, "[]", "old result", None, "created", "updated"))
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=database_path))
    db.initialize()

    run = db.get("runs", "legacy-run")
    task = db.list_for_run("tasks", "legacy-run")[0]
    assert run["project_id"]
    assert run["status"] == "completed"
    assert task["id"] == "legacy-task"
    assert task["result"] == "old result"
    assert db.get_project(run["project_id"]) is not None


def test_legacy_workspace_files_are_moved_not_discarded(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy-workspace.db"
    workspace_root = tmp_path / "workspace"
    conn = sqlite3.connect(database_path)
    conn.executescript("""
    CREATE TABLE runs (
      id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
      plan_json TEXT, result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    """)
    conn.execute(
        "INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)",
        ("legacy-run", "Keep files", "completed", None, None, None, "created", "updated"))
    conn.commit()
    conn.close()

    legacy_dir = workspace_root / "legacy-run"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "existing.py").write_text("value = 42\n", encoding="utf-8")
    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=database_path))
    monkeypatch.setattr(workspace_module, "settings", SimpleNamespace(workspace_root=workspace_root))
    db.initialize()

    moved = migrate_legacy_workspaces()
    run = db.get("runs", "legacy-run")
    project = db.get_project(run["project_id"])
    destination = workspace_root / "projects" / project["workspace_key"]

    assert moved == 1
    assert not legacy_dir.exists()
    assert (destination / "existing.py").read_text(encoding="utf-8") == "value = 42\n"
    ownership = db.list_file_ownership(run["project_id"])
    assert ownership[0]["path"] == "existing.py"
    assert ownership[0]["owner_agent_id"] == "legacy-manager"
