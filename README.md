# Orca AI

Orca AI is a dynamic multi-agent software engineering system coordinated by a permanent Main Agent Manager.

## Frontend

The dependency-free frontend uses HTML, CSS and vanilla JavaScript. It is integrated against the V1 routes implemented in `backend/api.py` on `backend/core-engine`. Note: the branch's `backend/API.md` currently lags the API implementation; see `docs/FRONTEND_API_CONTRACT.md` for the route mapping verified from source.

### Run locally

1. Start the backend:
   ```bash
   python -m pip install -e ".[dev]"
   uvicorn backend.api:app --host 0.0.0.0 --port 8000
   ```
2. In another terminal, serve the frontend:
   ```bash
   python -m http.server 4319 --bind 0.0.0.0
   ```
3. Open `http://localhost:4319`. Configure the API base URL in Settings if required.
4. For remote/mobile access, set `ORCA_API_TOKEN` and `ORCA_CORS_ORIGINS` on the backend. Enter the bearer token in frontend Settings. The token is held in the current browser tab's session storage. Use the laptop LAN IP from the phone, not `127.0.0.1`.

### Frontend capabilities

- Real project listing, creation, editing and archiving.
- Project-scoped development requests and persisted request history.
- Main Manager plan review, approval, rejection and pending-request editing.
- Pause, resume and cancel controls using backend lifecycle routes.
- Actual agent/task/message/event records with authenticated live SSE updates and a 15-second polling fallback.
- Agent network derived from persisted agent-to-agent messages.
- Shared project workspace file manifest, file contents and recorded file ownership.
- Explicit disconnected, loading, empty and error states. The connected indicator is green only after `GET /health` succeeds.

**No sample/demo records or inferred task progress are included.** The API has no numeric task-progress field or Git diff endpoint. The UI displays actual task states, workspace files, file contents and ownership metadata without fabricating percentages or diffs.

### Responsive validation

GitHub Actions runs Playwright checks at 360px, 390px, 768px and 1280px for horizontal overflow, mobile navigation, project-dialog sizing and truthful disconnected status. It also starts an isolated instance of the real backend API to test bearer authentication and project create/update/archive flows. Screenshots are uploaded as the `orca-ui-viewport-screenshots` artifact.

### Frontend files

- `index.html` — application shell and dialogs
- `styles.css` — responsive layout and mobile navigation
- `app.js` — backend API client, authenticated SSE updates, fallback polling and rendering
- `docs/FRONTEND_API_CONTRACT.md` — route mapping and known API limitations
- `tests/ui-smoke.mjs` — Playwright viewport tests
- `.github/workflows/ui-smoke.yml` — viewport CI workflow
