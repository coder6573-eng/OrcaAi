# Orca Backend V1 API Contract

Base URL: `http://127.0.0.1:8000`

## Security and networking
- The API accepts unauthenticated requests only from loopback clients.
- Remote/LAN access requires `ORCA_API_TOKEN` and an `Authorization: Bearer <token>` header.
- Browser origins must be explicitly listed in `ORCA_CORS_ORIGINS` as comma-separated exact origins.
- Agent command execution is not exposed. The backend never runs arbitrary shell commands or project scripts.

## Projects
- `GET /api/projects?include_archived=false` — project list and run counts.
- `POST /api/projects` — create `{name, description?, instructions?}`.
- `GET /api/projects/{project_id}` — project metadata.
- `PATCH /api/projects/{project_id}` — update name, description or instructions.
- `DELETE /api/projects/{project_id}` — archive without deleting history or files.
- `GET /api/projects/{project_id}/runs` — persisted project run history.
- `POST /api/projects/{project_id}/runs` — create a request in the persistent project.
- `GET /api/projects/{project_id}/files` — project-wide file manifest with owning run IDs.
- `GET /api/projects/{project_id}/ownership` — persistent file ownership records.
- `POST /api/projects/{project_id}/ownership/transfer` — explicitly transfer a file to an agent belonging to a run in the same project.

Project files live under `ORCA_WORKSPACE_ROOT/projects/{project_id}` and persist between runs. Different projects have separate roots. Runs created without a selected project receive an automatically created project for backward compatibility.

## Runs and plans
- `GET /api/runs?limit=50&offset=0&project_id=...` — paginated run discovery.
- `POST /api/runs` — create request; body `{request, project_id?}`.
- `GET /api/runs/{run_id}` — request, status, plan, result, error and project_id.
- `PATCH /api/runs/{run_id}` — edit request only while `awaiting_approval`; previous plan records become `superseded`.
- `POST /api/runs/{run_id}/approve` — approve the persisted plan exactly once and execute it.
- `POST /api/runs/{run_id}/reject?reason=...` — reject a plan awaiting approval.
- `POST /api/runs/{run_id}/pause`, `/resume`, `/cancel` — lifecycle controls.
- `GET /api/runs/{run_id}/agents`, `/tasks`, `/messages` — persisted execution records.
- `GET /api/runs/{run_id}/files` and `/files/{path}` — project workspace files visible to the run.

Run states include `planning`, `awaiting_approval`, `running`, `paused`, `cancellation_requested`, `completed`, `failed`, `rejected` and `cancelled`. Agents move through `created`, `working`, `idle`, `completed`, `failed`, `rejected`, `cancelled` and `interrupted`. Tasks include `pending`, `running`, `completed`, `failed`, `blocked`, `rejected`, `cancelled` and `superseded`.

## Events and live updates
- `GET /api/runs/{run_id}/events?after=0&limit=200` — durable, ordered event polling. Persisted events are replayable after reconnect or backend restart.
- `GET /api/runs/{run_id}/events/stream` — Server-Sent Events with event IDs and `Last-Event-ID` resume support.

The UI should use polling as its dependable fallback (recommended every 2–3 seconds) and may use SSE for lower-latency updates. SSE disconnects do not lose events because the event log is persisted in SQLite.

## Execution and safety semantics
- Ready tasks assigned to different agents execute concurrently; one task per agent executes at a time.
- Dependencies are validated before plan persistence; unknown, duplicate and cyclic dependencies are rejected atomically.
- Task retries are bounded (plan-configured, maximum five attempts); exhausted failures block dependent work and fail the run.
- Cancellation and pause are cooperative. Active model requests cannot be forcefully interrupted; the runtime checks controls after each provider response and before tool execution.
- File ownership is stored in SQLite and enforced across agents, runs and backend restarts. A different agent cannot edit a file while its owning run is active. A later run may take over after the prior owner run reaches a terminal state, or a user may explicitly transfer ownership.
- The Main Manager reviews task reports and a bounded snapshot of actual project files before completing the run.
- Startup recovery marks in-flight runs failed and preserves all records; it does not silently restart partially executed tasks.
- SQLite uses WAL, foreign keys, busy timeout, additive schema migrations and durable event sequencing.

## Model configuration
The initial adapter supports OpenAI-compatible Chat Completions endpoints using `ORCA_API_KEY`, `ORCA_BASE_URL` and `ORCA_MODEL`. Provider-specific adapters and per-agent model routing are not included in V1.
