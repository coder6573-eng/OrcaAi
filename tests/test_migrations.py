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



def test_migration_preserves_core_features_project_and_event_schema(tmp_path, monkeypatch):
    database_path = tmp_path / "features-branch.db"
    conn = sqlite3.connect(database_path)
    conn.executescript("""
    CREATE TABLE projects (
      id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
      instructions TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active',
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE TABLE runs (
      id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
      plan_json TEXT, result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
      project_id TEXT, request_revision INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE run_events (
      id TEXT PRIMARY KEY, run_id TEXT NOT NULL, event_type TEXT NOT NULL,
      payload_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
    );
    """)
    conn.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?)",
                 ("project-existing", "Existing project", "Keep description", "Keep instructions",
                  "active", "created", "updated"))
    conn.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                 ("run-existing", "Keep request", "completed", None, None, None,
                  "created", "updated", "project-existing", 3))
    conn.execute("INSERT INTO run_events VALUES(?,?,?,?,?)",
                 ("event-existing", "run-existing", "legacy_event",
                  '{"preserved":true}', "created"))
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "settings", SimpleNamespace(database_path=database_path))
    db.initialize()

    project = db.get_project("project-existing")
    run = db.get("runs", "run-existing")
    events = db.list_events("run-existing")
    assert project["instructions"] == "Keep instructions"
    assert project["workspace_key"] == "project-existing"
    assert run["request_revision"] == 3
    assert run["status"] == "completed"
    assert events[0]["event_type"] == "legacy_event"
    assert events[0]["payload"] == {"preserved": True}
    assert events[0]["sequence"] == 1
