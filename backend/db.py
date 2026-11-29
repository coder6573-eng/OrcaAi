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
        """)


def create_run(request: str) -> str:
    run_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as db:
        db.execute("INSERT INTO runs(id,request,status,created_at,updated_at) VALUES(?,?,?,?,?)",
                   (run_id, request, "planning", stamp, stamp))
    return run_id


def create_agent(run_id: str, item: dict[str, Any]) -> str:
    agent_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as db:
        db.execute("""INSERT INTO agents(id,run_id,name,role,expertise,instructions,status,created_at,updated_at)
                      VALUES(?,?,?,?,?,?,?,?,?)""",
                   (agent_id, run_id, item["name"], item["role"], item["expertise"],
                    item["instructions"], "idle", stamp, stamp))
    return agent_id


def create_task(run_id: str, item: dict[str, Any], agent_id: str | None) -> str:
    task_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as db:
        db.execute("""INSERT INTO tasks(id,run_id,title,description,status,agent_id,depends_on,created_at,updated_at)
                      VALUES(?,?,?,?,?,?,?,?,?)""",
                   (task_id, run_id, item["title"], item["description"], "pending", agent_id,
                    json.dumps(item.get("depends_on", [])), stamp, stamp))
    return task_id


def update(table: str, record_id: str, **fields: Any) -> None:
    allowed = {"runs": {"status", "plan_json", "result", "error"},
               "tasks": {"status", "agent_id", "result", "error"},
               "agents": {"status", "private_context"}}
    if table not in allowed or not fields or not set(fields).issubset(allowed[table]):
        raise ValueError("Unsupported database update")
    fields["updated_at"] = now()
    assignments = ", ".join(f"{key}=?" for key in fields)
    with _lock, connect() as db:
        db.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*fields.values(), record_id))


def get(table: str, record_id: str) -> dict[str, Any] | None:
    if table not in {"runs", "tasks", "agents"}:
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
