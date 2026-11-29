from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from backend import db
from backend.config import settings
from backend.orchestrator import Orchestrator, request_cancel, request_pause, resume_run
from backend.workspace import Workspace, WorkspaceError, workspace_root_for_run

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="orca-runner")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.initialize()
    settings.workspace_root.mkdir(parents=True, exist_ok=True)
    yield
    _executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="Orca AI Backend", version="0.3.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


class RunRequest(BaseModel):
    request: str = Field(min_length=8, max_length=12000)


class RunUpdate(BaseModel):
    request: str = Field(min_length=8, max_length=12000)

    @field_validator("request")
    @classmethod
    def clean_request(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("Request must contain at least 8 non-whitespace characters.")
        return value


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    instructions: str = Field(default="", max_length=12000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Project name cannot be blank.")
        return value


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    instructions: str | None = Field(default=None, max_length=12000)


class MessageRequest(BaseModel):
    sender_id: str
    recipient_id: str | None = None
    kind: str = "discussion"
    content: str = Field(min_length=1, max_length=12000)


class KnowledgeRequest(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=12000)
    author_id: str = "manager"


def _prompt_for_run(request: str, project_id: str | None) -> str:
    if not project_id:
        return request
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    return (
        f"Project: {project['name']}\n"
        f"Project description: {project['description'] or '(none)'}\n"
        f"Project instructions: {project['instructions'] or '(none)'}\n\n"
        "User development request:\n" + request
    )


def _start_run(request: str, project_id: str | None = None) -> dict:
    if project_id:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(404, "Project not found.")
        if project["status"] != "active":
            raise HTTPException(409, "This project is archived.")
    try:
        run_id = db.create_run(request, project_id=project_id)
    except KeyError as exc:
        raise HTTPException(404, "Project not found.") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    _executor.submit(Orchestrator().run, run_id, _prompt_for_run(request, project_id), True, False)
    return {"run_id": run_id, "status": "planning", "project_id": project_id}


@app.get("/health")
def health():
    return {"status": "ok", "service": "orca-ai-backend", "provider_configured": bool(settings.api_key)}


@app.get("/api/projects")
def list_projects(include_archived: bool = False):
    return db.list_projects(include_archived=include_archived)


@app.post("/api/projects", status_code=201)
def create_project(body: ProjectCreate):
    return db.create_project(body.name, body.description, body.instructions)


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    return project


@app.patch("/api/projects/{project_id}")
def update_project(project_id: str, body: ProjectUpdate):
    if not db.get_project(project_id):
        raise HTTPException(404, "Project not found.")
    updates = body.model_dump(exclude_unset=True)
    updates = {key: value for key, value in updates.items() if value is not None}
    if not updates:
        raise HTTPException(400, "Provide at least one project field to update.")
    try:
        db.update_project(project_id, **updates)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return db.get_project(project_id)


@app.delete("/api/projects/{project_id}")
def archive_project(project_id: str):
    try:
        db.archive_project(project_id)
    except KeyError as exc:
        raise HTTPException(404, "Project not found.") from exc
    return {"archived": True, "project_id": project_id}


@app.get("/api/projects/{project_id}/runs")
def list_project_runs(project_id: str):
    if not db.get_project(project_id):
        raise HTTPException(404, "Project not found.")
    return db.list_project_runs(project_id)


@app.get("/api/projects/{project_id}/files")
def list_project_files(project_id: str):
    if not db.get_project(project_id):
        raise HTTPException(404, "Project not found.")
    files = []
    for run in db.list_project_runs(project_id):
        root = workspace_root_for_run(run["id"], project_id, settings.workspace_root)
        for path in Workspace(root).list_files():
            files.append({"run_id": run["id"], "path": path})
    return files


@app.post("/api/projects/{project_id}/runs", status_code=202)
def create_project_run(project_id: str, body: RunRequest):
    return _start_run(body.request, project_id)


@app.get("/api/runs")
def list_runs(limit: int = 50, offset: int = 0, project_id: str | None = None):
    return db.list_runs(limit, offset, project_id)


@app.post("/api/runs", status_code=202)
def create_run(body: RunRequest):
    return _start_run(body.request)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    run["plan"] = json.loads(run.pop("plan_json")) if run.get("plan_json") else None
    run["result"] = json.loads(run["result"]) if run.get("result") else None
    return run


@app.patch("/api/runs/{run_id}")
def edit_run(run_id: str, body: RunUpdate):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    if run["status"] != "awaiting_approval":
        raise HTTPException(409, "A request can only be edited while its plan awaits approval.")
    if body.request == run["request"]:
        raise HTTPException(400, "The edited request is unchanged.")
    revision = int(run.get("request_revision", 1)) + 1
    if not db.transition_run(run_id, ["awaiting_approval"], "planning",
                             request=body.request, request_revision=revision,
                             plan_json=None, result=None, error=None):
        raise HTTPException(409, "The request state changed; reload before editing.")
    db.supersede_plan_records(run_id)
    db.add_event(run_id, "request_edited", {"request_revision": revision, "previous_request": run["request"]})
    _executor.submit(Orchestrator().run, run_id, _prompt_for_run(body.request, run.get("project_id")), True, False)
    return {"run_id": run_id, "status": "planning", "request_revision": revision}


@app.post("/api/runs/{run_id}/approve", status_code=202)
def approve_plan(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    if run["status"] != "awaiting_approval" or not run.get("plan_json"):
        raise HTTPException(409, "No plan is currently awaiting approval.")
    if not db.transition_run(run_id, ["awaiting_approval"], "running"):
        raise HTTPException(409, "The plan state changed; reload before approving.")
    db.add_event(run_id, "plan_approval_queued", {"request_revision": run.get("request_revision", 1)})
    _executor.submit(Orchestrator().run, run_id, run["request"], False, True)
    return {"run_id": run_id, "status": "running", "request_revision": run.get("request_revision", 1)}


@app.post("/api/runs/{run_id}/reject")
def reject_plan(run_id: str, reason: str = "Plan rejected by user."):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    if run["status"] != "awaiting_approval":
        raise HTTPException(409, "Only a plan awaiting approval can be rejected.")
    if not db.transition_run(run_id, ["awaiting_approval"], "rejected", error=reason[:1000]):
        raise HTTPException(409, "The plan state changed; reload before rejecting.")
    db.add_event(run_id, "plan_rejected", {"reason": reason[:1000]})
    return {"run_id": run_id, "status": "rejected"}


@app.post("/api/runs/{run_id}/pause")
def pause_run(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    if run["status"] != "running":
        raise HTTPException(409, "Only a running request can be paused.")
    request_pause(run_id)
    if not db.transition_run(run_id, ["running"], "paused"):
        resume_run(run_id)
        raise HTTPException(409, "The run state changed; reload before pausing.")
    db.add_event(run_id, "run_paused", {})
    return {"run_id": run_id, "status": "paused"}


@app.post("/api/runs/{run_id}/resume")
def resume_paused_run(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    if run["status"] != "paused":
        raise HTTPException(409, "Only a paused request can be resumed.")
    if not db.transition_run(run_id, ["paused"], "running"):
        raise HTTPException(409, "The run state changed; reload before resuming.")
    resume_run(run_id)
    db.add_event(run_id, "run_resumed", {})
    return {"run_id": run_id, "status": "running"}


@app.post("/api/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    if run["status"] not in {"planning", "awaiting_approval", "running", "paused"}:
        raise HTTPException(409, "Run is not currently cancellable.")
    if run["status"] == "awaiting_approval":
        if not db.transition_run(run_id, ["awaiting_approval"], "cancelled",
                                 error="Cancelled before plan approval."):
            raise HTTPException(409, "The run state changed; reload before cancelling.")
        db.add_event(run_id, "run_cancelled", {"reason": "Cancelled before plan approval."})
        return {"run_id": run_id, "status": "cancelled"}
    if not db.transition_run(run_id, ["planning", "running", "paused"],
                             "cancellation_requested"):
        raise HTTPException(409, "The run state changed; reload before cancelling.")
    request_cancel(run_id)
    resume_run(run_id)
    db.add_event(run_id, "run_cancellation_requested", {})
    return {"run_id": run_id, "status": "cancellation_requested"}


@app.get("/api/runs/{run_id}/events")
def get_run_events(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found.")
    return db.list_events(run_id)


@app.get("/api/runs/{run_id}/files")
def list_run_files(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    root = workspace_root_for_run(run_id, run.get("project_id"), settings.workspace_root)
    return [{"path": path} for path in Workspace(root).list_files()]


@app.get("/api/runs/{run_id}/files/{file_path:path}")
def read_run_file(run_id: str, file_path: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    root = workspace_root_for_run(run_id, run.get("project_id"), settings.workspace_root)
    try:
        return {"path": file_path, "content": Workspace(root).read_file(file_path)}
    except WorkspaceError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/runs/{run_id}/agents")
def get_agents(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found.")
    return db.list_for_run("agents", run_id)


@app.get("/api/runs/{run_id}/tasks")
def get_tasks(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found.")
    return db.list_for_run("tasks", run_id)


@app.get("/api/runs/{run_id}/messages")
def get_messages(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found.")
    return db.list_for_run("messages", run_id)


@app.post("/api/runs/{run_id}/messages", status_code=201)
def send_message(run_id: str, body: MessageRequest):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found.")
    return {"message_id": db.add_message(run_id, body.sender_id, body.recipient_id, body.kind, body.content)}


@app.get("/api/runs/{run_id}/knowledge")
def get_knowledge(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found.")
    return db.get_knowledge(run_id)


@app.put("/api/runs/{run_id}/knowledge")
def put_knowledge(run_id: str, body: KnowledgeRequest):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found.")
    db.put_knowledge(run_id, body.key, body.value, body.author_id)
    return {"saved": True, "key": body.key}
