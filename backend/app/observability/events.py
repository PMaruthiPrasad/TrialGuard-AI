"""Event log and live event bus.

Every event is written to ``agent_events`` (so a completed analysis can be replayed
long after it finished) and simultaneously published to an in-process bus that the
SSE endpoint consumes. The stream therefore carries real orchestration events at the
moment they happen - there is no polling loop dressed up as streaming, and no
synthetic progress.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.logging_config import get_logger
from app.models.base import new_id, utcnow
from app.models.observability import AgentEvent
from app.schemas.enums import EventType

log = get_logger(__name__)

# How many subscribers may queue up per analysis before we stop accepting more.
_MAX_SUBSCRIBERS = 8
_QUEUE_MAXSIZE = 512


class EventBus:
    """In-process fan-out of analysis events to live subscribers."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
        self._finished: set[str] = set()

    def subscribe(self, analysis_id: str) -> asyncio.Queue[dict[str, Any]] | None:
        queues = self._subscribers[analysis_id]
        if len(queues) >= _MAX_SUBSCRIBERS:
            return None
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=_QUEUE_MAXSIZE)
        queues.append(queue)
        return queue

    def unsubscribe(self, analysis_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        queues = self._subscribers.get(analysis_id)
        if not queues:
            return
        try:
            queues.remove(queue)
        except ValueError:
            pass
        if not queues:
            self._subscribers.pop(analysis_id, None)

    def publish(self, analysis_id: str, payload: dict[str, Any]) -> None:
        for queue in list(self._subscribers.get(analysis_id, [])):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                # A slow reader must never stall the orchestrator.
                log.warning("event_queue_full_dropping", analysis_id=analysis_id)

    def mark_finished(self, analysis_id: str) -> None:
        self._finished.add(analysis_id)

    def is_finished(self, analysis_id: str) -> bool:
        return analysis_id in self._finished


event_bus = EventBus()


class EventEmitter:
    """Records events for one analysis: to the database and to the live bus.

    It owns a short-lived session per write rather than sharing the caller's.
    Agents run concurrently and an AsyncSession is not safe for concurrent use, so
    a shared session would corrupt state the moment two agents logged at once.
    """

    def __init__(
        self,
        analysis_id: str,
        session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]],
        bus: EventBus | None = None,
    ) -> None:
        self.analysis_id = analysis_id
        self._session_factory = session_factory
        self.bus = bus or event_bus
        self._sequence = 0
        self._lock = asyncio.Lock()

    async def emit(
        self,
        event_type: EventType | str,
        message: str,
        *,
        agent_name: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        async with self._lock:
            self._sequence += 1
            sequence = self._sequence

        timestamp = utcnow()
        record = AgentEvent(
            id=new_id(),
            analysis_id=self.analysis_id,
            sequence=sequence,
            timestamp=timestamp,
            event_type=str(event_type),
            agent_name=agent_name,
            message=message,
            data=data,
        )
        try:
            async with self._session_factory() as session:
                session.add(record)
                await session.commit()
        except Exception as exc:  # noqa: BLE001 - never let logging break the run
            log.warning("event_persist_failed", error=str(exc), event=str(event_type))

        payload = {
            "id": record.id,
            "analysis_id": self.analysis_id,
            "sequence": sequence,
            "timestamp": timestamp.isoformat(),
            "event_type": str(event_type),
            "agent_name": agent_name,
            "message": message,
            "data": data or {},
        }
        self.bus.publish(self.analysis_id, payload)
        log.info("agent_event", **{k: v for k, v in payload.items() if k != "data"})
        return payload


async def list_events(session: AsyncSession, analysis_id: str) -> list[AgentEvent]:
    stmt = (
        select(AgentEvent)
        .where(AgentEvent.analysis_id == analysis_id)
        .order_by(AgentEvent.sequence)
    )
    return list((await session.execute(stmt)).scalars().all())


def format_timeline_entry(timestamp: datetime, message: str) -> str:
    return f"{timestamp.strftime('%H:%M:%S')} {message}"
