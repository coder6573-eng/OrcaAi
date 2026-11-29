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
    conn = sqlite3.connect(settings.database_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def initialize() -> None:
    """Create current schema and apply additive, data-preserving SQLite migrations."""
    with _lock, connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            workspace_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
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
        """)
        run_cols = _columns(conn, "runs")
        if "project_id" not in run_cols:
            conn.execute("ALTER TABLE runs ADD COLUMN project_id TEXT REFERENCES projects(id)")
        if "pause_requested" not in run_cols:
            conn.execute("ALTER TABLE runs ADD COLUMN pause_requested INTEGER NOT NULL DEFAULT 0")
        task_cols = _columns(conn, "tasks")
        if "attempts" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
        if "max_attempts" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 2")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS file_ownership (
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            path TEXT NOT NULL, owner_agent_id TEXT NOT NULL, owner_run_id TEXT NOT NULL,
            updated_at TEXT NOT NULL, PRIMARY KEY(project_id, path)
        );
        CREATE TABLE IF NOT EXISTS run_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id),
            sequence INTEGER NOT NULL, event_type TEXT NOT NULL, payload TEXT NOT NULL,
            created_at TEXT NOT NULL, UNIQUE(run_id, sequence)
        );
        CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_tasks_run_status ON tasks(run_id, status);
        CREATE INDEX IF NOT EXISTS idx_events_run_sequence ON run_events(run_id, sequence);
        """)
        # Existing run data is preserved and assigned a dedicated project, so old run workspaces
        # can be migrated without mixing unrelated historical runs.
        rows = conn.execute("SELECT id FROM runs WHERE project_id IS NULL").fetchall()
        for row in rows:
            project_id = str(uuid.uuid4())
            stamp = now()
            conn.execute(
                "INSERT INTO projects(id,name,description,workspace_key,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                (project_id, "Migrated project", f"Workspace retained for legacy run {row['id']}",
                 project_id, stamp, stamp))
            conn.execute("UPDATE runs SET project_id=? WHERE id=?", (project_id, row["id"]))


def create_project(name: str, description: str = "") -> str:
    project_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO projects(id,name,description,workspace_key,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (project_id, name, description, project_id, stamp, stamp))
    return project_id


def get_project(project_id: str) -> dict[str, Any] | None:
    with _lock, connect() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    return dict(row) if row else None


def list_projects() -> list[dict[str, Any]]:
    with _lock, connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM projects ORDER BY updated_at DESC")]


def create_run(request: str, project_id: str | None = None) -> str:
    if project_id is None:
        project_id = create_project("Untitled project", "Automatically created for this development request.")
    if not get_project(project_id):
        raise ValueError("Project not found.")
    run_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO runs(id,project_id,request,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (run_id, project_id, request, "planning", stamp, stamp))
    return run_id


def create_agent(run_id: str, item: dict[str, Any]) -> str:
    agent_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as conn:
        conn.execute("""INSERT INTO agents(id,run_id,name,role,expertise,instructions,status,created_at,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                     (agent_id, run_id, item["name"], item["role"], item["expertise"],
                      item["instructions"], "created", stamp, stamp))
    return agent_id


def create_task(run_id: str, item: dict[str, Any], agent_id: str | None) -> str:
    task_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as conn:
        conn.execute("""INSERT INTO tasks(id,run_id,title,description,status,agent_id,depends_on,
                        max_attempts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                     (task_id, run_id, item["title"], item["description"], "pending", agent_id,
                      json.dumps(item.get("depends_on", [])), int(item.get("max_attempts", 2)), stamp, stamp))
    return task_id


def update(table: str, record_id: str, **fields: Any) -> None:
    allowed = {
        "runs": {"status", "plan_json", "result", "error", "pause_requested"},
        "tasks": {"status", "agent_id", "result", "error", "attempts", "max_attempts"},
        "agents": {"status", "private_context"},
        "projects": {"name", "description"},
    }
    if table not in allowed or not fields or not set(fields).issubset(allowed[table]):
        raise ValueError("Unsupported database update")
    fields["updated_at"] = now()
    assignments = ", ".join(f"{key}=?" for key in fields)
    with _lock, connect() as conn:
        conn.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*fields.values(), record_id))


def get(table: str, record_id: str) -> dict[str, Any] | None:
    if table not in {"runs", "tasks", "agents", "projects"}:
        raise ValueError("Unsupported table")
    with _lock, connect() as conn:
        row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone()
        return dict(row) if row else None


def list_for_run(table: str, run_id: str) -> list[dict[str, Any]]:
    if table not in {"tasks", "agents", "messages", "knowledge"}:
        raise ValueError("Unsupported table")
    with _lock, connect() as conn:
        rows = conn.execute(f"SELECT * FROM {table} WHERE run_id=? ORDER BY created_at", (run_id,)).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        if table == "tasks":
            row["depends_on"] = json.loads(row["depends_on"])
    return result


def list_project_runs(project_id: str) -> list[dict[str, Any]]:
    with _lock, connect() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM runs WHERE project_id=? ORDER BY created_at DESC", (project_id,))]


def add_message(run_id: str, sender_id: str, recipient_id: str | None, kind: str, content: str) -> str:
    message_id = str(uuid.uuid4())
    with _lock, connect() as conn:
        conn.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
                     (message_id, run_id, sender_id, recipient_id, kind, content, now()))
    return message_id


def put_knowledge(run_id: str, key: str, value: str, author_id: str) -> None:
    with _lock, connect() as conn:
        conn.execute("""INSERT INTO knowledge(id,run_id,key,value,author_id,created_at)
                        VALUES(?,?,?,?,?,?)
                        ON CONFLICT(run_id,key) DO UPDATE SET value=excluded.value,
                        author_id=excluded.author_id, created_at=excluded.created_at""",
                     (str(uuid.uuid4()), run_id, key, value, author_id, now()))


def get_knowledge(run_id: str) -> list[dict[str, Any]]:
    return list_for_run("knowledge", run_id)


def claim_file(project_id: str, path: str, agent_id: str, run_id: str) -> tuple[bool, str | None]:
    """Atomically claim a project-relative path; ownership survives backend restarts and runs."""
    with _lock, connect() as conn:
        row = conn.execute("SELECT owner_agent_id,owner_run_id FROM file_ownership WHERE project_id=? AND path=?",
                           (project_id, path)).fetchone()
        if row and row["owner_agent_id"] != agent_id:
            owner_run = conn.execute("SELECT status FROM runs WHERE id=?",
                                     (row["owner_run_id"],)).fetchone()
            # A new run may take over a file only after the previous owning run is terminal.
            if not owner_run or owner_run["status"] not in {"completed", "failed", "cancelled"}:
                return False, row["owner_agent_id"]
        conn.execute("""INSERT INTO file_ownership(project_id,path,owner_agent_id,owner_run_id,updated_at)
                        VALUES(?,?,?,?,?) ON CONFLICT(project_id,path) DO UPDATE SET
                        owner_agent_id=excluded.owner_agent_id,owner_run_id=excluded.owner_run_id,
                        updated_at=excluded.updated_at""",
                     (project_id, path, agent_id, run_id, now()))
        return True, agent_id


def transfer_file_ownership(project_id: str, path: str, new_agent_id: str, new_run_id: str) -> str | None:
    """Explicit manager-mediated ownership transfer. Returns previous owner or None."""
    with _lock, connect() as conn:
        row = conn.execute("SELECT owner_agent_id FROM file_ownership WHERE project_id=? AND path=?",
                           (project_id, path)).fetchone()
        previous = row["owner_agent_id"] if row else None
        conn.execute("""INSERT INTO file_ownership(project_id,path,owner_agent_id,owner_run_id,updated_at)
                        VALUES(?,?,?,?,?) ON CONFLICT(project_id,path) DO UPDATE SET
                        owner_agent_id=excluded.owner_agent_id,owner_run_id=excluded.owner_run_id,
                        updated_at=excluded.updated_at""",
                     (project_id, path, new_agent_id, new_run_id, now()))
        return previous


def list_file_ownership(project_id: str) -> list[dict[str, Any]]:
    with _lock, connect() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM file_ownership WHERE project_id=? ORDER BY path", (project_id,))]


def append_event(run_id: str, event_type: str, payload: dict[str, Any]) -> int:
    with _lock, connect() as conn:
        sequence = conn.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM run_events WHERE run_id=?",
                                (run_id,)).fetchone()[0]
        cursor = conn.execute(
            "INSERT INTO run_events(run_id,sequence,event_type,payload,created_at) VALUES(?,?,?,?,?)",
            (run_id, sequence, event_type, json.dumps(payload, default=str), now()))
        return int(cursor.lastrowid)


def list_events(run_id: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]:
    with _lock, connect() as conn:
        rows = conn.execute(
            "SELECT * FROM run_events WHERE run_id=? AND sequence>? ORDER BY sequence LIMIT ?",
            (run_id, after, limit)).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        row["payload"] = json.loads(row["payload"])
    return result


def get_run_project_id(run_id: str) -> str | None:
    with _lock, connect() as conn:
        row = conn.execute("SELECT project_id FROM runs WHERE id=?", (run_id,)).fetchone()
    return row["project_id"] if row else None



def save_plan(run_id: str, plan: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Persist validated plan rows atomically so invalid plans leave no partial agents/tasks."""
    agents, tasks = plan.get("agents", []), plan.get("tasks", [])
    if not agents or not tasks:
        raise ValueError("A plan must contain agents and tasks.")
    agent_ids: dict[str, str] = {}
    task_ids: dict[str, str] = {}
    for agent in agents:
        for key in ("name", "role", "expertise", "instructions"):
            if not isinstance(agent.get(key), str) or not agent[key].strip():
                raise ValueError(f"Invalid agent definition: missing {key}.")
        if agent["name"] in agent_ids:
            raise ValueError(f"Duplicate agent name: {agent['name']}")
        agent_ids[agent["name"]] = str(uuid.uuid4())
    for task in tasks:
        if task.get("agent") not in agent_ids:
            raise ValueError(f"Task references unknown agent: {task.get('agent')}")
        if not isinstance(task.get("title"), str) or not task["title"].strip():
            raise ValueError("Every task requires a non-empty title.")
        if not isinstance(task.get("description"), str) or not task["description"].strip():
            raise ValueError(f"Task {task['title']} requires a description.")
        if task["title"] in task_ids:
            raise ValueError(f"Duplicate task title: {task['title']}")
        task_ids[task["title"]] = str(uuid.uuid4())
    titles = set(task_ids)
    graph: dict[str, list[str]] = {}
    for task in tasks:
        dependencies = task.get("depends_on", [])
        if not isinstance(dependencies, list) or any(not isinstance(dep, str) for dep in dependencies):
            raise ValueError(f"Invalid dependencies for task {task['title']}.")
        if len(dependencies) != len(set(dependencies)) or task["title"] in dependencies:
            raise ValueError(f"Invalid duplicate/self dependency for task {task['title']}.")
        unknown = set(dependencies) - titles
        if unknown:
            raise ValueError(f"Unknown dependencies for {task['title']}: {sorted(unknown)}")
        graph[task["title"]] = dependencies
    visiting, visited = set(), set()

    def visit(title: str) -> None:
        if title in visiting:
            raise ValueError("Task dependency cycle detected.")
        if title in visited:
            return
        visiting.add(title)
        for dependency in graph[title]:
            visit(dependency)
        visiting.remove(title)
        visited.add(title)

    for title in graph:
        visit(title)

    stamp = now()
    with _lock, connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for agent in agents:
            conn.execute("""INSERT INTO agents(id,run_id,name,role,expertise,instructions,status,created_at,updated_at)
                            VALUES(?,?,?,?,?,?,?,?,?)""",
                         (agent_ids[agent["name"]], run_id, agent["name"], agent["role"],
                          agent["expertise"], agent["instructions"], "created", stamp, stamp))
        for task in tasks:
            conn.execute("""INSERT INTO tasks(id,run_id,title,description,status,agent_id,depends_on,
                            max_attempts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                         (task_ids[task["title"]], run_id, task["title"], task["description"],
                          "pending", agent_ids[task["agent"]], json.dumps(graph[task["title"]]),
                          max(1, min(int(task.get("max_attempts", 2)), 5)), stamp, stamp))
        conn.execute("UPDATE runs SET status='running',plan_json=?,updated_at=? WHERE id=?",
                     (json.dumps(plan), stamp, run_id))
    return agent_ids, task_ids


def append_event(run_id: str, event_type: str, payload: dict[str, Any]) -> int:
    with _lock, connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        sequence = conn.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM run_events WHERE run_id=?",
                                (run_id,)).fetchone()[0]
        cursor = conn.execute(
            "INSERT INTO run_events(run_id,sequence,event_type,payload,created_at) VALUES(?,?,?,?,?)",
            (run_id, sequence, event_type, json.dumps(payload, default=str), now()))
        return int(sequence)


def recover_interrupted_runs() -> int:
    """Mark non-resumable in-flight work as interrupted after a process restart."""
    stamp = now()
    with _lock, connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute("SELECT id FROM runs WHERE status IN ('planning','running','paused')").fetchall()
        run_ids = [row["id"] for row in rows]
        for run_id in run_ids:
            conn.execute("UPDATE tasks SET status='failed',error='Backend restarted during task execution',updated_at=? WHERE run_id=? AND status='running'",
                         (stamp, run_id))
            conn.execute("UPDATE tasks SET status='cancelled',error='Run interrupted by backend restart',updated_at=? WHERE run_id=? AND status='pending'",
                         (stamp, run_id))
            conn.execute("UPDATE agents SET status='interrupted',updated_at=? WHERE run_id=? AND status IN ('created','working','idle')",
                         (stamp, run_id))
            conn.execute("UPDATE runs SET status='failed',error='Backend restarted; resume manually with a new run',updated_at=? WHERE id=?",
                         (stamp, run_id))
    return len(run_ids)
