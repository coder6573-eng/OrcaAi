# Frontend/backend integration contract

**Status:** Implemented against the backend contract on `backend/core-engine` as inspected on 2026-11-29.

## Existing endpoints consumed by the frontend

Base URL defaults to `http://127.0.0.1:8000` and can be changed in Settings.

- `GET /health` — connectivity and provider configuration check.
- `POST /api/runs` — create a run; body `{"request":"..."}`; response includes `run_id` and initial status.
- `GET /api/runs/{run_id}` — actual run record, status, request, timestamps, result and error.
- `POST /api/runs/{run_id}/cancel` — request cancellation.
- `GET /api/runs/{run_id}/agents` — actual dynamically created agent records.
- `GET /api/runs/{run_id}/tasks` — actual persisted task records and agent assignments.
- `GET /api/runs/{run_id}/messages` — actual persisted collaboration messages.

The client polls the run, agents, tasks and messages every three seconds while a run is active. Polling stops when the run reaches a terminal state. This matches the backend's current documented behavior; no SSE or WebSocket connection is assumed.

## Data integrity rules

- No sample, demo, fixture, fabricated or simulated records are included in the UI.
- Counts are calculated only from records returned by the backend.
- Missing records produce explicit empty states; a disconnected backend is not represented as an empty successful response.
- Agent network links are derived only from persisted messages with a recipient ID.
- No task progress percentage is shown because the current task schema does not expose progress.
- Projects and live file browsing are explicitly unavailable because the current backend does not expose those endpoints.
- Run IDs are stored locally to allow reconnection after reload. The API base URL is configurable for mobile devices connecting over a LAN.

## Backend gaps requested for integration

1. `GET /api/runs` with pagination and recent-run metadata, so a user can discover existing runs without manually pasting an ID.
2. A documented workspace/project model and read endpoints for projects and project metadata.
3. A run workspace file manifest endpoint (and eventually file content/diff endpoints) for a usable file explorer.
4. Structured agent lifecycle and task-reassignment events. The current persisted polling endpoints are sufficient for initial UI refresh but do not provide low-latency event delivery.
5. A CORS policy for explicitly configured frontend origins when the frontend and backend are served from different origins. Prefer same-origin reverse proxy in production.
6. A documented task progress field only if the runtime can report measured progress; the UI will not infer percentages from task status.

## Mobile notes

The layout uses a collapsible touch navigation, fluid single-column cards, wrapping identifiers/content, responsive dialogs and no fixed-width data tables. Verify at 360px, 390px, 768px and 1280px viewport widths on real browser/device emulation before release.
