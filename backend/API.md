# Orca Backend API Contract

Base URL: http://127.0.0.1:8000

## Runs
- POST /api/runs — start an asynchronous run. Body: {"request":"Build ..."}.
- GET /api/runs/{run_id} — run status, plan, result or error.
- POST /api/runs/{run_id}/cancel — request cooperative cancellation for an active run.
- GET /api/runs/{run_id}/agents — dynamically generated agents and lifecycle states.
- GET /api/runs/{run_id}/tasks — tasks, assignments, dependencies and results.
- GET /api/runs/{run_id}/messages — collaboration history.
- POST /api/runs/{run_id}/messages — publish a message with sender_id, recipient_id, kind and content.
- GET /api/runs/{run_id}/knowledge — shared project knowledge.
- PUT /api/runs/{run_id}/knowledge — upsert shared knowledge with key, value and author_id.

## Health
- GET /health — service health and whether a model key is configured.

## States
Run: planning, awaiting_approval, running, paused, cancellation_requested, completed, failed, rejected, cancelled.
Agent: idle, working, failed, cancelled, superseded.
Task: pending, running, completed, failed, cancelled, superseded.

## Live updates
Independent ready tasks run concurrently (one task per agent at a time). Each run has an isolated workspace; first-writer file ownership prevents another agent from overwriting an owned path. Failed tasks are retried once by default. The Main Manager evaluates task reports plus an observed workspace manifest and bounded file-content snapshot before marking a run completed. Task ownership is currently process-local (it resets on backend restart); command execution remains disabled by default and is not an OS-level sandbox. Cancellation is cooperative and takes effect between provider/tool operations.

This API exposes persisted polling endpoints. WebSocket/SSE streaming is not implemented yet.
The frontend should poll run, task, agent and message endpoints until the run reaches a terminal state.

## Model configuration
The initial adapter supports OpenAI-compatible Chat Completions endpoints using ORCA_API_KEY,
ORCA_BASE_URL and ORCA_MODEL. Providers with incompatible tool-call formats need dedicated adapters.


## Deterministic end-to-end demonstration
Install the project with `python -m pip install -e ".[dev]"`, then run
`python examples/end_to_end_demo.py`. The demo uses a deterministic mock provider and runtime,
requires no API key, and exercises dynamic planning, two parallel agents, workspace writes,
collaboration messages and manager approval. It validates orchestration mechanics, not live model quality.


## Projects
- GET /api/projects — active projects; use `?include_archived=true` to include archived records.
- POST /api/projects — create a project with name, description and instructions.
- GET /api/projects/{project_id} — retrieve project metadata.
- PATCH /api/projects/{project_id} — update project metadata.
- DELETE /api/projects/{project_id} — archive without deleting history.
- GET /api/projects/{project_id}/runs — persisted project history.
- POST /api/projects/{project_id}/runs — create a project-scoped request.
- GET /api/projects/{project_id}/files — file manifest across actual project runs.

## Request review and lifecycle
- GET /api/runs?limit=50&offset=0&project_id=... — persisted run discovery.
- PATCH /api/runs/{run_id} — edit request only while status is awaiting_approval; previous plan records are marked superseded, not deleted.
- POST /api/runs/{run_id}/approve — atomically claim approval and execute the persisted Main Manager plan. Duplicate approvals return 409.
- POST /api/runs/{run_id}/reject?reason=... — reject a pending plan.
- POST /api/runs/{run_id}/pause and /resume — cooperative execution pause/resume.
- POST /api/runs/{run_id}/cancel — cancel planning or execution, or cancel an unapproved plan.
- GET /api/runs/{run_id}/events — append-only request and lifecycle history.
- GET /api/runs/{run_id}/files — actual workspace manifest.
- GET /api/runs/{run_id}/files/{path} — read an actual workspace file.

## Workspace isolation
Runs without a project retain `ORCA_WORKSPACE_ROOT/{run_id}`.
Project runs use `ORCA_WORKSPACE_ROOT/projects/{project_id}/runs/{run_id}`.
This is implemented by the existing AgentRuntime and Workspace, not a second execution system.

## Lifecycle semantics and limitations
The Main Manager generates and persists the plan before execution. The request remains in
`awaiting_approval` until an explicit approve action. Editing a pending request supersedes the
previous plan's agent/task records and retains them for history. Reject is terminal. Pause is
cooperative: an in-flight provider/tool call is allowed to finish before the scheduler pauses.
Cancellation is cooperative. Lifecycle events are persisted in SQLite. Schema changes are additive.


## Browser and mobile frontend origins
Set `ORCA_CORS_ORIGINS` to a comma-separated allowlist of exact frontend origins.
The development default permits `http://localhost:4319` and `http://127.0.0.1:4319`.
For a phone connecting to a laptop-hosted frontend, include the laptop LAN origin
(e.g. `http://192.168.1.20:4319`) and configure the frontend API base URL to the laptop's
backend address. Do not use a wildcard origin for credentialed requests.
