# Orca AI

Orca AI is a dynamic multi-agent software engineering system coordinated by a permanent Main Agent Manager.

## Frontend

The dependency-free frontend uses HTML, CSS and vanilla JavaScript. It consumes the V1 API contract in `backend/API.md` from the `features/core-features` integration branch.

### Run locally

1. Start the backend:
   ```bash
   python -m pip install -e ".[dev]"
   uvicorn backend.api:app --host 0.0.0.0 --port 8000
   ```
2. In another terminal, serve the frontend on the port allowed by the backend's default CORS configuration:
   ```bash
   python -m http.server 4319 --bind 0.0.0.0
   ```
3. Open `http://localhost:4319`. Configure the API base URL in Settings if required.
4. For phone access on the same Wi-Fi, use the laptop's LAN IP in both the frontend URL and API base URL. Add the exact frontend origin to `ORCA_CORS_ORIGINS`.

### Current frontend capabilities

- Real project listing, creation, editing and archiving.
- Project-scoped development request submission and request history.
- Persisted Main Manager plan review, approval, rejection and pending-request editing.
- Pause, resume and cancel controls using backend lifecycle routes.
- Real agent/task/message/event records with polling.
- Agent communication graph derived from persisted agent-to-agent messages.
- Project workspace file manifests and actual file-content reads.
- Explicit disconnected, loading, empty, unavailable and error states.

**No demo/sample records or inferred task progress are included.** The API currently has no numeric task-progress or Git diff endpoint; the UI displays real task states, workspace file manifests and file contents without fabricating either.

### Frontend files

- `index.html` — application shell and responsive dialogs
- `styles.css` — responsive layout and mobile navigation
- `app.js` — backend client, polling and rendering
- `docs/FRONTEND_API_CONTRACT.md` — API mapping, limitations and mobile setup
- `tests/ui-smoke.mjs` — viewport smoke tests
