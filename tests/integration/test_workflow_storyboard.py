from __future__ import annotations

from orchestrator.models import ApprovalRequest, WorkflowRequest, WorkflowStatus
from orchestrator.supervisor import Supervisor


async def test_autonomous_campaign_storyboard(
    supervisor: Supervisor,
    autonomous_goal: dict,
) -> None:
    created = await supervisor.start(WorkflowRequest.model_validate(autonomous_goal))
    finished = await supervisor.get(created.id)

    assert finished is not None
    assert finished.status == WorkflowStatus.COMPLETED
    assert [task.id for task in finished.tasks] == ["discover", "negotiate", "create", "decide"]
    assert all(task.status.value == "completed" for task in finished.tasks)
    assert finished.outputs["decision"]["allocation"]
    assert finished.outputs["negotiation"]["status"] == "agreed"

    handoffs = [event for event in finished.events if event["topic"] == "agent.handoff"]
    pairs = {(event["from_agent"], event["to_agent"], event["protocol"]) for event in handoffs}
    assert ("discovery", "negotiation", "a2a") in pairs
    assert ("negotiation", "creative", "mcp") in pairs
    assert ("creative", "decision", "a2a") in pairs
    assert any(event["topic"] == "workflow.completed" for event in finished.events)


async def test_review_checkpoint_pauses_before_decision(
    supervisor: Supervisor,
    review_goal: dict,
) -> None:
    created = await supervisor.start(WorkflowRequest.model_validate(review_goal))
    paused = await supervisor.get(created.id)

    assert paused is not None
    assert paused.status == WorkflowStatus.AWAITING_REVIEW
    statuses = {task.id: task.status.value for task in paused.tasks}
    assert statuses["create"] == "completed"
    assert statuses["decide"] == "pending"
    assert any(event["topic"] == "review.requested" for event in paused.events)

    resumed = await supervisor.approve(
        created.id,
        ApprovalRequest(approved=True, reviewer="campaign-lead", note="Looks good"),
    )
    assert resumed.status == WorkflowStatus.COMPLETED
    assert resumed.outputs["decision"]["allocation"]
    assert any(event["topic"] == "review.resolved" for event in resumed.events)


async def test_review_rejection_stops_allocation(
    supervisor: Supervisor,
    review_goal: dict,
) -> None:
    created = await supervisor.start(WorkflowRequest.model_validate(review_goal))
    rejected = await supervisor.approve(
        created.id,
        ApprovalRequest(approved=False, reviewer="campaign-lead", note="Hold spend"),
    )
    assert rejected.status == WorkflowStatus.REJECTED
    decide = next(task for task in rejected.tasks if task.id == "decide")
    assert decide.status.value == "pending"
    assert "decision" not in rejected.outputs


async def test_conflict_is_resolved_within_budget_headroom(
    supervisor: Supervisor,
    conflict_goal: dict,
) -> None:
    created = await supervisor.start(WorkflowRequest.model_validate(conflict_goal))
    finished = await supervisor.get(created.id)

    assert finished is not None
    assert finished.status == WorkflowStatus.COMPLETED
    assert finished.outputs["negotiation"]["status"] == "agreed"
    assert finished.resolution is not None
    assert finished.resolution["action"] == "accept_counter"
    assert any(event["topic"] == "conflict.resolved" for event in finished.events)


async def test_unresolvable_conflict_fails_workflow(
    supervisor: Supervisor,
    unresolvable_goal: dict,
) -> None:
    created = await supervisor.start(WorkflowRequest.model_validate(unresolvable_goal))
    finished = await supervisor.get(created.id)

    assert finished is not None
    assert finished.status == WorkflowStatus.FAILED
    assert finished.error is not None
    assert any(event["topic"] == "workflow.failed" for event in finished.events)


async def test_approve_before_checkpoint_is_rejected(
    supervisor: Supervisor,
    autonomous_goal: dict,
) -> None:
    created = await supervisor.start(WorkflowRequest.model_validate(autonomous_goal))
    try:
        await supervisor.approve(created.id, ApprovalRequest(approved=True))
        raised = False
    except Exception as exc:  # noqa: BLE001 - assert the domain error type below
        raised = True
        assert exc.__class__.__name__ == "InvalidTransition"
    assert raised
