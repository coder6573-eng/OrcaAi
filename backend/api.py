from __future__ import annotations

import hmac
import ipaddress
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Iterator

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend import db
from backend.config import settings
from backend.orchestrator import Orchestrator, request_cancel, request_pause, request_resume
from backend.workspace import Workspace, WorkspaceError, migrate_legacy_workspaces

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="orca-runner")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.initialize()
    db.recover_interrupted_runs()
    settings.workspace_root.mkdir(parents=True, exist_ok=True)
    migrate_legacy_workspaces()
    yield


app = FastAPI(title="Orca AI Backend", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Last-Event-ID"],
)


@app.middleware("http")
async def local_or_token_auth(request: Request, call_next):
    if request.url.path == "/health" or request.method == "OPTIONS":
        return await call_next(request)
    if settings.api_token:
        supplied = request.headers.get("authorization", "")
        if not hmac.compare_digest(supplied, f"Bearer {settings.api_token}"):
            return JSONResponse({"detail": "Valid bearer token required."}, status_code=401)
    else:
        host = request.client.host if request.client else ""
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "testclient"
        if not local:
            return JSONResponse(
                {"detail": "Remote API access is disabled. Configure ORCA_API_TOKEN."},
                status_code=403)
    return await call_next(request)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProjectRequest(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    instructions: str = Field(default="", max_length=12000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if not value:
            raise ValueError("Project name cannot be blank.")
        return value


class ProjectUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    instructions: str | None = Field(default=None, max_length=12000)


class RunRequest(StrictModel):
    request: str = Field(min_length=8, max_length=12000)

    @field_validator("request")
    @classmethod
    def validate_request(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Request must contain at least 8 non-whitespace characters.")
        return value


class RunCreate( RunRequest ):
    project_id: str | None = None


class MessageRequest(StrictModel):
    sender_id: str = Field(min_length=1, max_length=80)
    recipient_id: str | None = Field(default=None, max_length=80)
    kind: str = Field(default="discussion", min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=12000)


class KnowledgeRequest(StrictModel):
    key: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=12000)
    author_id: str = Field(default="manager", min_length=1, max_length=80)


class OwnershipTransferRequest(StrictModel):
    path: str = Field(min_length=1, max_length=500)
    new_agent_id: str = Field(min_length=1, max_length=80)
    new_run_id: str = Field(min_length=1, max_length=80)


class RunUpdate(RunRequest):
    pass


def _run_or_404(run_id: str) -> dict:
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found.")
    return run


def _project_or_404(project_id: str) -> dict:
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found.")
    return project


def _prompt_for_run(request: str, project_id: str | None) -> str:
    if not project_id:
        return request
    project = _project_or_404(project_id)
    return (
        f"Project: {project['name']}\n"
        f"Project description: {project.get('description') or '(none)'}\n"
        f"Project instructions: {project.get('instructions') or '(none)'}\n\n"
        "User development request:\n" + request
    )


def _start_run(request: str, project_id: str | None = None) -> dict:
    if project_id:
        project = _project_or_404(project_id)
        if project["status"] != "active":
            raise HTTPException(409, "This project is archived.")
    try:
        run_id = db.create_run(request, project_id=project_id)
    except KeyError as exc:
        raise HTTPException(404, "Project not found.") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    prompt = _prompt_for_run(request, db.get_run_project_id(run_id))
    _executor.submit(Orchestrator().run, run_id, prompt, True, False)
    return {"run_id": run_id, "status": "planning", "project_id": db.get_run_project_id(run_id)}


@app.get("/health")
def health():
    return {"status": "ok", "service": "orca-ai-backend",
            "provider_configured": bool(settings.api_key),
            "api_auth": "bearer" if settings.api_token else "loopback-only"}


@app.get("/api/projects")
def list_projects(include_archived: bool = False):
    return db.list_projects(include_archived=include_archived)


@app.post("/api/projects", status_code=201)
def create_project(body: ProjectRequest):
    project_id = db.create_project(body.name, body.description, body.instructions)
    return db.get_project(project_id)


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    return _project_or_404(project_id)


@app.patch("/api/projects/{project_id}")
def update_project(project_id: str, body: ProjectUpdate):
    _project_or_404(project_id)
    updates = body.model_dump(exclude_unset=True)
    updates = {key: value for key, value in updates.items() if value is not None}
    if not updates:
        raise HTTPException(400, "Provide at least one project field to update.")
    try:
        db.update_project(project_id, **updates)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _project_or_404(project_id)


@app.delete("/api/projects/{project_id}")
def archive_project(project_id: str):
    try:
        db.archive_project(project_id)
    except KeyError as exc:
        raise HTTPException(404, "Project not found.") from exc
    return {"archived": True, "project_id": project_id}


@app.get("/api/projects/{project_id}/runs")
def list_project_runs(project_id: str):
    _project_or_404(project_id)
    return db.list_project_runs(project_id)


@app.get("/api/projects/{project_id}/files")
def list_project_files(project_id: str):
    project = _project_or_404(project_id)
    root = settings.workspace_root / "projects" / project["workspace_key"]
    files = Workspace(root).list_files()
    owners = {item["path"]: item["owner_run_id"] for item in db.list_file_ownership(project_id)}
    runs = db.list_project_runs(project_id)
    fallback_run = runs[0]["id"] if runs else ""
    return [{"run_id": owners.get(path, fallback_run), "path": path} for path in files]


@app.get("/api/projects/{project_id}/ownership")
def get_project_ownership(project_id: str):
    _project_or_404(project_id)
    return db.list_file_ownership(project_id)


@app.post("/api/projects/{project_id}/ownership/transfer")
def transfer_project_ownership(project_id: str, body: OwnershipTransferRequest):
    project = _project_or_404(project_id)
    run = _run_or_404(body.new_run_id)
    if run["project_id"] != project_id:
        raise HTTPException(400, "Target run does not belong to this project.")
    agent = db.get("agents", body.new_agent_id)
    if not agent or agent["run_id"] != body.new_run_id:
        raise HTTPException(400, "Target agent does not belong to the target run.")
    workspace = Workspace(settings.workspace_root / "projects" / project["workspace_key"])
    try:
        relative = workspace.resolve(body.path).relative_to(workspace.root).as_posix()
    except WorkspaceError as exc:
        raise HTTPException(400, str(exc)) from exc
    previous = db.transfer_file_ownership(project_id, relative, body.new_agent_id, body.new_run_id)
    db.append_event(body.new_run_id, "file_ownership_transferred",
                    {"path": relative, "previous_owner": previous, "new_owner": body.new_agent_id})
    return {"project_id": project_id, "path": relative, "previous_owner": previous,
            "owner_agent_id": body.new_agent_id}


@app.post("/api/projects/{project_id}/runs", status_code=202)
def create_project_run(project_id: str, body: RunRequest):
    return _start_run(body.request, project_id)


@app.get("/api/runs")
def list_runs(limit: int = Query(default=50, ge=1, le=100),
              offset: int = Query(default=0, ge=0), project_id: str | None = None):
    if project_id:
        _project_or_404(project_id)
    return db.list_runs(limit, offset, project_id)


@app.post("/api/runs", status_code=202)
def create_run(body: RunCreate):
    return _start_run(body.request, body.project_id)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = _run_or_404(run_id)
    run["plan"] = json.loads(run.pop("plan_json")) if run.get("plan_json") else None
    run["result"] = json.loads(run["result"]) if run.get("result") else None
    return run


@app.patch("/api/runs/{run_id}")
def edit_run(run_id: str, body: RunUpdate):
    run = _run_or_404(run_id)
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
    db.append_event(run_id, "request_edited", {"request_revision": revision})
    prompt = _prompt_for_run(body.request, run.get("project_id"))
    _executor.submit(Orchestrator().run, run_id, prompt, True, False)
    return {"run_id": run_id, "status": "planning", "request_revision": revision}


@app.post("/api/runs/{run_id}/approve", status_code=202)
def approve_plan(run_id: str):
    run = _run_or_404(run_id)
    if run["status"] != "awaiting_approval" or not run.get("plan_json"):
        raise HTTPException(409, "No plan is currently awaiting approval.")
    if not db.transition_run(run_id, ["awaiting_approval"], "running"):
        raise HTTPException(409, "The plan state changed; reload before approving.")
    db.append_event(run_id, "plan_approved", {"request_revision": run.get("request_revision", 1)})
    _executor.submit(Orchestrator().run, run_id, _prompt_for_run(run["request"], run.get("project_id")), False, True)
    return {"run_id": run_id, "status": "running"}


@app.post("/api/runs/{run_id}/reject")
def reject_plan(run_id: str, reason: str = "Plan rejected by user."):
    run = _run_or_404(run_id)
    if run["status"] != "awaiting_approval":
        raise HTTPException(409, "Only a plan awaiting approval can be rejected.")
    if not db.transition_run(run_id, ["awaiting_approval"], "rejected", error=reason[:1000]):
        raise HTTPException(409, "The plan state changed; reload before rejecting.")
    for task in db.list_for_run("tasks", run_id):
        if task["status"] == "pending":
            db.update("tasks", task["id"], status="rejected", error=reason[:1000])
    for agent in db.list_for_run("agents", run_id):
        if agent["status"] == "created":
            db.update("agents", agent["id"], status="rejected")
    db.append_event(run_id, "plan_rejected", {"reason": reason[:1000]})
    return {"run_id": run_id, "status": "rejected"}


@app.post("/api/runs/{run_id}/pause", status_code=202)
def pause_run(run_id: str):
    run = _run_or_404(run_id)
    if run["status"] != "running":
        raise HTTPException(409, "Only a running request can be paused.")
    request_pause(run_id)
    return {"run_id": run_id, "status": "paused"}


@app.post("/api/runs/{run_id}/resume", status_code=202)
def resume_paused_run(run_id: str):
    run = _run_or_404(run_id)
    if run["status"] != "paused" or not request_resume(run_id):
        raise HTTPException(409, "Only a paused request can be resumed.")
    return {"run_id": run_id, "status": "running"}


@app.post("/api/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: str):
    run = _run_or_404(run_id)
    if run["status"] == "awaiting_approval":
        if not db.transition_run(run_id, ["awaiting_approval"], "cancelled",
                                 error="Cancelled before plan approval."):
            raise HTTPException(409, "The run state changed; reload before cancelling.")
        for task in db.list_for_run("tasks", run_id):
            if task["status"] == "pending":
                db.update("tasks", task["id"], status="cancelled", error="Cancelled before plan approval.")
        for agent in db.list_for_run("agents", run_id):
            if agent["status"] == "created":
                db.update("agents", agent["id"], status="cancelled")
        db.append_event(run_id, "run_cancelled", {"reason": "Cancelled before plan approval."})
        return {"run_id": run_id, "status": "cancelled"}
    if run["status"] not in {"planning", "running", "paused", "cancellation_requested"}:
        raise HTTPException(409, "Run is not currently cancellable.")
    if run["status"] != "cancellation_requested":
        if not db.transition_run(run_id, ["planning", "running", "paused"], "cancellation_requested"):
            raise HTTPException(409, "The run state changed; reload before cancelling.")
    request_cancel(run_id)
    request_resume(run_id)
    return {"run_id": run_id, "status": "cancellation_requested"}


@app.get("/api/runs/{run_id}/events")
def get_run_events(run_id: str, after: int = Query(default=0, ge=0),
                   limit: int = Query(default=200, ge=1, le=500)):
    _run_or_404(run_id)
    return db.list_events(run_id, after=after, limit=limit)


@app.get("/api/runs/{run_id}/events/stream")
def stream_run_events(run_id: str, last_event_id: str | None = Header(default=None, alias="Last-Event-ID")):
    _run_or_404(run_id)
    try:
        cursor = max(0, int(last_event_id or "0"))
    except ValueError as exc:
        raise HTTPException(400, "Last-Event-ID must be an integer.") from exc

    def generate() -> Iterator[str]:
        nonlocal cursor
        while True:
            events = db.list_events(run_id, after=cursor, limit=200)
            for event in events:
                cursor = event["sequence"]
                yield f"id: {cursor}\nevent: {event['event_type']}\ndata: {json.dumps(event['payload'])}\n\n"
            run = db.get("runs", run_id)
            if run and run["status"] in {"completed", "failed", "cancelled", "rejected"} and not events:
                yield "event: stream_end\ndata: {}\n\n"
                break
            if not events:
                yield ": keep-alive\n\n"
            time.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/runs/{run_id}/files")
def list_run_files(run_id: str):
    run = _run_or_404(run_id)
    project = _project_or_404(run["project_id"])
    workspace = Workspace(settings.workspace_root / "projects" / project["workspace_key"])
    return [{"path": path} for path in workspace.list_files()]


@app.get("/api/runs/{run_id}/files/{file_path:path}")
def read_run_file(run_id: str, file_path: str):
    run = _run_or_404(run_id)
    project = _project_or_404(run["project_id"])
    workspace = Workspace(settings.workspace_root / "projects" / project["workspace_key"])
    try:
        return {"path": file_path, "content": workspace.read_file(file_path)}
    except WorkspaceError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/runs/{run_id}/agents")
def get_agents(run_id: str):
    _run_or_404(run_id)
    return db.list_for_run("agents", run_id)


@app.get("/api/runs/{run_id}/tasks")
def get_tasks(run_id: str):
    _run_or_404(run_id)
    return db.list_for_run("tasks", run_id)


@app.get("/api/runs/{run_id}/messages")
def get_messages(run_id: str):
    _run_or_404(run_id)
    return db.list_for_run("messages", run_id)


@app.post("/api/runs/{run_id}/messages", status_code=201)
def send_message(run_id: str, body: MessageRequest):
    _run_or_404(run_id)
    if body.sender_id != "manager":
        sender = db.get("agents", body.sender_id)
        if not sender or sender["run_id"] != run_id:
            raise HTTPException(400, "Sender must be the manager or an agent in this run.")
    if body.recipient_id:
        recipient = db.get("agents", body.recipient_id)
        if not recipient or recipient["run_id"] != run_id:
            raise HTTPException(400, "Recipient must be an agent in this run.")
    return {"message_id": db.add_message(run_id, body.sender_id, body.recipient_id, body.kind, body.content)}


@app.get("/api/runs/{run_id}/knowledge")
def get_knowledge(run_id: str):
    _run_or_404(run_id)
    return db.get_knowledge(run_id)


@app.put("/api/runs/{run_id}/knowledge")
def put_knowledge(run_id: str, body: KnowledgeRequest):
    _run_or_404(run_id)
    if body.author_id != "manager":
        author = db.get("agents", body.author_id)
        if not author or author["run_id"] != run_id:
            raise HTTPException(400, "Author must be the manager or an agent in this run.")
    db.put_knowledge(run_id, body.key, body.value, body.author_id)
    db.append_event(run_id, "knowledge_updated", {"key": body.key, "author_id": body.author_id})
    return {"saved": True, "key": body.key}
