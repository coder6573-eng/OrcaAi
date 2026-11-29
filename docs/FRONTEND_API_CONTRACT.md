# Frontend/backend integration contract

**Status:** Core-features API contract, 2026-11-29.

## Projects
- `GET /api/projects` — active project records; add `?include_archived=true` for archived.
- `POST /api/projects` — `{ "name": "...", "description": "...", "instructions": "..." }`.
- `GET /api/projects/{project_id}` — project metadata.
- `PATCH /api/projects/{project_id}` — update name, description or instructions.
- `DELETE /api/projects/{project_id}` — archive; does not delete runs or workspace data.
- `GET /api/projects/{project_id}/runs` — persisted project history.
- `POST /api/projects/{project_id}/runs` — create a request inside the project.
- `GET /api/projects/{project_id}/files` — actual file manifest across project runs.

## Requests and execution
- `GET /api/runs?limit=50&offset=0&project_id=...` — persisted run discovery.
- `POST /api/runs` or `POST /api/projects/{id}/runs` — create request; planning is asynchronous.
- `GET /api/runs/{run_id}` — request, status, plan, result, error, project_id and request_revision.
- `PATCH /api/runs/{run_id}` — edit request only while `awaiting_approval`.
- `POST /api/runs/{run_id}/approve` — atomically approve the persisted Main Manager plan; duplicate approvals return 409.
- `POST /api/runs/{run_id}/reject?reason=...` — reject a pending plan.
- `POST /api/runs/{run_id}/pause`, `/resume`, `/cancel` — lifecycle controls.
- `GET /api/runs/{run_id}/events` — append-only request and lifecycle history.
- `GET /api/runs/{run_id}/agents`, `/tasks`, `/messages` — actual persisted records.
- `GET /api/runs/{run_id}/files` and `/files/{path}` — actual workspace files.

## States
Run: `planning`, `awaiting_approval`, `running`, `paused`, `cancellation_requested`, `completed`, `failed`, `rejected`, `cancelled`.
Agent/task records may be `superseded` after a pending request is edited. Keep them in history but
present only IDs referenced by the current run.plan as the active plan.

## Plan response
The run's `plan` contains Main Manager-authored `summary`, `agents`, `tasks`, and backend-generated
`agent_ids`, `task_ids`, `request_revision`. Agent/task endpoints are authoritative for live state.
Never infer progress percentages from status.

## Data integrity
All displayed projects, runs, plans, agents, tasks, messages, events and files come from persisted
backend records or the actual workspace. Empty/error states must reflect API responses; no sample data.
The event endpoint is persisted polling, not SSE/WebSocket.

## CORS / mobile networking
The backend exposes an exact-origin allowlist configured with `ORCA_CORS_ORIGINS`.
For a LAN-hosted frontend, include its full origin (scheme, host and port); the browser API
base URL must point to the backend host reachable from the phone.

## Mobile
Plan review, request editing and lifecycle actions must fit narrow screens. Use stacked cards,
touch-friendly controls, wrapping long IDs, and no horizontal overflow. Validate at 360px, 390px,
768px and 1280px.
