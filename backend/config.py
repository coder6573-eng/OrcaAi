from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    api_key: str = os.getenv("ORCA_API_KEY", "")
    provider: str = os.getenv("ORCA_PROVIDER", "openai-compatible")
    base_url: str = os.getenv("ORCA_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model: str = os.getenv("ORCA_MODEL", "gpt-4o-mini")
    request_timeout: int = int(os.getenv("ORCA_REQUEST_TIMEOUT", "90"))
    database_path: Path = Path(os.getenv("ORCA_DATABASE_PATH", ".orca/orca.db"))
    workspace_root: Path = Path(os.getenv("ORCA_WORKSPACE_ROOT", "workspace")).resolve()
    max_agents: int = int(os.getenv("ORCA_MAX_AGENTS", "8"))
    max_tool_rounds: int = int(os.getenv("ORCA_MAX_TOOL_ROUNDS", "12"))
    max_command_seconds: int = int(os.getenv("ORCA_MAX_COMMAND_SECONDS", "30"))
    enable_commands: bool = os.getenv("ORCA_ENABLE_COMMANDS", "false").lower() == "true"
    host: str = os.getenv("ORCA_HOST", "127.0.0.1")
    port: int = int(os.getenv("ORCA_PORT", "8000"))
    cors_origins: tuple[str, ...] = tuple(
        origin.strip() for origin in os.getenv(
            "ORCA_CORS_ORIGINS",
            "http://localhost:4319,http://127.0.0.1:4319"
        ).split(",") if origin.strip()
    )


settings = Settings()
