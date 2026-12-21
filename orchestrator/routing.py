from __future__ import annotations

from agents.registry import AgentRegistry
from orchestrator.models import Plan, ProtocolName, RoutedTask, TaskSpec
from orchestrator.planner import Planner

DEFAULT_PLAN: list[TaskSpec] = [
    TaskSpec(
        id="discover",
        agent="discovery",
        protocol=ProtocolName.MCP,
        skill="discover_inventory",
        depends_on=[],
    ),
    TaskSpec(
        id="negotiate",
        agent="negotiation",
        protocol=ProtocolName.A2A,
        skill="negotiate_terms",
        depends_on=["discover"],
    ),
    TaskSpec(
        id="create",
        agent="creative",
        protocol=ProtocolName.MCP,
        skill="generate_creative",
        depends_on=["discover", "negotiate"],
    ),
    TaskSpec(
        id="decide",
        agent="decision",
        protocol=ProtocolName.A2A,
        skill="decide_allocation",
        depends_on=["discover", "negotiate", "create"],
    ),
]


class RoutingError(ValueError):
    """Raised when a task cannot be assigned to a registered agent."""


def route_task(task: TaskSpec, registry: AgentRegistry) -> RoutedTask:
    if not registry.has(task.agent):
        raise RoutingError(f"no registered agent named {task.agent}")
    agent = registry.get(task.agent)
    if task.skill not in agent.card.skills:
        raise RoutingError(f"agent {task.agent} does not expose skill {task.skill}")
    return RoutedTask(
        task_id=task.id,
        agent_name=agent.card.name,
        protocol=task.protocol,
        skill=task.skill,
    )


async def decompose_goal(planner: Planner, goal: str, context: dict) -> Plan:
    plan = await planner.decompose(goal, context)
    if not plan.tasks:
        return Plan(tasks=list(DEFAULT_PLAN), rationale="fallback default campaign plan")
    return plan
