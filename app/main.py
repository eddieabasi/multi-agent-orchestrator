from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app.config import Settings
from orchestrator.events import InProcessEventBus, PubSubEventBus
from orchestrator.models import ApprovalRequest, HealthResponse, WorkflowRequest, WorkflowView
from orchestrator.planner import build_planner
from orchestrator.store import PostgresWorkflowStore, SqliteWorkflowStore, WorkflowStore
from orchestrator.supervisor import Supervisor, WorkflowNotFound
from orchestrator.transitions import InvalidTransition

logger = logging.getLogger(__name__)


def build_store(settings: Settings) -> WorkflowStore:
    if settings.state_store == "cloudsql":
        return PostgresWorkflowStore(settings.database_url)
    return SqliteWorkflowStore(settings.sqlite_path)


def build_event_bus(settings: Settings) -> InProcessEventBus | PubSubEventBus:
    if settings.event_bus == "pubsub":
        return PubSubEventBus(settings.google_cloud_project, settings.pubsub_topic_prefix)
    return InProcessEventBus()


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    logging.basicConfig(level=resolved.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store = build_store(resolved)
        await store.init()
        event_bus = build_event_bus(resolved)
        planner = build_planner(resolved)
        app.state.settings = resolved
        app.state.store = store
        app.state.supervisor = Supervisor(store=store, event_bus=event_bus, planner=planner)
        logger.info(
            "orchestrator ready event_bus=%s state_store=%s gemini=%s",
            resolved.event_bus,
            resolved.state_store,
            resolved.gemini_mode,
        )
        try:
            yield
        finally:
            await store.close()

    app = FastAPI(title="Multi-Agent Orchestrator", lifespan=lifespan)

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            event_bus=resolved.event_bus,
            state_store=resolved.state_store,
            gemini=resolved.gemini_mode,
            gcp_credentials_required=resolved.gcp_credentials_required,
        )

    @app.post("/workflows", response_model=WorkflowView, status_code=201)
    async def start_workflow(request: WorkflowRequest) -> WorkflowView:
        record = await app.state.supervisor.start(request)
        return WorkflowView.from_record(record)

    @app.get("/workflows/{workflow_id}", response_model=WorkflowView)
    async def get_workflow(workflow_id: str) -> WorkflowView:
        record = await app.state.supervisor.get(workflow_id)
        if record is None:
            raise HTTPException(status_code=404, detail="workflow not found")
        return WorkflowView.from_record(record)

    @app.post("/workflows/{workflow_id}/approve", response_model=WorkflowView)
    async def approve_workflow(workflow_id: str, request: ApprovalRequest) -> WorkflowView:
        try:
            record = await app.state.supervisor.approve(workflow_id, request)
        except WorkflowNotFound as exc:
            raise HTTPException(status_code=404, detail="workflow not found") from exc
        except InvalidTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return WorkflowView.from_record(record)

    return app


app = create_app()
