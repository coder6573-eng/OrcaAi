# Orca AI — Project Goals

## 1. Purpose

Orca AI aims to be a dynamic multi-agent AI software engineering system. A permanent Main Agent Manager should coordinate development work by understanding requests, planning tasks, creating task-specific specialist agents, enabling collaboration, and verifying results.

This document records the long-term objectives and intended development direction. It is not a specification of currently available functionality.

## 2. Guiding principles

- **Dynamic specialization:** create agents in response to the requirements of each task; do not depend on a permanently hardcoded roster of specialist roles.
- **Clear accountability:** every agent receives a defined objective, responsibilities, deliverables, and boundaries.
- **Collaboration:** agents can exchange relevant information and request assistance without abandoning their assigned scopes.
- **Controlled autonomy:** agents can make progress within their assigned permissions while the manager retains coordination responsibility.
- **Safe integration:** isolate or coordinate file changes to reduce accidental overwrites and merge conflicts.
- **Evidence-based completion:** work is complete only after suitable review and verification.
- **Transparent status:** report what is implemented, what is planned, and what remains uncertain.

## 3. Long-term objectives

### Goal A — Permanent Main Agent Manager

Build a persistent coordinating component that:

1. Accepts and interprets software development requests.
2. Inspects relevant repository context and constraints.
3. Produces a task plan with deliverables and acceptance criteria.
4. Determines the specialist capabilities and number of agents required.
5. Creates and configures agents dynamically.
6. Assigns work, monitors progress, and manages dependencies.
7. Coordinates review, integration, and final reporting.

**Desired outcome:** users interact with one manager that coordinates the full development workflow.

### Goal B — Dynamic subagent creation

The manager should create agents according to the current task rather than relying on a fixed set of predefined roles.

For each agent, the manager should define:

- Role and objective.
- Relevant expertise and context.
- Instructions and responsibilities.
- Expected outputs and completion criteria.
- File or directory permissions.
- Dependencies and collaboration expectations.

The number and specialization of agents should depend on the scope and complexity of the request.

**Desired outcome:** the team structure adapts to the work instead of forcing every request into the same team.

### Goal C — Agent collaboration and shared knowledge

Provide mechanisms for agents to:

- Send information and findings directly to other agents.
- Share technical analysis and implementation decisions.
- Ask other agents for help or review.
- Publish useful discoveries to shared project knowledge.
- Refer to relevant decisions and context from earlier work.

The manager should be able to observe important coordination events and help resolve conflicting recommendations.

**Desired outcome:** agents operate as a coordinated engineering team rather than isolated task executors.

### Goal D — Role boundaries and responsibility

Each agent should understand what it owns and what it may change. Collaboration should not create ambiguity about task ownership.

The system should communicate scope, permissions, dependencies, and handoff expectations explicitly. The manager should reassign or clarify work when responsibilities overlap.

**Desired outcome:** flexible collaboration with clear accountability.

### Goal E — Intelligent task orchestration

The manager should:

- Decompose large requests into manageable tasks.
- Match tasks to appropriate agent capabilities.
- Identify dependencies and safe parallel work.
- Track queued, active, blocked, completed, and rejected work.
- Handle failures, retries, and requests for assistance.
- Coordinate task handoffs and final integration.

**Desired outcome:** predictable progress across multi-step engineering requests.

### Goal F — File-level workspace management

The system should support explicit file and directory scopes for agents. It should explore appropriate mechanisms such as isolated workspaces, ownership rules, change staging, and conflict detection.

The chosen approach must prevent unsafe concurrent modifications and make integration deliberate. The exact mechanism should be selected and documented during implementation rather than assumed in advance.

**Desired outcome:** multiple agents can contribute without silently overwriting one another's work.

### Goal G — Quality assurance

Before work is accepted, the workflow should support:

- Running relevant automated tests and checks.
- Reviewing changes for correctness and maintainability.
- Detecting integration and compatibility problems.
- Checking deliverables against acceptance criteria.
- Recording verification evidence and unresolved risks.

The manager should not mark a task complete solely because an agent reports that it has finished.

**Desired outcome:** completion is supported by evidence, not just agent claims.

### Goal H — Clear reporting and project memory

Provide useful summaries of plans, agent assignments, progress, decisions, modified files, test results, and remaining work. Preserve relevant project knowledge so future tasks can use established context without treating old assumptions as current facts.

**Desired outcome:** users can understand what the system did and why.

## 4. Proposed high-level architecture

The following components describe responsibilities, not a finalized technology stack:

| Component | Intended responsibility |
| --- | --- |
| Main Agent Manager | Request intake, planning, dynamic team creation, coordination, and reporting |
| Agent lifecycle and configuration | Create agents and provide task-specific roles, instructions, and permissions |
| Subagents | Perform scoped engineering, analysis, testing, or review tasks |
| Collaboration layer | Support agent messaging, assistance requests, and decision exchange |
| Shared project knowledge | Store and retrieve relevant findings, decisions, and project context |
| Task orchestrator | Track dependencies, execution state, parallel work, and handoffs |
| Workspace manager | Enforce file scopes and coordinate isolated changes and integration |
| Quality and verification layer | Run checks, review work, and record evidence before acceptance |

The boundaries and implementation of these components may change as the repository evolves. No specific framework, language, database, agent protocol, or model provider is mandated by this goals document.

## 5. Intended end-to-end workflow

1. The user submits a development request.
2. The Main Agent Manager analyzes the request and repository context.
3. The manager defines tasks, dependencies, and acceptance criteria.
4. The manager dynamically creates the required specialist agents.
5. Each agent receives its scope, instructions, permissions, and deliverables.
6. Agents execute tasks and collaborate when information or assistance is needed.
7. The manager tracks progress and coordinates dependent work.
8. Changes are reviewed and integrated through controlled workspace management.
9. Relevant tests and quality checks are performed.
10. The manager reports verified outcomes, changed files, and unresolved issues.

## 6. Development roadmap

The phases below are a proposed order. They are not completed milestones.

| Phase | Focus | Exit condition |
| --- | --- | --- |
| 1 | Repository and development foundation | A runnable project structure and documented development workflow exist |
| 2 | Main Manager foundation | Requests can be analyzed, decomposed, and tracked |
| 3 | Dynamic agent lifecycle | The manager can create task-specific agents with explicit scopes |
| 4 | Collaboration and shared knowledge | Agents can exchange information and preserve useful shared context |
| 5 | Task orchestration | Dependencies, parallel execution, handoffs, and blockers are managed |
| 6 | Workspace safety | File scopes and controlled integration prevent unsafe concurrent edits |
| 7 | Quality assurance | Changes are tested and reviewed against acceptance criteria |
| 8 | End-to-end workflows | Complete development tasks can be coordinated and reported reliably |

## 7. Success criteria

Orca AI should ultimately demonstrate that it can:

- Adapt the number and specialization of agents to different development requests.
- Give each agent clear instructions, responsibilities, and workspace permissions.
- Enable useful agent-to-agent communication and assistance.
- Maintain shared project knowledge across a coordinated task.
- Execute independent tasks in parallel while respecting dependencies.
- Detect and manage conflicting file changes.
- Verify implementations through tests and review before acceptance.
- Produce transparent reports that distinguish verified work from incomplete work.

These are target capabilities. They should become measurable acceptance tests as implementation progresses.

## 8. Current status

At the time this document was written, the repository review found only the original minimal `README.md`. No application source, tests, or implemented agent components were present in the inspected repository.

Accordingly, all architecture and capabilities in this document are **planned**. Update this section as code is added and verified. Do not promote a roadmap item to implemented status based only on a design, prompt, or untested prototype.

## 9. Maintaining this document

Update this file when project goals, architecture, or roadmap priorities change. Record major design decisions in an appropriate architecture decision record or architecture document when such a documentation structure is introduced. Keep implementation claims aligned with the code and verification evidence in the repository.
