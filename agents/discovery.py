from __future__ import annotations

from typing import Any

from agents.protocol import build_mcp_result, read_mcp_arguments
from orchestrator.models import AgentCard, ProtocolName

INVENTORY: list[dict[str, Any]] = [
    {"id": "trail-weekly", "name": "Trail Weekly", "floor_cpm": 9.5, "fit": 0.91},
    {"id": "ridge-review", "name": "Ridge Review", "floor_cpm": 11.0, "fit": 0.84},
    {"id": "city-sports", "name": "City Sports", "floor_cpm": 14.0, "fit": 0.62},
]


class DiscoveryAgent:
    card = AgentCard(
        name="discovery",
        protocol=ProtocolName.MCP,
        skills=["discover_inventory"],
        description="Finds publisher inventory that matches a campaign goal.",
    )

    async def handle(self, envelope: dict[str, Any]) -> dict[str, Any]:
        tool_name, arguments = read_mcp_arguments(envelope)
        if tool_name != "discover_inventory":
            raise ValueError(f"discovery cannot run tool {tool_name}")
        goal = str(arguments.get("goal", "")).lower()
        publishers = [dict(item) for item in INVENTORY]
        if "trail" in goal or "outdoor" in goal or "shoe" in goal:
            publishers = sorted(publishers, key=lambda item: item["fit"], reverse=True)
        return build_mcp_result(
            str(envelope.get("id", "discover")),
            {"publishers": publishers, "goal": arguments.get("goal", "")},
        )
