from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any

from backend import db
from backend.config import settings



def migrate_legacy_workspaces() -> int:
    """Move legacy run-scoped directories into durable project roots without deleting data."""
    moved = 0
    for run in _legacy_runs():
        project = db.get_project(run["project_id"])
        if not project:
            continue
        old_path = settings.workspace_root / run["id"]
        if old_path.is_symlink():
            continue
        old_root = old_path.resolve()
        new_root = (settings.workspace_root / "projects" / project["workspace_key"]).resolve()
        if old_root == new_root or not old_root.exists():
            continue
        new_root.parent.mkdir(parents=True, exist_ok=True)
        if new_root.exists():
            continue
        shutil.move(str(old_root), str(new_root))
        for file_path in Workspace(new_root).list_files():
            db.transfer_file_ownership(run["project_id"], file_path, "legacy-manager", run["id"])
        moved += 1
    return moved


def _legacy_runs() -> list[dict[str, Any]]:
    result = []
    for project in db.list_projects():
        runs = db.list_project_runs(project["id"])
        if len(runs) == 1 and project["description"] == f"Workspace retained for legacy run {runs[0]['id']}":
            result.append(runs[0])
    return result

class WorkspaceError(RuntimeError):
    pass


class Workspace:
    """Persistent project filesystem with SQLite-backed, cross-run file ownership."""

    def __init__(self, root: Path, project_id: str | None = None, run_id: str | None = None):
        self.root = Path(root).resolve()
        self.project_id = project_id
        self.run_id = run_id
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, relative: str) -> Path:
        if not isinstance(relative, str) or not relative.strip():
            raise WorkspaceError("A non-empty relative path is required.")
        raw = self.root / relative
        cursor = self.root
        for part in Path(relative).parts:
            if part in {"", ".", ".."}:
                continue
            cursor = cursor / part
            if cursor.is_symlink():
                raise WorkspaceError("Symbolic links are not allowed in workspace paths.")
        candidate = raw.resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise WorkspaceError("Path escapes the assigned project workspace.")
        return candidate

    def list_files(self, path: str = ".") -> list[str]:
        target = self.resolve(path)
        if not target.exists():
            return []
        if target.is_file():
            return [target.relative_to(self.root).as_posix()]
        return sorted(p.relative_to(self.root).as_posix() for p in target.rglob("*")
                      if p.is_file() and not p.is_symlink() and not any(part.startswith(".") for part in p.relative_to(self.root).parts))

    def read_file(self, path: str) -> str:
        target = self.resolve(path)
        if not target.is_file():
            raise WorkspaceError(f"File does not exist: {path}")
        if target.stat().st_size > 1_000_000:
            raise WorkspaceError("Files larger than 1 MB cannot be read through the agent tool.")
        try:
            return target.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise WorkspaceError("Only UTF-8 text files can be read through this tool.") from exc

    def write_file(self, path: str, content: str, owner_id: str = "local") -> str:
        target = self.resolve(path)
        if not isinstance(content, str):
            raise WorkspaceError("File content must be text.")
        if len(content.encode("utf-8")) > 1_000_000:
            raise WorkspaceError("File writes are limited to 1 MB.")
        # Resolve the path before claiming ownership; never write through a symlink.
        cursor = self.root
        for part in Path(path).parts:
            if part in {"", ".", ".."}:
                continue
            cursor = cursor / part
            if cursor.is_symlink():
                raise WorkspaceError("Writing through symbolic links is not allowed.")
        relative = target.relative_to(self.root).as_posix()
        if self.project_id:
            if not self.run_id:
                raise WorkspaceError("Persistent project writes require an active run ID.")
            claimed, current_owner = db.claim_file(self.project_id, relative, owner_id, self.run_id)
            if not claimed:
                raise WorkspaceError(
                    f"File ownership conflict for {relative}: owned by agent {current_owner}. "
                    "The Main Manager must explicitly transfer ownership before another agent can edit it."
                )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} characters to {relative}; owner={owner_id}"

    def run_command(self, command: list[str]) -> str:
        raise WorkspaceError(
            "Agent command execution is unavailable in V1. Use the approved external build/test runner; "
            "the backend does not execute arbitrary project commands."
        )


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {"type": "function", "function": {"name": "list_files", "description": "List files in your persistent project workspace.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": []}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a UTF-8 project file.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Create or update a project file you own. Ownership is persistent across runs; another agent cannot overwrite it without an explicit manager transfer.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "send_message",
     "description": "Send a traceable message to another agent or the Main Manager. Use a recipient agent ID from the run roster; null means team-wide.",
     "parameters": {"type": "object", "properties": {"recipient_id": {"type": ["string", "null"]}, "kind": {"type": "string"}, "content": {"type": "string"}}, "required": ["kind", "content"]}}},
    {"type": "function", "function": {"name": "read_messages",
     "description": "Read collaboration history for handoffs and findings.",
     "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {"name": "read_shared_knowledge",
     "description": "Read shared project knowledge.",
     "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {"name": "publish_knowledge",
     "description": "Publish a reusable project fact or interface decision for the team.",
     "parameters": {"type": "object", "properties": {"key": {"type": "string"}, "value": {"type": "string"}}, "required": ["key", "value"]}}},
]
