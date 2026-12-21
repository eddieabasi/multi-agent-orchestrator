from __future__ import annotations

from httpx import AsyncClient


async def test_health_reports_local_backends(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["event_bus"] == "inprocess"
    assert body["state_store"] == "sqlite"
    assert body["gemini"] == "mock"
    assert body["gcp_credentials_required"] is False


async def test_start_and_fetch_autonomous_workflow(
    client: AsyncClient,
    autonomous_goal: dict,
) -> None:
    created = await client.post("/workflows", json=autonomous_goal)
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "completed"
    workflow_id = body["id"]

    fetched = await client.get(f"/workflows/{workflow_id}")
    assert fetched.status_code == 200
    detail = fetched.json()
    assert detail["id"] == workflow_id
    assert detail["outputs"]["decision"]["allocation"]
    assert len(detail["handoffs"]) >= 3


async def test_review_workflow_approve_endpoint(
    client: AsyncClient,
    review_goal: dict,
) -> None:
    created = await client.post("/workflows", json=review_goal)
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "awaiting_review"

    approved = await client.post(
        f"/workflows/{body['id']}/approve",
        json={"approved": True, "reviewer": "campaign-lead", "note": "Ship it"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "completed"


async def test_approve_completed_workflow_returns_conflict(
    client: AsyncClient,
    autonomous_goal: dict,
) -> None:
    created = await client.post("/workflows", json=autonomous_goal)
    workflow_id = created.json()["id"]
    response = await client.post(
        f"/workflows/{workflow_id}/approve",
        json={"approved": True},
    )
    assert response.status_code == 409


async def test_missing_workflow_returns_404(client: AsyncClient) -> None:
    response = await client.get("/workflows/does-not-exist")
    assert response.status_code == 404


async def test_short_goal_is_rejected(client: AsyncClient) -> None:
    response = await client.post("/workflows", json={"goal": "short"})
    assert response.status_code == 422
