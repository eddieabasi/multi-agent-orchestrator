from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class WorkflowStatus(StrEnum):
    PENDING = "pending"
    PLANNING = "planning"
    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class TaskStatus(StrEnum):
    PENDING = "pending"
    ROUTED = "routed"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"


class ProtocolName(StrEnum):
    MCP = "mcp"
    A2A = "a2a"


class TaskSpec(BaseModel):
    id: str
    agent: str
    protocol: ProtocolName
    skill: str
    depends_on: list[str] = Field(default_factory=list)


class TaskRecord(TaskSpec):
    status: TaskStatus = TaskStatus.PENDING
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] | None = None
    error: str | None = None


class Plan(BaseModel):
    tasks: list[TaskSpec]
    rationale: str = ""


class AgentCard(BaseModel):
    name: str
    protocol: ProtocolName
    skills: list[str]
    description: str


class RoutedTask(BaseModel):
    task_id: str
    agent_name: str
    protocol: ProtocolName
    skill: str


class WorkflowRequest(BaseModel):
    goal: str = Field(min_length=8, max_length=2000)
    require_review: bool = False
    budget_cpm: float = Field(default=12.0, gt=0)
    context: dict[str, Any] = Field(default_factory=dict)


class ApprovalRequest(BaseModel):
    approved: bool
    reviewer: str = "human"
    note: str = ""


class WorkflowRecord(BaseModel):
    id: str
    goal: str
    require_review: bool = False
    budget_cpm: float = 12.0
    status: WorkflowStatus = WorkflowStatus.PENDING
    context: dict[str, Any] = Field(default_factory=dict)
    tasks: list[TaskRecord] = Field(default_factory=list)
    outputs: dict[str, Any] = Field(default_factory=dict)
    events: list[dict[str, Any]] = Field(default_factory=list)
    handoffs: list[dict[str, Any]] = Field(default_factory=list)
    resolution: dict[str, Any] | None = None
    review: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class WorkflowView(BaseModel):
    id: str
    goal: str
    require_review: bool
    budget_cpm: float
    status: WorkflowStatus
    context: dict[str, Any]
    tasks: list[TaskRecord]
    outputs: dict[str, Any]
    events: list[dict[str, Any]]
    handoffs: list[dict[str, Any]]
    resolution: dict[str, Any] | None = None
    review: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: WorkflowRecord) -> WorkflowView:
        return cls.model_validate(record.model_dump())


class HealthResponse(BaseModel):
    status: str
    event_bus: str
    state_store: str
    gemini: str
    gcp_credentials_required: bool
