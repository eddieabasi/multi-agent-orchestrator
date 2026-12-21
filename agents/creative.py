from __future__ import annotations

from typing import Any

from agents.protocol import build_mcp_result, read_mcp_arguments
from orchestrator.models import AgentCard, ProtocolName


class CreativeAgent:
    card = AgentCard(
        name="creative",
        protocol=ProtocolName.MCP,
        skills=["generate_creative"],
        description="Drafts campaign variants for the agreed publishers.",
    )

    async def handle(self, envelope: dict[str, Any]) -> dict[str, Any]:
        tool_name, arguments = read_mcp_arguments(envelope)
        if tool_name != "generate_creative":
            raise ValueError(f"creative cannot run tool {tool_name}")
        deals = list(arguments.get("deals") or [])
        publisher_label = deals[0]["publisher_id"] if deals else "open-market"
        variants = [
            {
                "id": "v1",
                "headline": "Grip the ridge. Keep the pace.",
                "publisher_id": publisher_label,
            },
            {
                "id": "v2",
                "headline": "Trail shoes built for the long climb.",
                "publisher_id": publisher_label,
            },
        ]
        return build_mcp_result(
            str(envelope.get("id", "create")),
            {"variants": variants, "goal": arguments.get("goal", "")},
        )
