# Orca AI

Orca AI is a dynamic multi-agent software engineering system coordinated by a permanent Main Agent Manager.

## Frontend

The dependency-free frontend uses HTML, CSS and vanilla JavaScript and consumes the real backend API documented in `backend/API.md`.

### Run locally

1. Start the backend from the repository root:
   ```bash
   python -m pip install -e ".[dev]"
   uvicorn backend.api:app --host 0.0.0.0 --port 8000
   ```
2. In another terminal, serve the frontend:
   ```bash
   python -m http.server 8080
   ```
3. Open `http://localhost:8080`, then use Settings to confirm the backend URL if needed.
4. On a phone using the same Wi-Fi, use the laptop's LAN IP with port `8000` as the API base URL. Configure the backend's allowed CORS origins or serve the UI and API behind a same-origin reverse proxy.

### Current behavior

- Start a real run through `POST /api/runs`.
- Reconnect to a known run ID.
- Poll actual run, agent, task and collaboration-message records.
- Derive communication links from actual addressed messages.
- Request cancellation through the backend.
- Show explicit empty/unavailable states for project and file views because those APIs are not currently exposed.

**No sample or demo data is included.** If the backend is unreachable, the interface reports the connection error instead of inventing workspace activity. Task progress percentages are intentionally omitted because the backend does not currently provide a measured progress field.

## Frontend structure

- `index.html` — application shell and dialogs
- `styles.css` — responsive mobile-first visual system
- `app.js` — API client, polling and backend-driven rendering
- `docs/FRONTEND_API_CONTRACT.md` — endpoint mapping and integration gaps
