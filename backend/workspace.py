from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import Any

from backend.config import settings


class WorkspaceError(RuntimeError):
    pass


class Workspace:
    """Run-scoped filesystem with path containment and cooperative file ownership."""

    _ownership_lock = threading.RLock()
    _owners: dict[str, str] = {}

    def __init__(self, root: Path | None = None):
        self.root = (root or settings.workspace_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, relative: str) -> Path:
        candidate = (self.root / relative).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise WorkspaceError("Path escapes the assigned workspace.")
        return candidate

    def list_files(self, path: str = ".") -> list[str]:
        target = self.resolve(path)
        if not target.exists():
            return []
        if target.is_file():
            return [target.relative_to(self.root).as_posix()]
        return sorted(p.relative_to(self.root).as_posix() for p in target.rglob("*")
                      if p.is_file() and not any(part.startswith(".") for part in p.relative_to(self.root).parts))

    def read_file(self, path: str) -> str:
        target = self.resolve(path)
        if not target.is_file():
            raise WorkspaceError(f"File does not exist: {path}")
        if target.stat().st_size > 1_000_000:
            raise WorkspaceError("Files larger than 1 MB cannot be read through the agent tool.")
        return target.read_text(encoding="utf-8")

    def write_file(self, path: str, content: str, owner_id: str = "local") -> str:
        target = self.resolve(path)
        if len(content.encode("utf-8")) > 1_000_000:
            raise WorkspaceError("File writes are limited to 1 MB.")
        if target.exists() and target.is_symlink():
            raise WorkspaceError("Writing through symbolic links is not allowed.")
        key = str(target)
        with self._ownership_lock:
            current_owner = self._owners.get(key)
            if current_owner is not None and current_owner != owner_id:
                raise WorkspaceError(
                    f"File ownership conflict for {path}: owned by agent {current_owner}; "
                    f"agent {owner_id} cannot overwrite it."
                )
            self._owners[key] = owner_id
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} characters to {path}; owner={owner_id}"

    def run_command(self, command: list[str]) -> str:
        if not settings.enable_commands:
            raise WorkspaceError("Command execution is disabled. Set ORCA_ENABLE_COMMANDS=true to enable it.")
        if not command or len(command) > 12 or any(not isinstance(part, str) for part in command):
            raise WorkspaceError("Invalid command.")
        executable = Path(command[0]).name.lower()
        if executable not in {"python", "python3", "pytest", "git", "npm"}:
            raise WorkspaceError(f"Command is not allowlisted: {executable}")
        if any(part in {";", "&&", "||", "|", ">", "<", "$(", "`"} for part in command):
            raise WorkspaceError("Shell operators are not accepted.")
        try:
            result = subprocess.run(command, cwd=self.root, capture_output=True, text=True,
                                    timeout=settings.max_command_seconds, check=False, shell=False,
                                    env={**os.environ, "PYTHONUNBUFFERED": "1"})
        except subprocess.TimeoutExpired as exc:
            raise WorkspaceError(f"Command timed out after {settings.max_command_seconds}s.") from exc
        output = (result.stdout + "\n" + result.stderr).strip()
        return f"exit_code={result.returncode}\n{output[-12000:]}"


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {"type": "function", "function": {"name": "list_files", "description": "List files in your run's isolated project workspace.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": []}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a UTF-8 project file.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Create or replace a file you own in your run's isolated workspace. Another agent's file cannot be overwritten.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "run_command", "description": "Run an allowlisted command in this run's isolated workspace. May be disabled.",
     "parameters": {"type": "object", "properties": {"command": {"type": "array", "items": {"type": "string"}}}, "required": ["command"]}}},
]

TOOL_DEFINITIONS.extend([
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
])


def workspace_root_for_run(run_id: str, project_id: str | None = None, root: Path | None = None) -> Path:
    base = (root or settings.workspace_root).resolve()
    if project_id:
        return base / "projects" / project_id / "runs" / run_id
    return base / run_id
