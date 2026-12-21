from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

logger = logging.getLogger(__name__)

EventHandler = Callable[[dict[str, Any]], Awaitable[None]]


class EventBus(Protocol):
    async def publish(self, topic: str, payload: dict[str, Any]) -> None: ...

    def subscribe(self, topic: str, handler: EventHandler) -> None: ...


class InProcessEventBus:
    """Local stand-in for Pub/Sub. Safe to use without GCP credentials."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self.published: list[dict[str, Any]] = []

    def subscribe(self, topic: str, handler: EventHandler) -> None:
        self._handlers[topic].append(handler)

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        event = {"topic": topic, **payload}
        self.published.append(event)
        logger.info("event topic=%s workflow_id=%s", topic, payload.get("workflow_id"))
        for handler in list(self._handlers[topic]):
            await handler(event)


class PubSubEventBus:
    """Production Pub/Sub publisher. Instantiated only when EVENT_BUS=pubsub."""

    def __init__(self, project_id: str, topic_prefix: str) -> None:
        try:
            from google.cloud import pubsub_v1
        except ImportError as exc:  # pragma: no cover - optional production dependency
            raise RuntimeError(
                "google-cloud-pubsub is required when EVENT_BUS=pubsub. "
                "Install the gcp extra: uv sync --extra gcp"
            ) from exc
        if not project_id:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT is required when EVENT_BUS=pubsub")
        self._publisher = pubsub_v1.PublisherClient()
        self._project_id = project_id
        self._topic_prefix = topic_prefix
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self.published: list[dict[str, Any]] = []

    def subscribe(self, topic: str, handler: EventHandler) -> None:
        self._handlers[topic].append(handler)

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        event = {"topic": topic, **payload}
        self.published.append(event)
        topic_id = f"{self._topic_prefix}-{topic.replace('.', '-')}"
        topic_path = self._publisher.topic_path(self._project_id, topic_id)
        data = json.dumps(event).encode("utf-8")
        await asyncio.to_thread(self._publisher.publish, topic_path, data)
        for handler in list(self._handlers[topic]):
            await handler(event)
