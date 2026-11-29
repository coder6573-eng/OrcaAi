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
    """Create schema and apply additive, data-preserving migrations from prior Orca versions."""
    with _lock, connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            instructions TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active',
            workspace_key TEXT UNIQUE, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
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
        project_cols = _columns(conn, "projects")
        if "instructions" not in project_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN instructions TEXT NOT NULL DEFAULT ''")
        if "status" not in project_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
        if "workspace_key" not in project_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN workspace_key TEXT")
        conn.execute("UPDATE projects SET workspace_key=id WHERE workspace_key IS NULL OR workspace_key=''")

        run_cols = _columns(conn, "runs")
        for column, declaration in (
            ("project_id", "TEXT REFERENCES projects(id)"),
            ("pause_requested", "INTEGER NOT NULL DEFAULT 0"),
            ("request_revision", "INTEGER NOT NULL DEFAULT 1"),
        ):
            if column not in run_cols:
                conn.execute(f"ALTER TABLE runs ADD COLUMN {column} {declaration}")
        task_cols = _columns(conn, "tasks")
        for column, declaration in (
            ("attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("max_attempts", "INTEGER NOT NULL DEFAULT 2"),
        ):
            if column not in task_cols:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {column} {declaration}")

        conn.executescript("""
        CREATE TABLE IF NOT EXISTS file_ownership (
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            path TEXT NOT NULL, owner_agent_id TEXT NOT NULL, owner_run_id TEXT NOT NULL,
            updated_at TEXT NOT NULL, PRIMARY KEY(project_id, path)
        );
        CREATE TABLE IF NOT EXISTS run_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id),
            sequence INTEGER, event_type TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_tasks_run_status ON tasks(run_id, status);
        """)
        event_cols = _columns(conn, "run_events")
        if "sequence" not in event_cols:
            conn.execute("ALTER TABLE run_events ADD COLUMN sequence INTEGER")
        if "payload" not in event_cols:
            conn.execute("ALTER TABLE run_events ADD COLUMN payload TEXT NOT NULL DEFAULT '{}'")
            if "payload_json" in event_cols:
                conn.execute("UPDATE run_events SET payload=payload_json")
        # Backfill ordered sequence numbers for event tables created by the Core Features branch.
        rows = conn.execute(
            "SELECT id,run_id FROM run_events WHERE sequence IS NULL ORDER BY created_at,id"
        ).fetchall()
        counters: dict[str, int] = {}
        for row in rows:
            counters[row["run_id"]] = counters.get(row["run_id"], 0) + 1
            conn.execute("UPDATE run_events SET sequence=? WHERE id=?",
                         (counters[row["run_id"]], row["id"]))
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_events_run_sequence ON run_events(run_id,sequence)")

        # Existing runs are retained and assigned isolated project records when they had no project.
        rows = conn.execute("SELECT id FROM runs WHERE project_id IS NULL").fetchall()
        for row in rows:
            project_id, stamp = str(uuid.uuid4()), now()
            conn.execute(
                "INSERT INTO projects(id,name,description,instructions,status,workspace_key,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (project_id, "Migrated project", f"Workspace retained for legacy run {row['id']}",
                 "", "active", project_id, stamp, stamp))
            conn.execute("UPDATE runs SET project_id=? WHERE id=?", (project_id, row["id"]))


def create_project(name: str, description: str = "", instructions: str = "") -> str:
    project_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO projects(id,name,description,instructions,status,workspace_key,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (project_id, name.strip(), description.strip(), instructions.strip(), "active",
             project_id, stamp, stamp))
    return project_id


def get_project(project_id: str) -> dict[str, Any] | None:
    with _lock, connect() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    return dict(row) if row else None


def list_projects(include_archived: bool = False) -> list[dict[str, Any]]:
    query = """SELECT p.*, COUNT(r.id) AS run_count, MAX(r.updated_at) AS last_activity_at
               FROM projects p LEFT JOIN runs r ON r.project_id=p.id"""
    if not include_archived:
        query += " WHERE p.status='active'"
    query += " GROUP BY p.id ORDER BY COALESCE(MAX(r.updated_at),p.updated_at) DESC"
    with _lock, connect() as conn:
        return [dict(row) for row in conn.execute(query)]


def update_project(project_id: str, **fields: Any) -> None:
    allowed = {"name", "description", "instructions"}
    if not fields or not set(fields).issubset(allowed):
        raise ValueError("Unsupported project update.")
    fields = {key: value.strip() for key, value in fields.items() if value is not None}
    if not fields:
        return
    fields["updated_at"] = now()
    assignments = ", ".join(f"{key}=?" for key in fields)
    with _lock, connect() as conn:
        cursor = conn.execute(f"UPDATE projects SET {assignments} WHERE id=?", (*fields.values(), project_id))
        if cursor.rowcount == 0:
            raise KeyError("Project not found.")


def archive_project(project_id: str) -> None:
    with _lock, connect() as conn:
        cursor = conn.execute("UPDATE projects SET status='archived',updated_at=? WHERE id=?",
                              (now(), project_id))
        if cursor.rowcount == 0:
            raise KeyError("Project not found.")


def create_run(request: str, project_id: str | None = None) -> str:
    if project_id:
        project = get_project(project_id)
        if not project:
            raise KeyError("Project not found.")
        if project["status"] != "active":
            raise ValueError("Cannot start a run in an archived project.")
    else:
        project_id = create_project("Untitled project", "Automatically created for this development request.")
    run_id, stamp = str(uuid.uuid4()), now()
    with _lock, connect() as conn:
        conn.execute(
            "INSERT INTO runs(id,project_id,request,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (run_id, project_id, request.strip(), "planning", stamp, stamp))
    append_event(run_id, "request_created", {"request": request, "project_id": project_id})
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
        "runs": {"status", "plan_json", "result", "error", "pause_requested", "request",
                 "request_revision"},
        "tasks": {"status", "agent_id", "result", "error", "attempts", "max_attempts"},
        "agents": {"status", "private_context"},
        "projects": {"name", "description", "instructions", "status"},
    }
    if table not in allowed or not fields or not set(fields).issubset(allowed[table]):
        raise ValueError("Unsupported database update")
    fields["updated_at"] = now()
    assignments = ", ".join(f"{key}=?" for key in fields)
    with _lock, connect() as conn:
        cursor = conn.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*fields.values(), record_id))
        if cursor.rowcount == 0:
            raise KeyError(f"{table[:-1].capitalize()} not found: {record_id}")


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
        rows = conn.execute("SELECT * FROM runs WHERE project_id=? ORDER BY created_at DESC",
                            (project_id,)).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        row["plan"] = json.loads(row.pop("plan_json")) if row.get("plan_json") else None
        row["result"] = json.loads(row["result"]) if row.get("result") else None
    return result


def list_runs(limit: int = 50, offset: int = 0, project_id: str | None = None) -> list[dict[str, Any]]:
    limit, offset = max(1, min(int(limit), 100)), max(0, int(offset))
    query, params = "SELECT * FROM runs", []
    if project_id:
        query += " WHERE project_id=?"
        params.append(project_id)
    query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with _lock, connect() as conn:
        rows = conn.execute(query, params).fetchall()
    result = [dict(row) for row in rows]
    for row in result:
        row["plan"] = json.loads(row.pop("plan_json")) if row.get("plan_json") else None
        row["result"] = json.loads(row["result"]) if row.get("result") else None
    return result


def transition_run(run_id: str, expected_statuses: list[str], new_status: str, **fields: Any) -> bool:
    allowed = {"request", "request_revision", "plan_json", "result", "error", "pause_requested"}
    if not expected_statuses or not set(fields).issubset(allowed):
        raise ValueError("Invalid run transition.")
    values = {"status": new_status, **fields, "updated_at": now()}
    assignments = ", ".join(f"{key}=?" for key in values)
    placeholders = ",".join("?" for _ in expected_statuses)
    with _lock, connect() as conn:
        cursor = conn.execute(
            f"UPDATE runs SET {assignments} WHERE id=? AND status IN ({placeholders})",
            (*values.values(), run_id, *expected_statuses))
    return cursor.rowcount == 1


def supersede_plan_records(run_id: str) -> None:
    stamp = now()
    with _lock, connect() as conn:
        conn.execute("UPDATE tasks SET status='superseded',updated_at=? WHERE run_id=? AND status!='superseded'",
                     (stamp, run_id))
        conn.execute("UPDATE agents SET status='superseded',updated_at=? WHERE run_id=? AND status!='superseded'",
                     (stamp, run_id))


def add_message(run_id: str, sender_id: str, recipient_id: str | None, kind: str, content: str) -> str:
    message_id = str(uuid.uuid4())
    with _lock, connect() as conn:
        conn.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?)",
                     (message_id, run_id, sender_id, recipient_id, kind, content, now()))
    append_event(run_id, "message_recorded",
                 {"message_id": message_id, "sender_id": sender_id, "recipient_id": recipient_id, "kind": kind})
    return message_id


def put_knowledge(run_id: str, key: str, value: str, author_id: str) -> None:
    with _lock, connect() as conn:
        conn.execute("""INSERT INTO knowledge(id,run_id,key,value,author_id,created_at)
                        VALUES(?,?,?,?,?,?) ON CONFLICT(run_id,key) DO UPDATE SET value=excluded.value,
                        author_id=excluded.author_id,created_at=excluded.created_at""",
                     (str(uuid.uuid4()), run_id, key, value, author_id, now()))


def get_knowledge(run_id: str) -> list[dict[str, Any]]:
    return list_for_run("knowledge", run_id)


def claim_file(project_id: str, path: str, agent_id: str, run_id: str) -> tuple[bool, str | None]:
    with _lock, connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT owner_agent_id,owner_run_id FROM file_ownership WHERE project_id=? AND path=?",
                           (project_id, path)).fetchone()
        if row and row["owner_agent_id"] != agent_id:
            owner_run = conn.execute("SELECT status FROM runs WHERE id=?", (row["owner_run_id"],)).fetchone()
            if not owner_run or owner_run["status"] not in {"completed", "failed", "cancelled"}:
                return False, row["owner_agent_id"]
        conn.execute("""INSERT INTO file_ownership(project_id,path,owner_agent_id,owner_run_id,updated_at)
                        VALUES(?,?,?,?,?) ON CONFLICT(project_id,path) DO UPDATE SET
                        owner_agent_id=excluded.owner_agent_id,owner_run_id=excluded.owner_run_id,
                        updated_at=excluded.updated_at""",
                     (project_id, path, agent_id, run_id, now()))
        return True, agent_id


def transfer_file_ownership(project_id: str, path: str, new_agent_id: str, new_run_id: str) -> str | None:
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


def append_event(run_id: str, event_type: str, payload: dict[str, Any] | None = None) -> int:
    with _lock, connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        sequence = conn.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM run_events WHERE run_id=?",
                                (run_id,)).fetchone()[0]
        info = {row["name"]: row for row in conn.execute("PRAGMA table_info(run_events)")}
        if info["id"]["type"].upper() == "INTEGER":
            cursor = conn.execute(
                "INSERT INTO run_events(run_id,sequence,event_type,payload,created_at) VALUES(?,?,?,?,?)",
                (run_id, sequence, event_type, json.dumps(payload or {}, default=str), now()))
            event_id = cursor.lastrowid
        else:
            event_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO run_events(id,run_id,sequence,event_type,payload,created_at) VALUES(?,?,?,?,?,?)",
                (event_id, run_id, sequence, event_type, json.dumps(payload or {}, default=str), now()))
        return int(sequence)


def add_event(run_id: str, event_type: str, payload: dict[str, Any] | None = None) -> int:
    return append_event(run_id, event_type, payload)


def list_events(run_id: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]:
    with _lock, connect() as conn:
        rows = conn.execute(
            "SELECT * FROM run_events WHERE run_id=? AND sequence>? ORDER BY sequence LIMIT ?",
            (run_id, after, max(1, min(int(limit), 500)))).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        payload = item.get("payload", "{}")
        item["payload"] = json.loads(payload or "{}")
        result.append(item)
    return result


def get_run_project_id(run_id: str) -> str | None:
    with _lock, connect() as conn:
        row = conn.execute("SELECT project_id FROM runs WHERE id=?", (run_id,)).fetchone()
    return row["project_id"] if row else None


def save_plan(run_id: str, plan: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    agents, tasks = plan.get("agents", []), plan.get("tasks", [])
    if not isinstance(agents, list) or not isinstance(tasks, list) or not agents or not tasks:
        raise ValueError("A plan must contain agents and tasks.")
    agent_ids: dict[str, str] = {}
    task_ids: dict[str, str] = {}
    for agent in agents:
        if not isinstance(agent, dict):
            raise ValueError("Invalid agent definition.")
        for key in ("name", "role", "expertise", "instructions"):
            if not isinstance(agent.get(key), str) or not agent[key].strip():
                raise ValueError(f"Invalid agent definition: missing {key}.")
        if agent["name"] in agent_ids:
            raise ValueError(f"Duplicate agent name: {agent['name']}")
        agent_ids[agent["name"]] = str(uuid.uuid4())
    for task in tasks:
        if not isinstance(task, dict) or task.get("agent") not in agent_ids:
            raise ValueError(f"Task references unknown agent: {task.get('agent') if isinstance(task, dict) else 'invalid task'}")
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


def recover_interrupted_runs() -> int:
    stamp = now()
    with _lock, connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute("SELECT id FROM runs WHERE status IN ('planning','running','paused','cancellation_requested')").fetchall()
        run_ids = [row["id"] for row in rows]
        for run_id in run_ids:
            conn.execute("UPDATE tasks SET status='failed',error='Backend restarted during task execution',updated_at=? WHERE run_id=? AND status='running'",
                         (stamp, run_id))
            conn.execute("UPDATE tasks SET status='cancelled',error='Run interrupted by backend restart',updated_at=? WHERE run_id=? AND status='pending'",
                         (stamp, run_id))
            conn.execute("UPDATE agents SET status='interrupted',updated_at=? WHERE run_id=? AND status IN ('created','working','idle')",
                         (stamp, run_id))
            conn.execute("UPDATE runs SET status='failed',error='Backend restarted; start a new run to continue',updated_at=? WHERE id=?",
                         (stamp, run_id))
    return len(run_ids)
