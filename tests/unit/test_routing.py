from __future__ import annotations

import pytest

from agents.registry import AgentRegistry
from orchestrator.models import ProtocolName, TaskSpec
from orchestrator.routing import RoutingError, route_task


def test_routes_each_specialist() -> None:
    registry = AgentRegistry.with_defaults()
    skills = {
        "discovery": "discover_inventory",
        "negotiation": "negotiate_terms",
        "creative": "generate_creative",
        "decision": "decide_allocation",
    }
    for agent_name, skill in skills.items():
        task = TaskSpec(
            id=f"task-{agent_name}",
            agent=agent_name,
            protocol=ProtocolName.A2A,
            skill=skill,
            depends_on=[],
        )
        routed = route_task(task, registry)
        assert routed.agent_name == agent_name
        assert routed.task_id == task.id


def test_unknown_agent_is_rejected() -> None:
    registry = AgentRegistry.with_defaults()
    task = TaskSpec(
        id="task-unknown",
        agent="pricing",
        protocol=ProtocolName.MCP,
        skill="quote",
        depends_on=[],
    )
    with pytest.raises(RoutingError, match="pricing"):
        route_task(task, registry)


def test_registry_exposes_agent_cards() -> None:
    registry = AgentRegistry.with_defaults()
    cards = {card.name: card for card in registry.cards()}
    assert set(cards) == {"discovery", "negotiation", "creative", "decision"}
    assert "discover_inventory" in cards["discovery"].skills
    assert cards["negotiation"].protocol == ProtocolName.A2A
    assert cards["creative"].protocol == ProtocolName.MCP
