from __future__ import annotations

import json
import logging
from typing import Any, Protocol

from orchestrator.models import Plan, ProtocolName, TaskSpec

logger = logging.getLogger(__name__)

HEADROOM_MULTIPLIER = 1.25


class PlannerError(RuntimeError):
    """Raised when a planner cannot produce a usable plan or resolution."""


class Planner(Protocol):
    async def decompose(self, goal: str, context: dict[str, Any]) -> Plan: ...

    async def resolve_conflict(self, issue: str, context: dict[str, Any]) -> dict[str, Any]: ...


def compact_context(goal: str, context: dict[str, Any], max_chars: int) -> str:
    payload = {"goal": goal, "context": context}
    prompt = json.dumps({"goal": goal, "context": context}, default=str)
    if len(prompt) <= max_chars:
        return prompt
    truncated = prompt[: max(0, max_chars - 14)] + "...[truncated]"
    return truncated[:max_chars]


def default_campaign_plan() -> Plan:
    from orchestrator.routing import DEFAULT_PLAN

    return Plan(
        tasks=[task.model_copy() for task in DEFAULT_PLAN],
        rationale="Campaign goals decompose into discovery, negotiation, creative, and decision.",
    )


class MockPlanner:
    """Deterministic planner used locally and in tests. No model call."""

    def __init__(self, max_context_chars: int = 4000) -> None:
        self.max_context_chars = max_context_chars
        self.last_prompt: str | None = None

    async def decompose(self, goal: str, context: dict[str, Any]) -> Plan:
        self.last_prompt = compact_context(goal, context, self.max_context_chars)
        logger.info("planner.mock decompose chars=%s", len(self.last_prompt))
        return default_campaign_plan()

    async def resolve_conflict(self, issue: str, context: dict[str, Any]) -> dict[str, Any]:
        self.last_prompt = compact_context(issue, context, self.max_context_chars)
        budget = float(context["budget_cpm"])
        counter = float(context["counter_cpm"])
        if counter <= budget * HEADROOM_MULTIPLIER:
            return {
                "action": "accept_counter",
                "accepted_cpm": counter,
                "reason": "counter is within 25 percent of the campaign CPM budget",
            }
        return {
            "action": "reject",
            "reason": "counter exceeds the allowed CPM headroom",
        }


class VertexGeminiPlanner:
    """Vertex AI Gemini planner. Requires GCP credentials and the gcp extra."""

    def __init__(
        self,
        project_id: str,
        location: str,
        model: str,
        max_context_chars: int = 4000,
    ) -> None:
        if not project_id:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is required when GEMINI_MODE=vertex")
        try:
            from google import genai
        except ImportError as exc:  # pragma: no cover - optional production dependency
            raise RuntimeError(
                "google-genai is required when GEMINI_MODE=vertex. Install the gcp extra: uv sync --extra gcp"
            ) from exc
        self._client = genai.Client(vertexai=True, project=project_id, location=location)
        self._model = model
        self.max_context_chars = max_context_chars
        self.last_prompt: str | None = None

    async def decompose(self, goal: str, context: dict[str, Any]) -> Plan:
        self.last_prompt = compact_context(goal, context, self.max_context_chars)
        prompt = (
            "Decompose the campaign goal into ordered tasks. "
            "Return JSON with key tasks, each having id, agent, protocol, skill, depends_on. "
            "Allowed agents: discovery, negotiation, creative, decision. "
            "Allowed protocols: mcp, a2a.\n"
            f"{self.last_prompt}"
        )
        raw = await self._generate(prompt)
        try:
            parsed = json.loads(_extract_json(raw))
            tasks = [TaskSpec.model_validate(item) for item in parsed["tasks"]]
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise PlannerError(f"Gemini returned an invalid plan: {exc}") from exc
        return Plan(tasks=tasks, rationale=parsed.get("rationale", "vertex plan"))

    async def resolve_conflict(self, issue: str, context: dict[str, Any]) -> dict[str, Any]:
        self.last_prompt = compact_context(issue, context, self.max_context_chars)
        prompt = (
            "Resolve the negotiation conflict. Return JSON with action "
            "(accept_counter or reject), optional accepted_cpm, and reason.\n"
            f"{self.last_prompt}"
        )
        raw = await self._generate(prompt)
        try:
            parsed = json.loads(_extract_json(raw))
        except json.JSONDecodeError as exc:
            raise PlannerError(f"Gemini returned an invalid resolution: {exc}") from exc
        if parsed.get("action") not in {"accept_counter", "reject"}:
            raise PlannerError("Gemini resolution is missing a valid action")
        return parsed

    async def _generate(self, prompt: str) -> str:
        import asyncio

        response = await asyncio.to_thread(
            self._client.models.generate_content,
            model=self._model,
            contents=prompt,
        )
        text = getattr(response, "text", None)
        if not text:
            raise PlannerError("Gemini returned an empty response")
        return text


def _extract_json(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.startswith("json"):
            stripped = stripped[4:]
        stripped = stripped.strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1:
        raise PlannerError("no JSON object found in model response")
    return stripped[start : end + 1]


def build_planner(settings: Any) -> Planner:
    if settings.gemini_mode == "vertex":
        return VertexGeminiPlanner(
            project_id=settings.google_cloud_project,
            location=settings.google_cloud_location,
            model=settings.gemini_model,
            max_context_chars=settings.max_context_chars,
        )
    return MockPlanner(max_context_chars=settings.max_context_chars)


# Re-export protocol enum for planner consumers that validate model output.
__all__ = [
    "MockPlanner",
    "Planner",
    "PlannerError",
    "ProtocolName",
    "VertexGeminiPlanner",
    "build_planner",
    "compact_context",
    "default_campaign_plan",
]
