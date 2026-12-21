from __future__ import annotations

from agents.creative import CreativeAgent
from agents.decision import DecisionAgent
from agents.discovery import DiscoveryAgent
from agents.negotiation import NegotiationAgent
from agents.protocol import build_a2a_message, build_mcp_call
from orchestrator.models import ProtocolName


async def test_discovery_returns_publishers_for_goal() -> None:
    agent = DiscoveryAgent()
    response = await agent.handle(
        build_mcp_call(
            call_id="discover",
            tool_name="discover_inventory",
            arguments={"goal": "trail-running shoe campaign", "budget_cpm": 12.0},
        )
    )
    publishers = response["result"]["publishers"]
    assert len(publishers) >= 3
    assert {item["id"] for item in publishers} >= {"trail-weekly", "ridge-review"}


async def test_negotiation_agrees_when_budget_covers_floors() -> None:
    agent = NegotiationAgent()
    response = await agent.handle(
        build_a2a_message(
            message_id="n1",
            from_agent="supervisor",
            to_agent="negotiation",
            task_id="negotiate",
            skill="negotiate_terms",
            payload={
                "budget_cpm": 12.0,
                "publishers": [
                    {"id": "trail-weekly", "floor_cpm": 9.5, "fit": 0.91},
                    {"id": "ridge-review", "floor_cpm": 11.0, "fit": 0.84},
                    {"id": "city-sports", "floor_cpm": 14.0, "fit": 0.62},
                ],
            },
        )
    )
    assert response["result"]["status"] == "agreed"
    assert {deal["publisher_id"] for deal in response["result"]["deals"]} == {
        "trail-weekly",
        "ridge-review",
    }


async def test_negotiation_returns_conflict_when_budget_is_tight() -> None:
    agent = NegotiationAgent()
    response = await agent.handle(
        build_a2a_message(
            message_id="n2",
            from_agent="supervisor",
            to_agent="negotiation",
            task_id="negotiate",
            skill="negotiate_terms",
            payload={
                "budget_cpm": 8.0,
                "publishers": [
                    {"id": "trail-weekly", "floor_cpm": 9.5, "fit": 0.91},
                ],
            },
        )
    )
    assert response["result"]["status"] == "conflict"
    assert response["result"]["counter_cpm"] == 9.5


async def test_creative_and_decision_complete_the_chain() -> None:
    creative = CreativeAgent()
    creative_response = await creative.handle(
        build_mcp_call(
            call_id="create",
            tool_name="generate_creative",
            arguments={
                "goal": "trail campaign",
                "deals": [{"publisher_id": "trail-weekly", "cpm": 9.5}],
            },
        )
    )
    variants = creative_response["result"]["variants"]
    assert len(variants) == 2

    decision = DecisionAgent()
    decision_response = await decision.handle(
        build_a2a_message(
            message_id="d1",
            from_agent="supervisor",
            to_agent="decision",
            task_id="decide",
            skill="decide_allocation",
            payload={
                "deals": [
                    {"publisher_id": "trail-weekly", "cpm": 9.5, "fit": 0.91},
                    {"publisher_id": "ridge-review", "cpm": 11.0, "fit": 0.84},
                ],
                "variants": variants,
            },
        )
    )
    allocation = decision_response["result"]["allocation"]
    assert allocation[0]["publisher_id"] == "trail-weekly"
    assert abs(sum(item["share"] for item in allocation) - 1.0) < 1e-6
    assert decision.card.protocol == ProtocolName.A2A
