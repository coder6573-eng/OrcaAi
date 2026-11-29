# Orca Backend API Contract

Base URL: http://127.0.0.1:8000

## Runs
- POST /api/runs — start an asynchronous run. Body: {"request":"Build ..."}.
- GET /api/runs/{run_id} — run status, plan, result or error.\n- POST /api/runs/{run_id}/cancel — request cooperative cancellation for an active run.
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
Independent ready tasks run concurrently (one task per agent at a time). Each run has an isolated workspace; first-writer file ownership prevents another agent from overwriting an owned path. Failed tasks are retried once by default. The Main Manager evaluates task reports plus an observed workspace manifest and bounded file-content snapshot before marking a run completed. Task ownership is currently process-local (it resets on backend restart); command execution remains disabled by default and is not an OS-level sandbox. Cancellation is cooperative and takes effect between provider/tool operations.\n\nThis API exposes persisted polling endpoints. WebSocket/SSE streaming is not implemented yet.
The frontend should poll run, task, agent and message endpoints until the run reaches a terminal state.

## Model configuration
The initial adapter supports OpenAI-compatible Chat Completions endpoints using ORCA_API_KEY,
ORCA_BASE_URL and ORCA_MODEL. Providers with incompatible tool-call formats need dedicated adapters.
