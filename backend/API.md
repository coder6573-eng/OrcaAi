# Orca Backend API Contract

Base URL: http://127.0.0.1:8000

## Runs
- POST /api/runs — start an asynchronous run. Body: {"request":"Build ..."}.
- GET /api/runs/{run_id} — run status, plan, result or error.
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
Task: pending, running, completed.

## Live updates
This initial API exposes persisted polling endpoints. WebSocket/SSE streaming is not implemented yet.
The frontend should poll run, task, agent and message endpoints until the run reaches a terminal state.

## Model configuration
The initial adapter supports OpenAI-compatible Chat Completions endpoints using ORCA_API_KEY,
ORCA_BASE_URL and ORCA_MODEL. Providers with incompatible tool-call formats need dedicated adapters.
