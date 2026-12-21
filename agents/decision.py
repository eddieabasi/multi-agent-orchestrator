from __future__ import annotations

from typing import Any

from agents.protocol import build_a2a_result, read_a2a_input
from orchestrator.models import AgentCard, ProtocolName


class DecisionAgent:
    card = AgentCard(
        name="decision",
        protocol=ProtocolName.A2A,
        skills=["decide_allocation"],
        description="Allocates spend across agreed publishers and creative variants.",
    )

    async def handle(self, envelope: dict[str, Any]) -> dict[str, Any]:
        task_id, skill, payload = read_a2a_input(envelope)
        if skill != "decide_allocation":
            raise ValueError(f"decision cannot run skill {skill}")
        deals = list(payload.get("deals") or [])
        variants = list(payload.get("variants") or [])
        if not deals:
            result = {"allocation": [], "reason": "no agreed deals"}
        else:
            weights = [max(float(deal.get("fit", 0.5)), 0.01) for deal in deals]
            total = sum(weights)
            allocation = []
            for index, deal in enumerate(deals):
                variant = variants[index % len(variants)] if variants else {"id": "v1"}
                allocation.append(
                    {
                        "publisher_id": deal["publisher_id"],
                        "share": round(weights[index] / total, 4),
                        "variant_id": variant["id"],
                        "cpm": deal.get("cpm"),
                    }
                )
            # Keep shares summing to 1 after rounding.
            drift = round(1.0 - sum(item["share"] for item in allocation), 4)
            allocation[0]["share"] = round(allocation[0]["share"] + drift, 4)
            result = {"allocation": allocation}
        return build_a2a_result(
            message_id=str(envelope.get("message_id", task_id)),
            from_agent="decision",
            to_agent=str(envelope.get("from_agent", "supervisor")),
            task_id=task_id,
            skill=skill,
            result=result,
        )
