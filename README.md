# Orca AI

Orca AI is a planned dynamic multi-agent AI software engineering system. Its goal is to coordinate specialized AI agents that can analyze development requests, plan and implement changes, communicate with one another, and verify their work.

> **Project status:** The repository currently contains only this README. The architecture and capabilities described below are project goals, not claims about working software. No application implementation, automated tests, or operational agent workflow was present during this documentation review.

## Vision

A permanent **Main Agent Manager** acts as the entry point for development requests. It interprets the request, examines the project, determines what work is needed, creates an appropriate set of specialized subagents, and coordinates their work through completion.

Subagents are created for the needs of each task. They are not intended to be a fixed collection of hardcoded roles. The manager should define each agent's purpose, expertise, instructions, responsibilities, and permitted workspace based on the current request.

The system should support both independent execution and meaningful collaboration: agents can share findings, discuss technical decisions, request help, and contribute to a shared understanding of the project while remaining accountable for their assigned responsibilities.

## Proposed architecture

The following describes the intended architecture. It is a design direction and remains subject to validation during implementation.

### 1. Main Agent Manager

The permanent coordinator should:

- Receive and interpret development requests.
- Inspect relevant project context and identify constraints.
- Break requests into clear, verifiable tasks.
- Determine which specialist capabilities are needed and how many agents to create.
- Define each agent's role, instructions, deliverables, and file or directory permissions.
- Build a dependency-aware execution plan and identify work that can run in parallel.
- Monitor progress, handle blockers, coordinate integration, and report outcomes.

### 2. Dynamically created subagents

Subagents should be instantiated for the current task rather than selected only from a fixed roster. Each agent should receive a scoped assignment containing:

- A clear objective and expected deliverables.
- Relevant context and technical constraints.
- Required expertise and task-specific instructions.
- Allowed files or directories and boundaries on modifications.
- Dependencies, collaboration expectations, and completion criteria.

Agents should retain their own responsibilities while being able to ask other agents for information or assistance.

### 3. Collaboration and shared project knowledge

The system should provide a controlled way for agents to exchange findings, implementation plans, questions, decisions, and progress updates. Shared project knowledge should make important context available across agents and reduce duplicated investigation.

Communication should be traceable enough for the manager to understand decisions and resolve disagreements. The implementation details and communication mechanism have not yet been selected or verified.

### 4. Task orchestration

The manager should coordinate task dependencies and parallel work, track each assignment's state, detect blocked tasks, and resolve scheduling or ownership conflicts. Integration should happen only after the relevant work has been reviewed.

### 5. Workspace and file ownership

Agents should receive explicit file or directory scopes. The intended system should prevent incompatible concurrent edits through suitable isolation, ownership, or conflict-detection mechanisms. Changes should be integrated deliberately rather than allowing agents to overwrite one another's work.

### 6. Quality assurance and integration

Completed work should be checked before acceptance. The intended quality process includes relevant tests, code review, integration checks, and verification against the original request. The manager should distinguish implemented work from work that is merely proposed or awaiting verification.

## Intended development workflow

1. **Understand:** inspect the repository, request, constraints, and existing behavior.
2. **Plan:** decompose the request into tasks, dependencies, and acceptance criteria.
3. **Staff dynamically:** create only the specialist agents needed for this request.
4. **Assign:** provide each agent with context, scope, permissions, and deliverables.
5. **Collaborate:** exchange findings and coordinate decisions through shared project knowledge.
6. **Execute:** work independently where safe and in parallel where dependencies permit.
7. **Review and integrate:** inspect changes, resolve conflicts, and integrate verified work.
8. **Report:** summarize changes, test evidence, remaining risks, and unfinished tasks.

## Implementation status

At the time of this documentation update, the repository review found:

| Area | Status |
| --- | --- |
| Project README | Present; expanded by this documentation change |
| Main Agent Manager | Planned; no implementation found |
| Dynamic subagent creation | Planned; no implementation found |
| Agent-to-agent communication | Planned; no implementation found |
| Shared project knowledge | Planned; no implementation found |
| Task planning and orchestration | Planned; no implementation found |
| File-level permissions and workspace isolation | Planned; no implementation found |
| Testing, review, and verified integration | Planned; no implementation found |

These statuses describe the repository contents inspected for this update. They should be revised as implementation is added and verified.

## Development roadmap

The roadmap is an intended sequence, not a statement of current progress.

1. **Repository foundation:** establish the application structure, development conventions, configuration approach, and basic validation.
2. **Manager foundation:** implement request intake, repository/context analysis, task decomposition, and progress tracking.
3. **Dynamic agent lifecycle:** create task-specific agents with explicit roles, instructions, deliverables, and scopes.
4. **Collaboration:** implement agent messaging, assistance requests, decision sharing, and shared project knowledge.
5. **Orchestration:** add dependency management, parallel execution, blocker handling, and coordination.
6. **Workspace safety:** add file ownership or isolation, conflict detection, and controlled integration.
7. **Quality gates:** add testing, review, integration verification, and completion reporting.
8. **End-to-end validation:** exercise complete development workflows and document known limitations.

## Documentation

- [Project goals and roadmap](GOALS.md)

## Contributing direction

When contributing, keep implementation status evidence-based. A feature should be described as implemented only when the relevant code exists and its behavior has been verified. Document important design decisions and update this README and [GOALS.md](GOALS.md) when the project's architecture or roadmap changes.
