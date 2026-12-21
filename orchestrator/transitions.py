from __future__ import annotations

from orchestrator.models import WorkflowStatus

ALLOWED_TRANSITIONS: dict[WorkflowStatus, frozenset[WorkflowStatus]] = {
    WorkflowStatus.PENDING: frozenset({WorkflowStatus.PLANNING, WorkflowStatus.FAILED}),
    WorkflowStatus.PLANNING: frozenset({WorkflowStatus.RUNNING, WorkflowStatus.FAILED}),
    WorkflowStatus.RUNNING: frozenset(
        {
            WorkflowStatus.AWAITING_REVIEW,
            WorkflowStatus.COMPLETED,
            WorkflowStatus.FAILED,
        }
    ),
    WorkflowStatus.AWAITING_REVIEW: frozenset(
        {WorkflowStatus.RUNNING, WorkflowStatus.REJECTED, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.COMPLETED: frozenset(),
    WorkflowStatus.FAILED: frozenset(),
    WorkflowStatus.REJECTED: frozenset(),
}


class InvalidTransition(ValueError):
    """Raised when a workflow status change is not allowed."""


def transition(current: WorkflowStatus, target: WorkflowStatus) -> WorkflowStatus:
    allowed = ALLOWED_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidTransition(f"cannot transition from {current} to {target}")
    return target
