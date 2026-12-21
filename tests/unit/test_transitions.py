from __future__ import annotations

import pytest

from orchestrator.models import WorkflowStatus
from orchestrator.transitions import InvalidTransition, transition


def test_pending_can_enter_planning() -> None:
    assert transition(WorkflowStatus.PENDING, WorkflowStatus.PLANNING) == WorkflowStatus.PLANNING


def test_planning_can_enter_running() -> None:
    assert transition(WorkflowStatus.PLANNING, WorkflowStatus.RUNNING) == WorkflowStatus.RUNNING


def test_running_can_pause_for_review() -> None:
    assert (
        transition(WorkflowStatus.RUNNING, WorkflowStatus.AWAITING_REVIEW)
        == WorkflowStatus.AWAITING_REVIEW
    )


def test_review_can_resume_or_reject() -> None:
    assert transition(WorkflowStatus.AWAITING_REVIEW, WorkflowStatus.RUNNING) == WorkflowStatus.RUNNING
    assert (
        transition(WorkflowStatus.AWAITING_REVIEW, WorkflowStatus.REJECTED) == WorkflowStatus.REJECTED
    )


def test_completed_is_terminal() -> None:
    with pytest.raises(InvalidTransition):
        transition(WorkflowStatus.COMPLETED, WorkflowStatus.RUNNING)


def test_cannot_approve_from_pending() -> None:
    with pytest.raises(InvalidTransition):
        transition(WorkflowStatus.PENDING, WorkflowStatus.AWAITING_REVIEW)
