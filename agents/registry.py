from __future__ import annotations

from agents.base import Agent
from agents.creative import CreativeAgent
from agents.decision import DecisionAgent
from agents.discovery import DiscoveryAgent
from agents.negotiation import NegotiationAgent
from orchestrator.models import AgentCard


class AgentRegistry:
    def __init__(self, agents: dict[str, Agent] | None = None) -> None:
        self._agents = agents or {}

    @classmethod
    def with_defaults(cls) -> AgentRegistry:
        agents: list[Agent] = [
            DiscoveryAgent(),
            NegotiationAgent(),
            CreativeAgent(),
            DecisionAgent(),
        ]
        return cls({agent.card.name: agent for agent in agents})

    def has(self, name: str) -> bool:
        return name in self._agents

    def get(self, name: str) -> Agent:
        return self._agents[name]

    def cards(self) -> list[AgentCard]:
        return [agent.card for agent in self._agents.values()]
