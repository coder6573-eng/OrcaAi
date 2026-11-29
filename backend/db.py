from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.config import settings

_lock = threading.RLock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.database_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialize() -> None:
    with _lock, connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            instructions TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
            plan_json TEXT, result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
            title TEXT NOT NULL, description TEXT NOT NULL, status TEXT NOT NULL, agent_id TEXT,
            depends_on TEXT NOT NULL DEFAULT '[]', result TEXT, error TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS agents (
            id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
            name TEXT NOT NULL, role TEXT NOT NULL, expertise TEXT NOT NULL, instructions TEXT NOT NULL,
            status TEXT NOT NULL, private_context TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
            sender_id TEXT NOT NULL, recipient_id TEXT, kind TEXT NOT NULL, content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS knowledge (
            id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
            key TEXT NOT NULL, value TEXT NOT NULL, author_id TEXT NOT NULL,
            created_at TEXT NOT NULL, UNIQUE(run_id, key)
        );
        CREATE TABLE IF NOT EXISTS run_events (
            id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
            event_type TEXT NOT NULL, payload_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        """)
        # Additive migration keeps databases created by the first backend version usable.
        run_columns = {row["name"] for row in db.execute("PRAGMA table_info(runs)").fetchall()}
        if "project_id" not in run_columns:
            db.execute("ALTER TABLE runs ADD COLUMN project_id TEXT REFERENCES projects(id)")
        if "request_revision" not in run_columns:
            db.execute("ALTER TABLE runs ADD COLUMN request_revision INTEGER NOT NULL DEFAULT 1")


def create_project(name: str, description: str = "", instructions: str = "") -> dict[str, Any]:
    project_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as db:
        db.execute(
            "INSERT INTO projects(id,name,description,instructions,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (project_id, name.strip(), description.strip(), instructions.strip(), "active", stamp, stamp),
        )
    return get_project(project_id)  # type: ignore[return-value]


def get_project(project_id: str) -> dict[str, Any] | None:
    with _lock, connect() as db:
        row = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    return dict(row) if row else None


def list_projects(include_archived: bool = False) -> list[dict[str, Any]]:
    query = """
        SELECT p.*, COUNT(r.id) AS run_count, MAX(r.updated_at) AS last_activity_at
        FROM projects p LEFT JOIN runs r ON r.project_id=p.id
    """
    if not include_archived:
        query += " WHERE p.status='active'"
    query += " GROUP BY p.id ORDER BY COALESCE(MAX(r.updated_at), p.updated_at) DESC"
    with _lock, connect() as db:
        rows = db.execute(query).fetchall()
    return [dict(row) for row in rows]


def update_project(project_id: str, **fields: Any) -> None:
    allowed = {"name", "description", "instructions"}
    if not fields or not set(fields).issubset(allowed):
        raise ValueError("Unsupported project update.")
    fields = {key: value.strip() for key, value in fields.items() if value is not None}
    if not fields:
        return
    fields["updated_at"] = now()
    assignments = ", ".join(f"{key}=?" for key in fields)
    with _lock, connect() as db:
        cursor = db.execute(f"UPDATE projects SET {assignments} WHERE id=?",
                            (*fields.values(), project_id))
        if cursor.rowcount == 0:
            raise KeyError("Project not found.")


def archive_project(project_id: str) -> None:
    with _lock, connect() as db:
        cursor = db.execute("UPDATE projects SET status='archived', updated_at=? WHERE id=?",
                            (now(), project_id))
        if cursor.rowcount == 0:
            raise KeyError("Project not found.")


def list_project_runs(project_id: str) -> list[dict[str, Any]]:
    with _lock, connect() as db:
        rows = db.execute(
            "SELECT * FROM runs WHERE project_id=? ORDER BY created_at DESC", (project_id,)
        ).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        row["plan"] = json.loads(row.pop("plan_json")) if row.get("plan_json") else None
        row["result"] = json.loads(row["result"]) if row.get("result") else None
    return result


def create_run(request: str, project_id: str | None = None) -> str:
    run_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as db:
        if project_id:
            project = db.execute("SELECT status FROM projects WHERE id=?", (project_id,)).fetchone()
            if not project:
                raise KeyError("Project not found.")
            if project["status"] != "active":
                raise ValueError("Cannot start a run in an archived project.")
        db.execute(
            "INSERT INTO runs(id,request,status,created_at,updated_at,project_id) VALUES(?,?,?,?,?,?)",
            (run_id, request, "planning", stamp, stamp, project_id),
        )
    add_event(run_id, "request_created", {"request": request, "project_id": project_id})
    return run_id


def create_agent(run_id: str, item: dict[str, Any]) -> str:
    agent_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as db:
        db.execute("""INSERT INTO agents(id,run_id,name,role,expertise,instructions,status,created_at,updated_at)
                      VALUES(?,?,?,?,?,?,?,?,?)""",
                   (agent_id, run_id, item["name"], item["role"], item["expertise"],
                    item["instructions"], "idle", stamp, stamp))
    add_event(run_id, "agent_created", {"agent_id": agent_id, "name": item["name"], "role": item["role"]})
    return agent_id


def create_task(run_id: str, item: dict[str, Any], agent_id: str | None) -> str:
    task_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as db:
        db.execute("""INSERT INTO tasks(id,run_id,title,description,status,agent_id,depends_on,created_at,updated_at)
                      VALUES(?,?,?,?,?,?,?,?,?)""",
                   (task_id, run_id, item["title"], item["description"], "pending", agent_id,
                    json.dumps(item.get("depends_on", [])), stamp, stamp))
    add_event(run_id, "task_created", {"task_id": task_id, "title": item["title"], "agent_id": agent_id})
    return task_id


def update(table: str, record_id: str, **fields: Any) -> None:
    allowed = {"runs": {"status", "plan_json", "result", "error", "request", "request_revision"},
               "tasks": {"status", "agent_id", "result", "error"},
               "agents": {"status", "private_context"}}
    if table not in allowed or not fields or not set(fields).issubset(allowed[table]):
        raise ValueError("Unsupported database update")
    fields["updated_at"] = now()
    assignments = ", ".join(f"{key}=?" for key in fields)
    with _lock, connect() as db:
        db.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*fields.values(), record_id))
    if table in {"tasks", "agents"}:
        event_fields = {key: value for key, value in fields.items() if key != "updated_at"}
        add_event(record_id_run := get(table, record_id)["run_id"], f"{table}_updated",
                  {"record_id": record_id, **event_fields})


def get(table: str, record_id: str) -> dict[str, Any] | None:
    if table not in {"runs", "tasks", "agents", "projects"}:
        raise ValueError("Unsupported table")
    with _lock, connect() as db:
        row = db.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone()
        return dict(row) if row else None


def list_for_run(table: str, run_id: str) -> list[dict[str, Any]]:
    if table not in {"tasks", "agents", "messages", "knowledge"}:
        raise ValueError("Unsupported table")
    with _lock, connect() as db:
        rows = db.execute(f"SELECT * FROM {table} WHERE run_id=? ORDER BY created_at", (run_id,)).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        if table == "tasks":
            row["depends_on"] = json.loads(row["depends_on"])
    return result


def add_message(run_id: str, sender_id: str, recipient_id: str | None, kind: str, content: str) -> str:
    message_id = str(uuid.uuid4())
    with _lock, connect() as db:
        db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
                   (message_id, run_id, sender_id, recipient_id, kind, content, now()))
    add_event(run_id, "message_recorded", {"message_id": message_id, "sender_id": sender_id, "recipient_id": recipient_id, "kind": kind})
    return message_id


def put_knowledge(run_id: str, key: str, value: str, author_id: str) -> None:
    with _lock, connect() as db:
        db.execute("""INSERT INTO knowledge(id,run_id,key,value,author_id,created_at)
                      VALUES(?,?,?,?,?,?)
                      ON CONFLICT(run_id,key) DO UPDATE SET value=excluded.value,
                      author_id=excluded.author_id, created_at=excluded.created_at""",
                   (str(uuid.uuid4()), run_id, key, value, author_id, now()))


def get_knowledge(run_id: str) -> list[dict[str, Any]]:
    return list_for_run("knowledge", run_id)



def add_event(run_id: str, event_type: str, payload: dict[str, Any] | None = None) -> str:
    event_id = str(uuid.uuid4())
    with _lock, connect() as db:
        db.execute(
            "INSERT INTO run_events(id,run_id,event_type,payload_json,created_at) VALUES(?,?,?,?,?)",
            (event_id, run_id, event_type, json.dumps(payload or {}), now()),
        )
    return event_id


def list_events(run_id: str) -> list[dict[str, Any]]:
    with _lock, connect() as db:
        rows = db.execute(
            "SELECT * FROM run_events WHERE run_id=? ORDER BY created_at,id", (run_id,)
        ).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        row["payload"] = json.loads(row.pop("payload_json"))
    return result


def supersede_plan_records(run_id: str) -> None:
    stamp = now()
    with _lock, connect() as db:
        db.execute("UPDATE tasks SET status='superseded', updated_at=? WHERE run_id=? AND status!='superseded'",
                   (stamp, run_id))
        db.execute("UPDATE agents SET status='superseded', updated_at=? WHERE run_id=? AND status!='superseded'",
                   (stamp, run_id))


def list_runs(limit: int = 50, offset: int = 0, project_id: str | None = None) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))
    query = "SELECT * FROM runs"
    params: list[Any] = []
    if project_id:
        query += " WHERE project_id=?"
        params.append(project_id)
    query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with _lock, connect() as db:
        rows = db.execute(query, params).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        row["plan"] = json.loads(row.pop("plan_json")) if row.get("plan_json") else None
        row["result"] = json.loads(row["result"]) if row.get("result") else None
    return result



def transition_run(run_id: str, expected_statuses: list[str], new_status: str, **fields: Any) -> bool:
    allowed = {"request", "request_revision", "plan_json", "result", "error"}
    if not expected_statuses or not set(fields).issubset(allowed):
        raise ValueError("Invalid run transition.")
    values = {"status": new_status, **fields, "updated_at": now()}
    assignments = ", ".join(f"{key}=?" for key in values)
    placeholders = ", ".join("?" for _ in expected_statuses)
    with _lock, connect() as db:
        cursor = db.execute(
            f"UPDATE runs SET {assignments} WHERE id=? AND status IN ({placeholders})",
            (*values.values(), run_id, *expected_statuses),
        )
    return cursor.rowcount == 1
