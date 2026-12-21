from __future__ import annotations

from orchestrator.models import WorkflowRecord, WorkflowStatus
from orchestrator.store import SqliteWorkflowStore


async def test_store_round_trips_workflow(store: SqliteWorkflowStore) -> None:
    record = WorkflowRecord(
        id="wf-1",
        goal="Launch a trail campaign",
        require_review=False,
        budget_cpm=12.0,
        status=WorkflowStatus.PENDING,
        context={"market": "US"},
    )
    await store.save(record)
    loaded = await store.get("wf-1")

    assert loaded is not None
    assert loaded.goal == record.goal
    assert loaded.status == WorkflowStatus.PENDING
    assert loaded.context["market"] == "US"


async def test_store_returns_none_for_missing_workflow(store: SqliteWorkflowStore) -> None:
    assert await store.get("missing") is None


async def test_store_appends_events(store: SqliteWorkflowStore) -> None:
    record = WorkflowRecord(
        id="wf-2",
        goal="Launch a trail campaign",
        require_review=True,
        budget_cpm=12.0,
        status=WorkflowStatus.PENDING,
    )
    await store.save(record)
    await store.append_event("wf-2", {"topic": "workflow.created", "workflow_id": "wf-2"})
    await store.append_event("wf-2", {"topic": "workflow.planned", "workflow_id": "wf-2"})

    events = await store.list_events("wf-2")
    assert [event["topic"] for event in events] == ["workflow.created", "workflow.planned"]
