"""In-Memory Async Event Bus (명세서 v0.4 4.2).

publish(event) → SQLite execution_events 에 저장 → 연결된 모든 구독자(WebSocket /ws/events)에 JSON 브로드캐스트.
구독자는 asyncio.Queue 하나씩 받는다. 느린 구독자는 오래된 이벤트부터 버린다(실행이 멈추지 않도록).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from .telemetry import Telemetry

log = logging.getLogger("rdax.events")

_QUEUE_SIZE = 500


class EventBus:
    def __init__(self, telemetry: Optional[Telemetry] = None):
        self.telemetry = telemetry
        self._subscribers: set[asyncio.Queue] = set()

    async def publish(self, event: dict[str, Any]) -> dict[str, Any]:
        """이벤트를 저장하고 브로드캐스트한다. 실패해도 예외를 올리지 않는다(실행 우선)."""
        ev = dict(event)
        ev.setdefault("type", "execution")
        if self.telemetry is not None and ev["type"] == "execution":
            try:
                ev = {**self.telemetry.record_event(ev), "type": "execution"}
            except Exception:  # noqa: BLE001
                log.warning("execution_events 저장 실패", exc_info=True)
        self.broadcast(ev)
        return ev

    def broadcast(self, event: dict[str, Any]) -> None:
        for q in list(self._subscribers):
            if q.full():
                while not q.empty():
                    q.get_nowait()
                q.put_nowait({"type": "resync_required"})
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=_QUEUE_SIZE)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


_default: Optional[EventBus] = None


def get_event_bus(telemetry: Optional[Telemetry] = None) -> EventBus:
    """프로세스 전역 싱글톤. 처음 부를 때 telemetry 를 연결한다."""
    global _default
    if _default is None:
        _default = EventBus(telemetry)
    elif telemetry is not None and _default.telemetry is None:
        _default.telemetry = telemetry
    return _default
