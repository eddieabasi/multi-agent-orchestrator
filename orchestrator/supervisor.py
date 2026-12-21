from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from agents.protocol import build_a2a_message, build_mcp_call, parse_agent_result
from agents.registry import AgentRegistry
from orchestrator.events import EventBus
from orchestrator.models import (
    ApprovalRequest,
    ProtocolName,
    TaskRecord,
    TaskStatus,
    WorkflowRecord,
    WorkflowRequest,
    WorkflowStatus,
    utc_now,
)
from orchestrator.planner import Planner
from orchestrator.routing import RoutingError, decompose_goal, route_task
from orchestrator.store import WorkflowStore
from orchestrator.transitions import InvalidTransition, transition

logger = logging.getLogger(__name__)

REVIEW_GATE_TASK = "decide"


class WorkflowNotFound(KeyError):
    """Raised when a workflow id is unknown."""


class Supervisor:
    """Decomposes a goal, routes tasks, and records handoffs."""

    def __init__(
        self,
        store: WorkflowStore,
        event_bus: EventBus,
        planner: Planner,
        registry: AgentRegistry | None = None,
    ) -> None:
        self.store = store
        self.event_bus = event_bus
        self.planner = planner
        self.registry = registry or AgentRegistry.with_defaults()

    async def start(self, request: WorkflowRequest) -> WorkflowRecord:
        record = WorkflowRecord(
            id=uuid4().hex,
            goal=request.goal,
            require_review=request.require_review,
            budget_cpm=request.budget_cpm,
            status=WorkflowStatus.PENDING,
            context=request.context,
        )
        await self.store.save(record)
        await self._emit(record, "workflow.created", {"goal": record.goal})
        await self._plan(record.id)
        await self._continue(record.id)
        loaded = await self.get(record.id)
        assert loaded is not None
        return loaded

    async def get(self, workflow_id: str) -> WorkflowRecord | None:
        return await self.store.get(workflow_id)

    async def approve(self, workflow_id: str, approval: ApprovalRequest) -> WorkflowRecord:
        record = await self._require(workflow_id)
        if record.status != WorkflowStatus.AWAITING_REVIEW:
            raise InvalidTransition(
                f"cannot transition from {record.status} to review resolution"
            )
        record.review = approval.model_dump()
        if not approval.approved:
            record.status = transition(record.status, WorkflowStatus.REJECTED)
            await self.store.save(record)
            await self._emit(
                record,
                "review.resolved",
                {"approved": False, "reviewer": approval.reviewer, "note": approval.note},
            )
            await self._emit(record, "workflow.rejected", {"reason": approval.note})
            loaded = await self.get(workflow_id)
            assert loaded is not None
            return loaded

        record.status = transition(record.status, WorkflowStatus.RUNNING)
        await self.store.save(record)
        await self._emit(
            record,
            "review.resolved",
            {"approved": True, "reviewer": approval.reviewer, "note": approval.note},
        )
        await self._continue(workflow_id)
        loaded = await self.get(workflow_id)
        assert loaded is not None
        return loaded

    async def _plan(self, workflow_id: str) -> None:
        record = await self._require(workflow_id)
        record.status = transition(record.status, WorkflowStatus.PLANNING)
        await self.store.save(record)
        plan = await decompose_goal(self.planner, record.goal, record.context)
        for task in plan.tasks:
            route_task(task, self.registry)
        record.tasks = [TaskRecord.model_validate(task.model_dump()) for task in plan.tasks]
        record.status = transition(record.status, WorkflowStatus.RUNNING)
        await self.store.save(record)
        await self._emit(
            record,
            "workflow.planned",
            {"task_ids": [task.id for task in record.tasks], "rationale": plan.rationale},
        )

    async def _continue(self, workflow_id: str) -> None:
        while True:
            record = await self._require(workflow_id)
            if record.status != WorkflowStatus.RUNNING:
                return
            next_task = self._next_task(record)
            if next_task is None:
                if all(task.status == TaskStatus.COMPLETED for task in record.tasks):
                    record.status = transition(record.status, WorkflowStatus.COMPLETED)
                    await self.store.save(record)
                    await self._emit(record, "workflow.completed", {"outputs": list(record.outputs)})
                return
            if (
                record.require_review
                and next_task.id == REVIEW_GATE_TASK
                and record.review is None
            ):
                record.status = transition(record.status, WorkflowStatus.AWAITING_REVIEW)
                await self.store.save(record)
                await self._emit(
                    record,
                    "review.requested",
                    {"checkpoint": REVIEW_GATE_TASK, "reason": "human review before allocation"},
                )
                return
            try:
                await self._execute(record, next_task)
            except (RoutingError, InvalidTransition) as exc:
                await self._fail(workflow_id, str(exc))
                return
            except Exception as exc:  # noqa: BLE001 - workflow failures are persisted
                logger.exception("task failed workflow_id=%s task_id=%s", workflow_id, next_task.id)
                await self._fail(workflow_id, str(exc))
                return

    def _next_task(self, record: WorkflowRecord) -> TaskRecord | None:
        completed = {task.id for task in record.tasks if task.status == TaskStatus.COMPLETED}
        for task in record.tasks:
            if task.status == TaskStatus.PENDING and set(task.depends_on) <= completed:
                return task
        return None

    async def _execute(self, record: WorkflowRecord, task: TaskRecord) -> None:
        routed = route_task(task, self.registry)
        task.status = TaskStatus.ROUTED
        await self.store.save(record)
        await self._emit(
            record,
            "task.routed",
            {"task_id": task.id, "agent": routed.agent_name, "protocol": routed.protocol},
        )

        task.input = self._task_input(record, task)
        envelope = self._envelope(record, task)
        task.status = TaskStatus.RUNNING
        await self.store.save(record)

        agent = self.registry.get(routed.agent_name)
        response = await agent.handle(envelope)
        result = parse_agent_result(task.protocol, response)

        if task.agent == "negotiation" and result.get("status") == "conflict":
            resolved = await self._resolve_conflict(record, task, result)
            if resolved is None:
                return
            result = resolved

        task.output = result
        task.status = TaskStatus.COMPLETED
        record.outputs[task.agent] = result
        await self._handoff(record, task)
        await self.store.save(record)
        await self._emit(
            record,
            "task.completed",
            {"task_id": task.id, "agent": task.agent},
        )

    async def _resolve_conflict(
        self,
        record: WorkflowRecord,
        task: TaskRecord,
        conflict: dict[str, Any],
    ) -> dict[str, Any] | None:
        await self._emit(
            record,
            "conflict.detected",
            {
                "task_id": task.id,
                "counter_cpm": conflict.get("counter_cpm"),
                "budget_cpm": record.budget_cpm,
            },
        )
        resolution = await self.planner.resolve_conflict(
            "negotiation conflict",
            {
                "budget_cpm": record.budget_cpm,
                "counter_cpm": conflict.get("counter_cpm"),
                "goal": record.goal,
            },
        )
        record.resolution = resolution
        if resolution.get("action") != "accept_counter":
            task.status = TaskStatus.FAILED
            task.output = conflict
            task.error = str(resolution.get("reason", "conflict rejected"))
            await self.store.save(record)
            await self._fail(record.id, task.error)
            return None

        publishers = list(conflict.get("publishers") or record.outputs.get("discovery", {}).get("publishers") or [])
        accepted_cpm = float(resolution.get("accepted_cpm", conflict["counter_cpm"]))
        publisher_id = conflict.get("counter_publisher_id") or (publishers[0]["id"] if publishers else "unknown")
        fit = next((float(item.get("fit", 0.5)) for item in publishers if item["id"] == publisher_id), 0.5)
        agreed = {
            "status": "agreed",
            "deals": [{"publisher_id": publisher_id, "cpm": accepted_cpm, "fit": fit}],
            "resolved_from_conflict": True,
        }
        await self.store.save(record)
        await self._emit(record, "conflict.resolved", resolution)
        return agreed

    def _task_input(self, record: WorkflowRecord, task: TaskRecord) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "goal": record.goal,
            "budget_cpm": record.budget_cpm,
            "context": record.context,
        }
        discovery = record.outputs.get("discovery")
        negotiation = record.outputs.get("negotiation")
        creative = record.outputs.get("creative")
        if discovery:
            payload["publishers"] = discovery.get("publishers", [])
        if negotiation:
            payload["deals"] = self._deals_with_fit(record, negotiation.get("deals", []))
        if creative:
            payload["variants"] = creative.get("variants", [])
        return payload

    def _deals_with_fit(self, record: WorkflowRecord, deals: list[dict[str, Any]]) -> list[dict[str, Any]]:
        publishers = {
            item["id"]: item for item in record.outputs.get("discovery", {}).get("publishers", [])
        }
        enriched = []
        for deal in deals:
            item = dict(deal)
            if "fit" not in item and item.get("publisher_id") in publishers:
                item["fit"] = publishers[item["publisher_id"]].get("fit", 0.5)
            enriched.append(item)
        return enriched

    def _envelope(self, record: WorkflowRecord, task: TaskRecord) -> dict[str, Any]:
        if task.protocol == ProtocolName.MCP:
            return build_mcp_call(task.id, task.skill, task.input)
        return build_a2a_message(
            message_id=f"{record.id}:{task.id}",
            from_agent="supervisor",
            to_agent=task.agent,
            task_id=task.id,
            skill=task.skill,
            payload=task.input,
        )

    async def _handoff(self, record: WorkflowRecord, task: TaskRecord) -> None:
        dependents = [item for item in record.tasks if task.id in item.depends_on]
        for dependent in dependents:
            envelope = self._handoff_envelope(record, task, dependent)
            handoff = {
                "from_agent": task.agent,
                "to_agent": dependent.agent,
                "protocol": dependent.protocol.value,
                "task_id": dependent.id,
                "envelope": envelope,
            }
            record.handoffs.append(handoff)
            logger.info(
                "handoff workflow_id=%s from=%s to=%s protocol=%s",
                record.id,
                task.agent,
                dependent.agent,
                dependent.protocol.value,
            )
            await self._emit(record, "agent.handoff", handoff)

    def _handoff_envelope(
        self,
        record: WorkflowRecord,
        source: TaskRecord,
        dependent: TaskRecord,
    ) -> dict[str, Any]:
        payload = self._task_input(record, dependent)
        if dependent.protocol == ProtocolName.MCP:
            return build_mcp_call(dependent.id, dependent.skill, payload)
        return build_a2a_message(
            message_id=f"{record.id}:{source.id}->{dependent.id}",
            from_agent=source.agent,
            to_agent=dependent.agent,
            task_id=dependent.id,
            skill=dependent.skill,
            payload=payload,
        )

    async def _fail(self, workflow_id: str, error: str) -> None:
        record = await self._require(workflow_id)
        if record.status not in {
            WorkflowStatus.FAILED,
            WorkflowStatus.COMPLETED,
            WorkflowStatus.REJECTED,
        }:
            record.status = transition(record.status, WorkflowStatus.FAILED)
        record.error = error
        await self.store.save(record)
        await self._emit(record, "workflow.failed", {"error": error})

    async def _require(self, workflow_id: str) -> WorkflowRecord:
        record = await self.store.get(workflow_id)
        if record is None:
            raise WorkflowNotFound(workflow_id)
        return record

    async def _emit(self, record: WorkflowRecord, topic: str, payload: dict[str, Any]) -> None:
        event = {
            "topic": topic,
            "workflow_id": record.id,
            "at": utc_now().isoformat(),
            **payload,
        }
        await self.store.append_event(record.id, event)
        await self.event_bus.publish(topic, event)
