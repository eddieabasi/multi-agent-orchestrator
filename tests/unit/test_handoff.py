from __future__ import annotations

from agents.protocol import build_a2a_message, build_mcp_call, parse_agent_result
from orchestrator.events import InProcessEventBus
from orchestrator.models import ProtocolName


def test_mcp_call_uses_tools_call_envelope() -> None:
    envelope = build_mcp_call(
        call_id="discover",
        tool_name="discover_inventory",
        arguments={"goal": "trail campaign", "budget_cpm": 12.0},
    )
    assert envelope["jsonrpc"] == "2.0"
    assert envelope["method"] == "tools/call"
    assert envelope["params"]["name"] == "discover_inventory"
    assert envelope["params"]["arguments"]["budget_cpm"] == 12.0


def test_a2a_message_names_sender_and_skill() -> None:
    envelope = build_a2a_message(
        message_id="msg-1",
        from_agent="supervisor",
        to_agent="negotiation",
        task_id="negotiate",
        skill="negotiate_terms",
        payload={"budget_cpm": 12.0},
    )
    assert envelope["protocol"] == "a2a"
    assert envelope["from_agent"] == "supervisor"
    assert envelope["to_agent"] == "negotiation"
    assert envelope["task"]["skill"] == "negotiate_terms"


def test_parse_agent_result_reads_mcp_and_a2a() -> None:
    mcp_result = parse_agent_result(
        ProtocolName.MCP,
        {"jsonrpc": "2.0", "id": "discover", "result": {"publishers": []}},
    )
    a2a_result = parse_agent_result(
        ProtocolName.A2A,
        {"protocol": "a2a", "task": {"id": "negotiate", "status": "completed"}, "result": {"deals": []}},
    )
    assert mcp_result == {"publishers": []}
    assert a2a_result == {"deals": []}


async def test_event_bus_records_handoff_subscribers() -> None:
    bus = InProcessEventBus()
    received: list[dict] = []

    async def capture(event: dict) -> None:
        received.append(event)

    bus.subscribe("agent.handoff", capture)
    await bus.publish(
        "agent.handoff",
        {"from_agent": "discovery", "to_agent": "negotiation", "protocol": "a2a"},
    )

    assert len(received) == 1
    assert received[0]["to_agent"] == "negotiation"
    assert bus.published[0]["topic"] == "agent.handoff"
