# Frontend/backend integration contract

**Integration target:** the API implemented on `features/core-features` and documented in `backend/API.md`. The earlier `backend/core-engine` branch does not yet expose the complete V1 contract; integrate PR #3 before treating the full frontend as deployable against that branch.

## API mapping

| UI workflow | Backend contract |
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
| Agents / tasks / messages / events | `GET /api/runs/{run_id}/agents`, `/tasks`, `/messages`, `/events` |
| Project file manifest | `GET /api/projects/{project_id}/files` returns `[{run_id,path}]` |
| Read workspace file | `GET /api/runs/{run_id}/files/{path}` returns `{path,content}` |

The UI polls persisted records every three seconds. The API does not currently provide SSE/WebSocket events. The UI stops polling once the selected run reaches a terminal state; use Refresh to reload history.

## Data integrity

- The frontend contains no sample/demo agents, tasks, projects, messages, events or progress values.
- The green connected state is shown only after `GET /health` responds with `status: "ok"`.
- Failed API requests clear stale selected-run records and display an error.
- Empty states are rendered only after successful API responses with empty arrays.
- Main Manager plan agents/tasks are read from the persisted `run.plan`; execution status comes from task/agent records.
- The network uses only persisted messages where both sender and recipient IDs match actual agents in the selected run. Broadcasts and Manager-to-agent messages remain visible in message history but are not drawn as agent-to-agent links.
- Task statuses and dependency names are displayed. There is no numeric task progress field in the contract, so no progress percentages are inferred.
- Project file manifests and actual file contents are available. The current API does not provide a Git diff or file-change metadata endpoint; the UI does not fabricate diffs.

## Lifecycle semantics

- A plan is editable/approvable/rejectable only while the run status is `awaiting_approval`.
- Editing a pending request supersedes the previous plan's agent/task records and starts a new planning revision.
- Pause and cancellation are cooperative as documented by the backend.
- The UI sends lifecycle actions to their documented routes and refreshes from backend state; a success toast is shown only after a successful response.

## Mobile and deployment

The UI uses a collapsible touch navigation, fluid layouts, responsive dialogs and file contents that wrap. A Playwright viewport smoke test runs at 360px, 390px, 768px and 1280px and captures screenshots as a workflow artifact.

For phone access to a laptop-hosted server:
1. Bind the backend to `0.0.0.0` and serve the frontend on `0.0.0.0:4319`.
2. Configure `ORCA_CORS_ORIGINS` with the exact laptop frontend origin, e.g. `http://192.168.1.20:4319`.
3. Set the frontend API base URL to `http://192.168.1.20:8000` in Settings.
4. Use the laptop LAN IP from the phone; `127.0.0.1` on a phone points to the phone itself.

The UI has no authentication layer of its own; production deployment must be behind the backend's intended access controls/network boundary.
