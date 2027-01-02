# Frontend/backend integration contract

**Integration target:** `backend/api.py` on `backend/core-engine`, currently reporting FastAPI version `1.0.0`. The branch's `backend/API.md` is stale and does not yet document all routes implemented in the API module; a documentation update has been requested on backend PR #2.

## API mapping

| UI workflow | Implemented API route |
|---|---|
| Verify backend | `GET /health` |
| List projects | `GET /api/projects?include_archived=true` |
| Create project | `POST /api/projects` with `name`, `description`, `instructions` |
| Edit project | `PATCH /api/projects/{project_id}` |
| Archive project | `DELETE /api/projects/{project_id}` |
| Project request history | `GET /api/projects/{project_id}/runs` |
| List requests | `GET /api/runs?limit=100&offset=0[&project_id=...]` |
| Create request | `POST /api/projects/{project_id}/runs` or `POST /api/runs` |
| Edit pending request | `PATCH /api/runs/{run_id}` |
| Read persisted plan/status | `GET /api/runs/{run_id}` |
| Approve / reject plan | `POST /api/runs/{run_id}/approve`, `POST /api/runs/{run_id}/reject?reason=...` |
| Pause / resume / cancel | `POST /api/runs/{run_id}/pause`, `/resume`, `/cancel` |
| Agents / tasks / messages / events | `GET /api/runs/{run_id}/agents`, `/tasks`, `/messages`, `/events?limit=500` |
| Project file manifest | `GET /api/projects/{project_id}/files` returns `[{run_id,path}]` |
| File ownership | `GET /api/projects/{project_id}/ownership` |
| Read workspace file | `GET /api/runs/{run_id}/files/{path}` returns `{path,content}` |
| Optional event stream | `GET /api/runs/{run_id}/events/stream` (authenticated SSE with `Last-Event-ID` replay; the UI reconnects with bounded backoff and keeps 15-second polling as a fallback) |

## Authentication and mobile network access

- `GET /health` is public and is the only endpoint used to set the green connected state.
- When `ORCA_API_TOKEN` is configured, protected requests require `Authorization: Bearer <token>`. The Settings screen accepts this token and stores it in the current browser tab's session storage.
- Without a token, the backend restricts protected API access to loopback clients. Remote/mobile access therefore requires configuring `ORCA_API_TOKEN`.
- Configure `ORCA_CORS_ORIGINS` with the exact frontend origin. The current backend config defaults to an empty CORS allowlist.
- Use the laptop LAN IP from the phone; `127.0.0.1` on a phone points to the phone itself.

## Data integrity

- The frontend contains no sample/demo agents, tasks, projects, messages, events or progress values.
- The green connected state is shown only after `GET /health` responds with `status: "ok"`.
- Failed API requests clear stale selected-run records and display an error. Empty states are shown only after successful API responses with empty arrays.
- Main Manager plan agents/tasks are read from the persisted `run.plan`; execution state comes from task/agent records.
- The network uses only persisted messages where both sender and recipient IDs match actual agents in the selected run. Broadcasts and Manager-to-agent messages remain in message history but are not drawn as agent-to-agent links.
- Task statuses and dependency names are displayed. The API has no numeric task-progress field, so no progress percentages are inferred.
- Project files are read from the shared persistent project workspace. The UI displays actual file paths, file contents and backend-recorded ownership metadata.
- The current API does not provide a Git diff endpoint or versioned file-change history; the UI does not fabricate diffs.

## Lifecycle semantics

- A plan is editable/approvable/rejectable only while the run status is `awaiting_approval`.
- Editing a pending request supersedes previous plan agent/task records and starts a new planning revision.
- Pause and cancellation are cooperative as implemented by the backend.
- The UI sends lifecycle actions to documented API routes and refreshes from backend state; a success toast is shown only after a successful response.
- The frontend consumes the authenticated SSE endpoint for live run events, replays from the last received sequence after reconnecting, and refreshes persisted run records when events arrive. A 15-second polling fallback keeps the UI current if streaming is unavailable. The stream is stopped when the selected run becomes terminal or changes.

## Responsive validation

Playwright checks run at 360px, 390px, 768px and 1280px for horizontal overflow, mobile navigation, responsive project dialog sizing and truthful disconnected state. The workflow also starts an isolated instance of the actual `backend/core-engine` API with a temporary SQLite database and bearer token, then verifies authenticated project creation, editing and archiving plus invalid-token disconnected behavior. Screenshots are uploaded as a GitHub Actions artifact named `orca-ui-viewport-screenshots`.
