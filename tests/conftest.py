from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app
from orchestrator.events import InProcessEventBus
from orchestrator.planner import MockPlanner
from orchestrator.store import SqliteWorkflowStore
from orchestrator.supervisor import Supervisor

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def autonomous_goal() -> dict[str, Any]:
    return load_fixture("goal_autonomous.json")


@pytest.fixture
def review_goal() -> dict[str, Any]:
    return load_fixture("goal_review.json")


@pytest.fixture
def conflict_goal() -> dict[str, Any]:
    return load_fixture("goal_conflict.json")


@pytest.fixture
def unresolvable_goal() -> dict[str, Any]:
    return load_fixture("goal_unresolvable.json")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="test",
        event_bus="inprocess",
        state_store="sqlite",
        sqlite_path=str(tmp_path / "orchestrator.db"),
        gemini_mode="mock",
        use_secret_manager=False,
        max_context_chars=4000,
    )


@pytest.fixture
async def store(settings: Settings) -> SqliteWorkflowStore:
    workflow_store = SqliteWorkflowStore(settings.sqlite_path)
    await workflow_store.init()
    yield workflow_store
    await workflow_store.close()


@pytest.fixture
def event_bus() -> InProcessEventBus:
    return InProcessEventBus()


@pytest.fixture
def planner(settings: Settings) -> MockPlanner:
    return MockPlanner(max_context_chars=settings.max_context_chars)


@pytest.fixture
async def supervisor(
    store: SqliteWorkflowStore,
    event_bus: InProcessEventBus,
    planner: MockPlanner,
) -> Supervisor:
    return Supervisor(store=store, event_bus=event_bus, planner=planner)


@pytest.fixture
async def client(settings: Settings) -> AsyncClient:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as async_client:
            yield async_client
