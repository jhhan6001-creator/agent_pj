"""In-Memory Async Event Bus (명세서 v0.4 4.2).

publish(event) → SQLite execution_events 에 저장 → 연결된 모든 구독자(WebSocket /ws/events)에 JSON 브로드캐스트.
구독자는 asyncio.Queue 하나씩 받는다. 느린 구독자는 오래된 이벤트부터 버린다(실행이 멈추지 않도록).
"""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional

from .telemetry import Telemetry

log = logging.getLogger("rdax.events")

_QUEUE_SIZE = 500
_RECENT_RESULTS = 200  # Platform 1.24.0: 모바일 「최근 AI 결과」용 결과 이벤트 보관 개수 (메모리, 재시작 시 비움)
_RESULT_TEXT_MAX = 4000


class EventBus:
    def __init__(self, telemetry: Optional[Telemetry] = None):
        self.telemetry = telemetry
        self._subscribers: set[asyncio.Queue] = set()
        self._internal: set[asyncio.Queue] = set()  # v4.2: 서버 내부 구독자(능동형 코파일럿 워커) — 접속 수에서 제외
        self._results: deque[dict[str, Any]] = deque(maxlen=_RECENT_RESULTS)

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
        if event.get("type") == "result":
            # 실시간 화면과 보관 목록이 같은 시각을 쓰도록 결과 이벤트에 서버 시각을 붙인다 (중복 표시 방지)
            if not event.get("created_at"):
                event = {**event, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self._keep_result(event)
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def _keep_result(self, event: dict[str, Any]) -> None:
        """Platform 1.24.0: 화면이 꺼져 있던 동안 끝난 AI 결과도 다시 볼 수 있도록 최근 결과를 보관한다."""
        text = str(event.get("text") or "")
        self._results.append({
            "project_id": str(event.get("project_id") or ""), "kind": str(event.get("kind") or ""),
            "message": str(event.get("message") or "")[:500], "text": text[:_RESULT_TEXT_MAX],
            "truncated": len(text) > _RESULT_TEXT_MAX, "files": list(event.get("files") or [])[:20],
            "run_id": str(event.get("run_id") or ""),
            "created_at": str(event.get("created_at") or datetime.now(timezone.utc).isoformat(timespec="seconds")),
        })

    def recent_results(self, limit: int = 20, visible: Any = None) -> list[dict[str, Any]]:
        """최근 결과(새것 먼저). visible(project_id) 가 False 인 과제는 뺀다."""
        out: list[dict[str, Any]] = []
        for r in reversed(self._results):
            if visible is not None and r["project_id"] and not visible(r["project_id"]):
                continue
            out.append(dict(r))
            if len(out) >= limit:
                break
        return out

    def subscribe(self, *, internal: bool = False) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=_QUEUE_SIZE)
        self._subscribers.add(q)
        if internal:
            self._internal.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)
        self._internal.discard(q)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers) - len(self._internal)


_default: Optional[EventBus] = None


def get_event_bus(telemetry: Optional[Telemetry] = None) -> EventBus:
    """프로세스 전역 싱글톤. 처음 부를 때 telemetry 를 연결한다."""
    global _default
    if _default is None:
        _default = EventBus(telemetry)
    elif telemetry is not None and _default.telemetry is None:
        _default.telemetry = telemetry
    return _default
