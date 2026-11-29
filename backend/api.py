from __future__ import annotations

import hmac
import ipaddress
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Iterator

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from backend import db
from backend.config import settings
from backend.orchestrator import Orchestrator, request_cancel, request_pause, request_resume
from backend.workspace import Workspace, migrate_legacy_workspaces

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="orca-runner")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.initialize()
    db.recover_interrupted_runs()
    settings.workspace_root.mkdir(parents=True, exist_ok=True)
    migrate_legacy_workspaces()
    yield
    _executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="Orca AI Backend", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def local_or_token_auth(request: Request, call_next):
    if request.url.path == "/health":
        return await call_next(request)
    if settings.api_token:
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {settings.api_token}"
        if not hmac.compare_digest(supplied, expected):
            return __import__("fastapi").responses.JSONResponse(
                {"detail": "Valid bearer token required."}, status_code=401)
    else:
        host = request.client.host if request.client else ""
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "testclient"
        if not local:
            return __import__("fastapi").responses.JSONResponse(
                {"detail": "Remote API access is disabled. Configure ORCA_API_TOKEN."}, status_code=403)
    return await call_next(request)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProjectRequest(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class RunRequest(StrictModel):
    request: str = Field(min_length=8, max_length=12000)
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


def _run_or_404(run_id: str) -> dict:
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    return run


def _project_or_404(project_id: str) -> dict:
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@app.get("/health")
def health():
    return {"status": "ok", "service": "orca-ai-backend",
            "provider_configured": bool(settings.api_key),
            "api_auth": "bearer" if settings.api_token else "loopback-only"}


@app.post("/api/projects", status_code=201)
def create_project(body: ProjectRequest):
    project_id = db.create_project(body.name, body.description)
    return db.get_project(project_id)


@app.get("/api/projects")
def get_projects():
    return db.list_projects()


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    return _project_or_404(project_id)


@app.get("/api/projects/{project_id}/runs")
def get_project_runs(project_id: str):
    _project_or_404(project_id)
    return db.list_project_runs(project_id)


@app.get("/api/projects/{project_id}/files")
def get_project_files(project_id: str):
    project = _project_or_404(project_id)
    workspace = Workspace(settings.workspace_root / "projects" / project["workspace_key"], project_id)
    return {"project_id": project_id, "files": workspace.list_files()}


@app.get("/api/projects/{project_id}/ownership")
def get_project_ownership(project_id: str):
    _project_or_404(project_id)
    return db.list_file_ownership(project_id)


@app.post("/api/projects/{project_id}/ownership/transfer")
def transfer_project_ownership(project_id: str, body: OwnershipTransferRequest):
    _project_or_404(project_id)
    run = _run_or_404(body.new_run_id)
    if run["project_id"] != project_id:
        raise HTTPException(400, "Target run does not belong to this project.")
    agent = db.get("agents", body.new_agent_id)
    if not agent or agent["run_id"] != body.new_run_id:
        raise HTTPException(400, "Target agent does not belong to the target run.")
    project = db.get_project(project_id)
    workspace = Workspace(settings.workspace_root / "projects" / project["workspace_key"])
    relative = workspace.resolve(body.path).relative_to(workspace.root).as_posix()
    previous = db.transfer_file_ownership(project_id, relative, body.new_agent_id, body.new_run_id)
    db.append_event(body.new_run_id, "file_ownership_transferred",
                    {"path": relative, "previous_owner": previous, "new_owner": body.new_agent_id})
    return {"project_id": project_id, "path": relative, "previous_owner": previous,
            "owner_agent_id": body.new_agent_id}


@app.post("/api/runs", status_code=202)
def create_run(body: RunRequest):
    if body.project_id:
        _project_or_404(body.project_id)
    try:
        run_id = db.create_run(body.request, body.project_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.append_event(run_id, "run_queued", {"project_id": db.get_run_project_id(run_id)})
    _executor.submit(Orchestrator().run, run_id, body.request)
    return {"run_id": run_id, "project_id": db.get_run_project_id(run_id), "status": "planning"}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = _run_or_404(run_id)
    run["plan"] = json.loads(run.pop("plan_json")) if run.get("plan_json") else None
    run["result"] = json.loads(run["result"]) if run.get("result") else None
    return run


@app.post("/api/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: str):
    run = _run_or_404(run_id)
    if run["status"] not in {"planning", "running", "paused"}:
        raise HTTPException(409, "Run is not currently cancellable")
    request_cancel(run_id)
    return {"run_id": run_id, "status": "cancellation_requested"}


@app.post("/api/runs/{run_id}/pause", status_code=202)
def pause_run(run_id: str):
    run = _run_or_404(run_id)
    if run["status"] not in {"planning", "running", "paused"}:
        raise HTTPException(409, "Run cannot be paused in its current state")
    request_pause(run_id)
    return {"run_id": run_id, "status": "pause_requested"}


@app.post("/api/runs/{run_id}/resume", status_code=202)
def resume_run(run_id: str):
    run = _run_or_404(run_id)
    if run["status"] != "paused" or not request_resume(run_id):
        raise HTTPException(409, "Run is not currently resumable")
    return {"run_id": run_id, "status": "resumed"}


@app.get("/api/runs/{run_id}/events")
def poll_events(run_id: str, after: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=500)):
    _run_or_404(run_id)
    events = db.list_events(run_id, after=after, limit=limit)
    return {"events": events, "next": events[-1]["sequence"] if events else after}


@app.get("/api/runs/{run_id}/events/stream")
def stream_events(run_id: str, last_event_id: str | None = Header(default=None, alias="Last-Event-ID")):
    _run_or_404(run_id)
    try:
        cursor = max(0, int(last_event_id or "0"))
    except ValueError:
        raise HTTPException(400, "Last-Event-ID must be an integer.")

    def generate() -> Iterator[str]:
        nonlocal cursor
        while True:
            events = db.list_events(run_id, after=cursor, limit=200)
            for event in events:
                cursor = event["sequence"]
                payload = json.dumps(event["payload"], separators=(",", ":"))
                yield f"id: {cursor}\nevent: {event['event_type']}\ndata: {payload}\n\n"
            run = db.get("runs", run_id)
            if run and run["status"] in {"completed", "failed", "cancelled"} and not events:
                yield "event: stream_end\ndata: {}\n\n"
                break
            if not events:
                yield ": keep-alive\n\n"
            time.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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
    message_id = db.add_message(run_id, body.sender_id, body.recipient_id, body.kind, body.content)
    db.append_event(run_id, "message_created", {"message_id": message_id, "sender_id": body.sender_id})
    return {"message_id": message_id}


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
