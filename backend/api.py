from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from backend import db
from backend.config import settings
from backend.orchestrator import Orchestrator

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="orca-runner")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.initialize()
    settings.workspace_root.mkdir(parents=True, exist_ok=True)
    yield
    _executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="Orca AI Backend", version="0.2.0", lifespan=lifespan)


class RunRequest(BaseModel):
    request: str = Field(min_length=8, max_length=12000)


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

    @field_validator("name")
    @classmethod
    def validate_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Project name cannot be blank.")
        return value


class MessageRequest(BaseModel):
    sender_id: str
    recipient_id: str | None = None
    kind: str = "discussion"
    content: str = Field(min_length=1, max_length=12000)


class KnowledgeRequest(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=12000)
    author_id: str = "manager"


def _start_run(request: str, project_id: str | None = None) -> dict:
    project_context = ""
    if project_id:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(404, "Project not found.")
        if project["status"] != "active":
            raise HTTPException(409, "This project is archived.")
        project_context = (
            f"Project: {project['name']}\n"
            f"Project description: {project['description'] or '(none)'}\n"
            f"Project instructions: {project['instructions'] or '(none)'}\n\n"
            "User development request:\n"
        )
    try:
        run_id = db.create_run(request, project_id=project_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    _executor.submit(Orchestrator().run, run_id, project_context + request)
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
    db.update_project(project_id, **updates)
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


@app.post("/api/projects/{project_id}/runs", status_code=202)
def create_project_run(project_id: str, body: RunRequest):
    return _start_run(body.request, project_id)


@app.post("/api/runs", status_code=202)
def create_run(body: RunRequest):
    return _start_run(body.request)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    run["plan"] = json.loads(run.pop("plan_json")) if run.get("plan_json") else None
    run["result"] = json.loads(run["result"]) if run.get("result") else None
    return run


@app.get("/api/runs/{run_id}/agents")
def get_agents(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found")
    return db.list_for_run("agents", run_id)


@app.get("/api/runs/{run_id}/tasks")
def get_tasks(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found")
    return db.list_for_run("tasks", run_id)


@app.get("/api/runs/{run_id}/messages")
def get_messages(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found")
    return db.list_for_run("messages", run_id)


@app.post("/api/runs/{run_id}/messages", status_code=201)
def send_message(run_id: str, body: MessageRequest):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found")
    return {"message_id": db.add_message(run_id, body.sender_id, body.recipient_id, body.kind, body.content)}


@app.get("/api/runs/{run_id}/knowledge")
def get_knowledge(run_id: str):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found")
    return db.get_knowledge(run_id)


@app.put("/api/runs/{run_id}/knowledge")
def put_knowledge(run_id: str, body: KnowledgeRequest):
    if not db.get("runs", run_id):
        raise HTTPException(404, "Run not found")
    db.put_knowledge(run_id, body.key, body.value, body.author_id)
    return {"saved": True, "key": body.key}
