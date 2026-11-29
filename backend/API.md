# Orca Backend API Contract

Base URL: http://127.0.0.1:8000

## Projects

- GET /api/projects — list active projects. Add `?include_archived=true` to include archived projects.
- POST /api/projects — create a project. Body: `{"name":"Website","description":"...","instructions":"..." }`.
- GET /api/projects/{project_id} — retrieve project settings and metadata.
- PATCH /api/projects/{project_id} — update one or more of `name`, `description`, and `instructions`.
- DELETE /api/projects/{project_id} — archive the project. Runs and history are retained.
- GET /api/projects/{project_id}/runs — list the project's development history.
- POST /api/projects/{project_id}/runs — start a development request in a project. Body: `{"request":"Build ..." }`. Project instructions and description are added to the planner context.

Project records have stable opaque IDs. Archived projects remain readable and their history is preserved, but new runs are rejected.

## Runs

- POST /api/runs — start an ungrouped run. Body: `{"request":"Build ..." }`.
- GET /api/runs/{run_id} — run status, plan, result or error; includes `project_id` when associated with a project.
- GET /api/runs/{run_id}/agents — dynamically generated agents and lifecycle states.
- GET /api/runs/{run_id}/tasks — tasks, assignments, dependencies and results.
- GET /api/runs/{run_id}/messages — collaboration history.
- POST /api/runs/{run_id}/messages — publish a message with sender_id, recipient_id, kind and content.
- GET /api/runs/{run_id}/knowledge — shared project knowledge.
- PUT /api/runs/{run_id}/knowledge — upsert shared knowledge with key, value and author_id.

## Health

- GET /health — service health and whether a model key is configured.

## States

Run: planning, running, completed, failed.
Agent: idle, working.
Task: pending, running, completed, failed.

## Live updates

This initial API exposes persisted polling endpoints. WebSocket/SSE streaming is not implemented yet.
The frontend should poll run, task, agent and message endpoints until the run reaches a terminal state.

## Model configuration

The initial adapter supports OpenAI-compatible Chat Completions endpoints using ORCA_API_KEY,
ORCA_BASE_URL and ORCA_MODEL. Providers with incompatible tool-call formats need dedicated adapters.
