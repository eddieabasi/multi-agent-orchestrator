from __future__ import annotations

from typing import Any

from agents.protocol import build_a2a_result, read_a2a_input
from orchestrator.models import AgentCard, ProtocolName


class NegotiationAgent:
    card = AgentCard(
        name="negotiation",
        protocol=ProtocolName.A2A,
        skills=["negotiate_terms"],
        description="Agrees publisher CPMs against the campaign budget.",
    )

    async def handle(self, envelope: dict[str, Any]) -> dict[str, Any]:
        task_id, skill, payload = read_a2a_input(envelope)
        if skill != "negotiate_terms":
            raise ValueError(f"negotiation cannot run skill {skill}")
        budget = float(payload.get("budget_cpm", 0))
        publishers = list(payload.get("publishers") or [])
        affordable = [item for item in publishers if float(item["floor_cpm"]) <= budget]
        if affordable:
            deals = [
                {"publisher_id": item["id"], "cpm": float(item["floor_cpm"]), "fit": float(item.get("fit", 0.5))}
                for item in affordable
            ]
            result = {"status": "agreed", "deals": deals}
        else:
            if not publishers:
                result = {"status": "conflict", "counter_cpm": budget, "publishers": []}
            else:
                best = min(publishers, key=lambda item: float(item["floor_cpm"]))
                result = {
                    "status": "conflict",
                    "counter_cpm": float(best["floor_cpm"]),
                    "counter_publisher_id": best["id"],
                    "publishers": publishers,
                }
        return build_a2a_result(
            message_id=str(envelope.get("message_id", task_id)),
            from_agent="negotiation",
            to_agent=str(envelope.get("from_agent", "supervisor")),
            task_id=task_id,
            skill=skill,
            result=result,
        )
