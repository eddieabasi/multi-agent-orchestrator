from __future__ import annotations

import asyncio
import json
import os

from app.config import Settings
from app.main import build_event_bus, build_store
from orchestrator.models import WorkflowRequest
from orchestrator.planner import build_planner
from orchestrator.supervisor import Supervisor


async def run_job() -> dict:
    settings = Settings()
    store = build_store(settings)
    await store.init()
    try:
        supervisor = Supervisor(
            store=store,
            event_bus=build_event_bus(settings),
            planner=build_planner(settings),
        )
        request = WorkflowRequest(
            goal=os.environ["WORKFLOW_GOAL"],
            require_review=os.getenv("WORKFLOW_REQUIRE_REVIEW", "false").lower() == "true",
            budget_cpm=float(os.getenv("WORKFLOW_BUDGET_CPM", "12")),
        )
        record = await supervisor.start(request)
        return record.model_dump(mode="json")
    finally:
        await store.close()


def main() -> None:
    result = asyncio.run(run_job())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
