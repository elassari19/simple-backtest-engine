"""Event-driven messaging system with Redis Pub/Sub."""

import asyncio
import json
from enum import Enum
from typing import Any, Callable, Dict, Optional, Set
from uuid import UUID

import redis.asyncio as redis
from pydantic import BaseModel


class EventType(str, Enum):
    """Event types for the EventBus."""

    TICK = "tick"
    TRADE = "trade"
    ORDER = "order"
    POSITION = "position"
    BALANCE = "balance"
    SIGNAL = "signal"
    ERROR = "error"
    BACKTEST_COMPLETE = "backtest_complete"
    OPTIMIZATION_COMPLETE = "optimization_complete"


class Event(BaseModel):
    """Event message model."""

    event_type: EventType
    workspace_id: Optional[UUID] = None
    session_id: Optional[str] = None
    data: Dict[str, Any] = {}
    timestamp: Optional[str] = None


class EventBus:
    """Redis Pub/Sub based event bus for internal messaging."""

    def __init__(self, redis_url: str = "redis://localhost:6379"):
        self.redis_url = redis_url
        self._client: Optional[redis.Redis] = None
        self._pubsub: Optional[redis.client.PubSub] = None
        self._handlers: Dict[EventType, Set[Callable]] = {}
        self._listen_task: Optional[asyncio.Task] = None

    async def connect(self) -> None:
        """Establish connection to Redis."""
        self._client = redis.from_url(
            self.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        await self._client.ping()
        self._pubsub = self._client.pubsub()

    async def disconnect(self) -> None:
        """Close Redis connection."""
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass
        if self._pubsub:
            await self._pubsub.close()
        if self._client:
            await self._client.close()
        self._client = None
        self._pubsub = None

    def subscribe(self, event_type: EventType, handler: Callable[[Event], Any]) -> None:
        """Subscribe a handler to an event type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = set()
        self._handlers[event_type].add(handler)

    def unsubscribe(self, event_type: EventType, handler: Callable[[Event], Any]) -> None:
        """Unsubscribe a handler from an event type."""
        if event_type in self._handlers:
            self._handlers[event_type].discard(handler)

    async def publish(
        self,
        event_type: EventType,
        data: Dict[str, Any],
        workspace_id: Optional[UUID] = None,
        session_id: Optional[str] = None,
    ) -> int:
        """Publish an event to the event bus."""
        if not self._client:
            raise RuntimeError("EventBus not connected")

        from datetime import datetime

        event = Event(
            event_type=event_type,
            workspace_id=workspace_id,
            session_id=session_id,
            data=data,
            timestamp=datetime.utcnow().isoformat(),
        )
        channel = f"events:{event_type.value}"
        return await self._client.publish(channel, event.model_dump_json())

    async def start_listening(self) -> None:
        """Start listening to subscribed channels."""
        if not self._pubsub:
            raise RuntimeError("EventBus not connected")

        for event_type in self._handlers:
            await self._pubsub.subscribe(f"events:{event_type.value}")

        self._listen_task = asyncio.create_task(self._listen_loop())

    async def _listen_loop(self) -> None:
        """Main listening loop for incoming events."""
        if not self._pubsub:
            return

        async for message in self._pubsub.listen():
            if message["type"] != "message":
                continue

            try:
                event_data = json.loads(message["data"])
                event = Event(**event_data)
            except Exception:
                continue

            handlers = self._handlers.get(event.event_type, set())
            for handler in handlers:
                try:
                    result = handler(event)
                    if asyncio.iscoroutine(result):
                        await result
                except Exception:
                    pass


event_bus = EventBus()