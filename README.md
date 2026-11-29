# Orca AI

Orca AI is a backend-driven multi-agent engineering command center. The browser UI reads persisted projects, plans, runs, agents, tasks, events and workspace files from the FastAPI backend. It does not ship sample or demo records.

## Backend

Requires Python 3.11 or newer.

```bash
python -m pip install -e ".[dev]"
uvicorn backend.api:app --host 0.0.0.0 --port 8000
```

Configure the provider using the variables in `.env.example`. Keep API keys out of source control. The backend defaults to localhost CORS origins; set `ORCA_CORS_ORIGINS` to the exact origin serving the frontend.

## Frontend

Serve the repository root as static files:

```bash
python -m http.server 4319 --bind 0.0.0.0
```

Open `http://127.0.0.1:4319`. In Settings, set the API base URL to the reachable backend address. For a phone on the same Wi-Fi, use the laptop's LAN IP (for example, `http://192.168.1.20:8000`) rather than `127.0.0.1`, and allow the frontend origin `http://192.168.1.20:4319` in `ORCA_CORS_ORIGINS`.

## Workflow

1. Create or open a project.
2. Submit a project-scoped development request.
3. Review the Main Manager's persisted plan and task assignments.
4. Edit the request to regenerate the plan, or approve/reject it.
5. Follow execution, pause/resume/cancel when supported, and inspect results and persisted events.
6. Browse files returned by the actual backend workspace manifest.

Projects and run history are persisted in SQLite. Current project workspace paths are documented in `docs/FRONTEND_API_CONTRACT.md`; shared working-tree semantics across runs remain an integration item.

## Validation

`pytest` exercises the actual FastAPI app, SQLite, Main Manager, AgentRuntime, tool dispatch and Workspace using a deterministic provider boundary. GitHub Actions also runs a JavaScript syntax check and frontend entrypoint checks. Browser-level and physical-device viewport tests are still required before V1 release.
