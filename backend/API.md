# Orca Backend V1 API Contract

Base URL: `http://127.0.0.1:8000`

This document describes the routes implemented in `backend/api.py`. All protected routes require either a loopback client (when no API token is configured) or a valid bearer token (when `ORCA_API_TOKEN` is configured).

## Security and networking

- `GET /health` is public and reports service health, whether a model provider is configured, and the active API-auth mode.
- Without `ORCA_API_TOKEN`, protected API requests are accepted only from loopback clients.
- When `ORCA_API_TOKEN` is set, protected requests require `Authorization: Bearer <token>`.
- Browser origins must be explicitly listed in `ORCA_CORS_ORIGINS` as comma-separated exact origins. The default allowlist is empty.
- The backend does not expose arbitrary shell-command execution or project-script execution to agents.
- Use HTTPS when exposing the API outside a trusted local network. Do not commit API tokens or provider credentials.

## Projects

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/projects?include_archived=false` | List projects and run counts. |
| POST | `/api/projects` | Create a project with `{name, description?, instructions?}`. Returns 201. |
| GET | `/api/projects/{project_id}` | Read project metadata. |
| PATCH | `/api/projects/{project_id}` | Update one or more of `name`, `description`, or `instructions`. |
| DELETE | `/api/projects/{project_id}` | Archive a project; history and files are retained. |
| GET | `/api/projects/{project_id}/runs` | List persisted runs belonging to a project. |
| POST | `/api/projects/{project_id}/runs` | Create a run in the project with `{request}`. Returns 202. |
| GET | `/api/projects/{project_id}/files` | List the project workspace file manifest, including owning run IDs. |
| GET | `/api/projects/{project_id}/ownership` | Read persisted file-ownership records. |
| POST | `/api/projects/{project_id}/ownership/transfer` | Transfer file ownership using `{path, new_agent_id, new_run_id}`. |

Project files live under `ORCA_WORKSPACE_ROOT/projects/{workspace_key}` and persist between runs. Different projects have separate roots. Runs created without a selected project receive an automatically created project for backward compatibility.

Ownership transfer is restricted to an agent belonging to a run in the same project. The requested path is normalized and checked against the project workspace before ownership changes.

## Runs and plan lifecycle

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/runs?limit=50&offset=0&project_id=...` | Paginated run discovery; limit is 1–100 and offset must be non-negative. |
| POST | `/api/runs` | Create a run with `{request, project_id?}`. Returns 202. |
| GET | `/api/runs/{run_id}` | Read request, status, persisted plan, result, error, and project ID. |
| PATCH | `/api/runs/{run_id}` | Edit a request only while its plan is awaiting approval; starts a new planning revision. |
| POST | `/api/runs/{run_id}/approve` | Approve the persisted plan exactly once and begin execution. Returns 202. |
| POST | `/api/runs/{run_id}/reject?reason=...` | Reject a plan awaiting approval. |
| POST | `/api/runs/{run_id}/pause` | Request cooperative pause. Returns 202. |
| POST | `/api/runs/{run_id}/resume` | Resume a paused run. Returns 202. |
| POST | `/api/runs/{run_id}/cancel` | Request cancellation, or cancel a plan before approval. Returns 202 for accepted requests. |

Run states include `planning`, `awaiting_approval`, `running`, `paused`, `cancellation_requested`, `completed`, `failed`, `rejected`, and `cancelled`.

A plan can be edited, approved, or rejected only while the run is `awaiting_approval`. Approval transitions the persisted plan to execution; it does not ask the planner to generate a different plan. Editing supersedes the prior plan's agent/task records and creates a new planning revision.

Pause and cancellation are cooperative. An active provider request cannot be force-killed; the runtime checks control state after provider responses and before tool execution. Startup recovery marks interrupted in-flight runs failed and preserves their records rather than silently restarting partially completed work.

## Agents, tasks, messages, and shared knowledge

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/runs/{run_id}/agents` | List persisted agents for a run. |
| GET | `/api/runs/{run_id}/tasks` | List persisted tasks and their states. |
| GET | `/api/runs/{run_id}/messages` | Read the run's collaboration history. |
| POST | `/api/runs/{run_id}/messages` | Add a message using `{sender_id, recipient_id?, kind?, content}`. Returns 201. |
| GET | `/api/runs/{run_id}/knowledge` | Read shared run knowledge. |
| PUT | `/api/runs/{run_id}/knowledge` | Add or update a knowledge entry using `{key, value, author_id?}`. |

For message and knowledge writes, the sender/author must be `manager` or an agent belonging to the same run. A recipient, when supplied, must also belong to that run.

## Workspace files

- `GET /api/runs/{run_id}/files` returns the file manifest visible through the run's project workspace.
- `GET /api/runs/{run_id}/files/{path}` returns `{path, content}` for a text file.
- `GET /api/projects/{project_id}/files` returns the project-wide manifest with owning run IDs.
- `GET /api/projects/{project_id}/ownership` returns durable ownership records.

Workspace paths are validated by the workspace layer. Path traversal, symlink escapes, and oversized text writes are rejected. The V1 API does not provide a Git diff endpoint or versioned file-change history.

## Events and live updates

- `GET /api/runs/{run_id}/events?after=0&limit=200` returns durable, ordered events. The limit is 1–500.
- `GET /api/runs/{run_id}/events/stream` provides Server-Sent Events (SSE), event IDs, and reconnect support through the `Last-Event-ID` header.

The frontend may poll the events endpoint as a dependable fallback (recommended every 2–3 seconds) or consume SSE for lower-latency updates. Events are persisted in SQLite, so reconnecting with the last observed event ID does not discard earlier events.

## Execution and safety semantics

- Ready tasks assigned to different agents may execute concurrently; one task per agent executes at a time.
- Dependencies are validated before plan persistence. Unknown, duplicate, self-referential, and cyclic dependencies are rejected.
- Task retries are bounded by the plan and capped at five attempts; exhausted failures block dependent work and fail the run.
- File ownership is stored in SQLite and enforced across agents, runs, and backend restarts. A different agent cannot edit a file while its owning run is active. A later run may take ownership after the prior owner run reaches a terminal state, or a user may explicitly transfer ownership.
- The Main Manager reviews task reports and a bounded snapshot of actual project files before completing the run.
- SQLite uses WAL, foreign keys, a busy timeout, additive schema migrations, and durable event sequencing.

## Model configuration

The initial adapter supports OpenAI-compatible Chat Completions endpoints using `ORCA_API_KEY`, `ORCA_BASE_URL`, and `ORCA_MODEL`. Provider-specific adapters and per-agent model routing are not included in V1.
