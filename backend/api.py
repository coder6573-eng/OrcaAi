from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from backend import db
from backend.config import settings
from backend.orchestrator import Orchestrator, request_cancel

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="orca-runner")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.initialize()
    settings.workspace_root.mkdir(parents=True, exist_ok=True)
    yield
    _executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="Orca AI Backend", version="0.1.0", lifespan=lifespan)


class RunRequest(BaseModel):
    request: str = Field(min_length=8, max_length=12000)


class MessageRequest(BaseModel):
    sender_id: str
    recipient_id: str | None = None
    kind: str = "discussion"
    content: str = Field(min_length=1, max_length=12000)


class KnowledgeRequest(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=12000)
    author_id: str = "manager"


@app.get("/health")
def health():
    return {"status": "ok", "service": "orca-ai-backend", "provider_configured": bool(settings.api_key)}


@app.post("/api/runs", status_code=202)
def create_run(body: RunRequest):
    run_id = db.create_run(body.request)
    _executor.submit(Orchestrator().run, run_id, body.request)
    return {"run_id": run_id, "status": "planning"}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    run["plan"] = json.loads(run.pop("plan_json")) if run.get("plan_json") else None
    run["result"] = json.loads(run["result"]) if run.get("result") else None
    return run


@app.post("/api/runs/{run_id}/cancel", status_code=202)
def cancel_run(run_id: str):
    run = db.get("runs", run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    if run["status"] not in {"planning", "running"} or not request_cancel(run_id):
        raise HTTPException(409, "Run is not currently cancellable")
    return {"run_id": run_id, "status": "cancellation_requested"}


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
