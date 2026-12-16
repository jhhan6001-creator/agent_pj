"""Platform 1.21 · Slack 알림 전달 결과 기록 (저장과 전달을 분리).

과제 저장이 성공해도 Slack 전송은 실패할 수 있다. 전송 시도마다 결과(sent · failed · skipped)를 남기고,
실패한 알림은 같은 스레드에 「알림만」 다시 보낸다. 재전송은 과제 실행 · 승인을 다시 일으키지 않는다.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

STATUSES = ("queued", "sent", "failed", "skipped")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class NotifyOutbox:
    def __init__(self, db_path: Path):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS notify_outbox (
                    id          TEXT PRIMARY KEY,
                    project_id  TEXT NOT NULL,
                    thread_id   TEXT NOT NULL DEFAULT '',
                    kind        TEXT NOT NULL DEFAULT '',
                    summary     TEXT NOT NULL DEFAULT '',
                    text        TEXT NOT NULL,
                    status      TEXT NOT NULL DEFAULT 'queued',
                    attempts    INTEGER NOT NULL DEFAULT 0,
                    last_error  TEXT NOT NULL DEFAULT '',
                    created_by  TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_notify_outbox_project ON notify_outbox(project_id, status, created_at);
            """)

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @retry_locked
    def _exec(self, sql: str, args: Any = ()) -> int:
        with self._lock, self._conn:
            return self._conn.execute(sql, tuple(args)).rowcount

    def get(self, notice_id: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM notify_outbox WHERE id=?", (notice_id,))
        return rows[0] if rows else None

    def list(self, project_id: str, status: str = "", limit: int = 20) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM notify_outbox WHERE project_id=?", [project_id]
        if status:
            sql += " AND status=?"
            args.append(status)
        return self._rows(sql + " ORDER BY created_at DESC LIMIT ?", args + [max(1, min(limit, 100))])

    def create(self, project_id: str, thread_id: str, text: str, *, kind: str = "", summary: str = "",
               created_by: str = "", status: str = "queued") -> dict[str, Any]:
        nid, now = f"nt_{uuid.uuid4().hex[:12]}", now_iso()
        self._exec("INSERT INTO notify_outbox(id, project_id, thread_id, kind, summary, text, status, created_by, "
                   "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (nid, project_id, thread_id, kind, summary[:200], text[:8000],
                    status if status in STATUSES else "queued", created_by[:120], now, now))
        return self.get(nid)  # type: ignore[return-value]

    def mark(self, notice_id: str, status: str, error: str = "", attempted: bool = True) -> Optional[dict[str, Any]]:
        self._exec("UPDATE notify_outbox SET status=?, last_error=?, attempts=attempts+?, updated_at=? WHERE id=?",
                   (status, error[:300], 1 if attempted else 0, now_iso(), notice_id))
        return self.get(notice_id)

    async def deliver(self, notice: dict[str, Any], send: Optional[Callable[[str, str, str], Awaitable[None]]]
                      ) -> dict[str, Any]:
        """send(project_id, thread_id, text) 를 한 번 시도하고 결과를 남긴다. send 가 없으면 skipped."""
        if send is None:
            return self.mark(notice["id"], "skipped", "Slack 연결 대상 스레드가 없습니다.", attempted=False) or notice
        try:
            await send(notice["project_id"], notice["thread_id"], notice["text"])
        except Exception as exc:  # noqa: BLE001
            return self.mark(notice["id"], "failed", str(exc) or exc.__class__.__name__) or notice
        return self.mark(notice["id"], "sent") or notice


def public(notice: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """화면용 (본문 원문은 그대로 두되 내부 필드 정리)."""
    if not notice:
        return None
    return {k: notice[k] for k in ("id", "project_id", "kind", "summary", "status", "attempts", "last_error",
                                   "created_at", "updated_at")}
