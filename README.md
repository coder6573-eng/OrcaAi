# Orca AI

Orca AI is an intelligent engineering command center for a dynamic multi-agent software engineering system. A permanent Main Agent Manager analyzes development requests, creates task-specific specialist agents, delegates work and coordinates collaboration.

## Frontend preview

The current UI is a dependency-free, responsive frontend preview built with HTML, CSS and vanilla JavaScript.

### Run locally

From the repository root, start a static file server:

```bash
python -m http.server 8000
```

Then open `http://localhost:8000`. No package installation or build step is required. Google Fonts are loaded remotely; CSS font fallbacks are provided.

### Current screens and interactions

- Command center overview with project progress, activity, agent roster and priority tasks
- Navigation structure for projects, tasks, agents, activity, agent network, files and settings
- Agent detail dialog with role, assignment, status and assigned files
- Responsive sidebar navigation for smaller screens
- Dark and light theme toggle
- Preview notice and explicit disconnected-runtime state

**Important:** This is a local preview. Dashboard metrics and records are illustrative sample data in `app.js`; they are not connected to a backend and must not be interpreted as live agent execution.

## Frontend structure

```
.
├── index.html
├── styles.css
├── app.js
└── docs/
    └── FRONTEND_API_CONTRACT.md
```

## Backend integration

The frontend is designed around dynamic data. It does not assume a fixed list of agents or fixed specialist roles. Proposed read models, event-stream envelope, lifecycle states and integration questions are documented in [docs/FRONTEND_API_CONTRACT.md](docs/FRONTEND_API_CONTRACT.md).

The Main Agent Manager and runtime remain the source of truth for agent lifecycle, task state, messages, project state and file ownership. UI commands will not be represented as successful until corresponding backend endpoints exist and confirm the operation.

## Development

Keep frontend presentation and API adapters modular as the application grows. Avoid adding dependencies without a clear need. Use a dedicated feature branch and submit changes through pull requests.
