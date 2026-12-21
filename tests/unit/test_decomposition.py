from __future__ import annotations

from orchestrator.models import ProtocolName
from orchestrator.planner import MockPlanner
from orchestrator.routing import DEFAULT_PLAN, decompose_goal


async def test_mock_planner_decomposes_campaign_goal(autonomous_goal: dict) -> None:
    planner = MockPlanner(max_context_chars=4000)
    plan = await planner.decompose(autonomous_goal["goal"], autonomous_goal["context"])

    assert [task.id for task in plan.tasks] == ["discover", "negotiate", "create", "decide"]
    assert [task.agent for task in plan.tasks] == [
        "discovery",
        "negotiation",
        "creative",
        "decision",
    ]
    assert plan.tasks[0].depends_on == []
    assert plan.tasks[1].depends_on == ["discover"]
    assert plan.tasks[3].depends_on == ["discover", "negotiate", "create"]


async def test_decomposition_assigns_mcp_and_a2a_protocols(autonomous_goal: dict) -> None:
    plan = await decompose_goal(MockPlanner(), autonomous_goal["goal"], autonomous_goal["context"])
    protocols = {task.id: task.protocol for task in plan.tasks}

    assert protocols["discover"] == ProtocolName.MCP
    assert protocols["create"] == ProtocolName.MCP
    assert protocols["negotiate"] == ProtocolName.A2A
    assert protocols["decide"] == ProtocolName.A2A


async def test_planner_records_compacted_context(autonomous_goal: dict) -> None:
    planner = MockPlanner(max_context_chars=80)
    long_context = {"notes": "x" * 500, "market": "US"}
    await planner.decompose(autonomous_goal["goal"], long_context)

    assert planner.last_prompt is not None
    assert len(planner.last_prompt) <= 80
    assert "Launch a Q1" in planner.last_prompt or "goal" in planner.last_prompt.lower()


def test_default_plan_is_stable() -> None:
    assert [task.skill for task in DEFAULT_PLAN] == [
        "discover_inventory",
        "negotiate_terms",
        "generate_creative",
        "decide_allocation",
    ]
