# Orca AI frontend integration contract

**Status:** Proposed frontend boundary — not an implemented backend API.

The current UI is a static, local preview. Every project, agent, task, metric and activity item in `app.js` is illustrative sample data. Do not present these records as live orchestration state.

## Integration principles

- The Main Agent Manager is the source of truth for dynamically created agents and task assignments.
- The frontend must not assume a fixed agent count, fixed role catalogue, or fixed agent names.
- Agent IDs, task IDs, project IDs and event IDs should be stable opaque identifiers.
- Runtime connection state must be distinct from agent state and from sample/demo mode.
- UI actions should be disabled or clearly marked unavailable until the corresponding backend capability exists.
- Events should be timestamped in UTC and include a sequence/cursor for reconnecting without gaps.

## Suggested read models

### Workspace snapshot

`GET /api/v1/workspaces/{workspaceId}/overview`

Returns workspace metadata, project summaries, aggregate counts and runtime connection status.

### Agents

`GET /api/v1/workspaces/{workspaceId}/agents`

Each agent record should include: `id`, `name`, `role`, `responsibilities`, `status`, `currentTaskId`, `createdAt`, `updatedAt`, and optional `parentAgentId`.

Agent status values should be extensible. Suggested initial values: `provisioning`, `idle`, `working`, `waiting`, `blocked`, `review`, `completed`, `failed`, `terminated`.

### Tasks

`GET /api/v1/workspaces/{workspaceId}/tasks`

Each task should include: `id`, `title`, `description`, `status`, `priority`, `assigneeAgentIds[]`, `dependencyTaskIds[]`, `progress`, `createdAt`, `updatedAt`, and optional `blockedReason`.

### Projects and files

`GET /api/v1/workspaces/{workspaceId}/projects`

`GET /api/v1/projects/{projectId}/files`

File ownership should support multiple contributors and history. Suggested fields: `path`, `projectId`, `branch`, `contributors[]`, `lastModifiedAt`, `changeStatus`, `diffUrl`.

### Collaboration history

`GET /api/v1/workspaces/{workspaceId}/messages?after={cursor}`

Messages should include: `id`, `conversationId`, `fromAgentId`, `toAgentIds[]`, `taskId`, `kind`, `content`, `createdAt`, and optional `references[]`.

Suggested message kinds: `message`, `finding`, `handoff`, `help_request`, `decision`, `status_update`.

## Live event stream

Preferred transport: Server-Sent Events at `GET /api/v1/workspaces/{workspaceId}/events` or a documented WebSocket equivalent.

Suggested event envelope:

```json
{
  "id": "event_opaque_id",
  "sequence": 42,
  "type": "agent.status_changed",
  "occurredAt": "2026-01-01T12:00:00Z",
  "workspaceId": "workspace_opaque_id",
  "projectId": "project_opaque_id",
  "payload": {}
}
```

The client should handle reconnects, duplicate events, unknown event types and stale snapshots. Event types should cover agent lifecycle, task lifecycle, collaboration messages, file changes, project updates and runtime connectivity.

## Write operations (future)

Potential commands include task creation, task cancellation, agent pause/resume and runtime connection management. These must be defined with the orchestration team, validated server-side, authorized by workspace permissions and return explicit accepted/rejected results. The UI must never simulate a successful backend mutation.

## Open questions for the Main Project Manager

1. Which API version and authentication mechanism will the runtime expose?
2. Will the event stream use SSE or WebSockets?
3. What are the canonical lifecycle states for agents and tasks?
4. How are workspace/project permissions represented?
5. Are file diffs and branch metadata served by Orca or delegated to a Git provider adapter?
