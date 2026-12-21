from __future__ import annotations

from typing import Any, Protocol

from orchestrator.models import AgentCard


class Agent(Protocol):
    card: AgentCard

    async def handle(self, envelope: dict[str, Any]) -> dict[str, Any]: ...
