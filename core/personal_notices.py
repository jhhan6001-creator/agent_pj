"""Platform 4.40.0 · 개인 Slack DM 알림 정책 (ADR 052).

한 사람에게 가는 Slack DM 을 바로 보내지 않고 이 대기열을 거친다. 팀원이 알림을 끄기 시작하면 Slack 도입이
실패한다는 전제로, 「행동이 필요한 것만 · 적게 · 일하는 시간에」 보낸다.

정책 (기본값은 config, 시범 2주차에 조정)
  1. 수신 설정   종류별로 끌 수 있다. 승인 대기 · 주간보고 입력 요청은 끌 수 없다.
  2. 조용한 시간 평일 19:00~08:00, 주말 · 공휴일은 보내지 않고 다음 근무일 08:00 에 보낸다.
  3. 하루 상한   정기 발송을 뺀 개인 DM 은 하루 8건. 넘으면 다음 근무일 아침에 보낸다.
  4. 묶음       같은 사람 · 같은 과제 · 같은 종류는 첫 건을 보내고, 30분 안에 생긴 것은 모아 한 건으로 보낸다.

전송 결과(sent · failed · muted)와 보낸 메시지의 채널 · ts 를 남긴다. 뒤에 처리 결과로 메시지를 고칠 때(4.44) 쓴다.
웹 화면 알림(personal_notice 이벤트)은 이 정책과 무관하게 바로 간다.
"""
from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked
from .scheduler import next_workday_at, now_kst, is_workday
from .work_calendar import KST


@dataclass(frozen=True)
class Kind:
    kind: str
    label: str
    mandatory: bool = False   # 끌 수 없음
    scheduled: bool = False   # 정기 발송: 묶음 · 하루 상한에서 뺀다


KINDS: dict[str, Kind] = {k.kind: k for k in (
    Kind("gate", "승인 대기", mandatory=True),
    Kind("weekly_ask", "주간보고 입력 요청", mandatory=True, scheduled=True),
    Kind("weekly_status", "주간보고 제출 현황(팀장)", scheduled=True),
    Kind("briefing", "아침 브리핑", scheduled=True),
    Kind("collab", "협조 요청"),
    Kind("pm", "PM 지정"),
    Kind("bottleneck", "병목 담당"),
    Kind("mention", "멘션"),
    Kind("revise", "수정 요청"),
    Kind("plan_ai", "AI 작업 결과"),
    Kind("procedure", "절차 등록 요청 · 답변 검토(팀장)"),
    Kind("procedure_owner", "절차 문서 작성 담당"),
    Kind("proposal", "검토할 제안"),  # 5.0 단위 16: 검토 권한자에게 처리 단추 DM
)}
OTHER = Kind("other", "기타 알림")

STATUSES = ("queued", "sent", "failed", "muted", "merged")
MAX_ATTEMPTS = 3

# send(slack_user_id, text, blocks) → {"ok": bool, "channel": str, "ts": str, "error": str}
Sender = Callable[[str, str, Optional[list[dict[str, Any]]]], Awaitable[dict[str, Any]]]
# render(items) → (text, blocks): 묶인 알림 여러 건을 한 메시지로
Renderer = Callable[[list[dict[str, Any]]], tuple[str, Optional[list[dict[str, Any]]]]]


def kind_of(kind: str) -> Kind:
    return KINDS.get(kind, OTHER)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


@dataclass
class Policy:
    quiet_start: time = time(19, 0)
    quiet_end: time = time(8, 0)
    daily_cap: int = 8
    bundle_minutes: int = 30
    cap_release: time = time(9, 0)  # 상한을 넘긴 알림을 보내는 시각 (아침 브리핑과 같다)

    def quiet(self, now: datetime) -> bool:
        now = now.astimezone(KST)
        if not is_workday(now.date()):
            return True
        t = now.timetz().replace(tzinfo=None)
        if self.quiet_start <= self.quiet_end:
            return self.quiet_start <= t < self.quiet_end
        return t >= self.quiet_start or t < self.quiet_end


class PersonalNotices:
    def __init__(self, db_path: Path, policy: Optional[Policy] = None,
                 clock: Callable[[], datetime] = now_kst):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        self.policy = policy or Policy()
        self.clock = clock
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS personal_notices (
                    id            TEXT PRIMARY KEY,
                    email         TEXT NOT NULL,
                    slack_user_id TEXT NOT NULL DEFAULT '',
                    kind          TEXT NOT NULL,
                    project_id    TEXT NOT NULL DEFAULT '',
                    ref           TEXT NOT NULL DEFAULT '',
                    text          TEXT NOT NULL,
                    link          TEXT NOT NULL DEFAULT '',
                    blocks_json   TEXT NOT NULL DEFAULT '',
                    status        TEXT NOT NULL DEFAULT 'queued',
                    reason        TEXT NOT NULL DEFAULT '',
                    deliver_after TEXT NOT NULL,
                    merged_into   TEXT NOT NULL DEFAULT '',
                    attempts      INTEGER NOT NULL DEFAULT 0,
                    last_error    TEXT NOT NULL DEFAULT '',
                    slack_channel TEXT NOT NULL DEFAULT '',
                    slack_ts      TEXT NOT NULL DEFAULT '',
                    created_at    TEXT NOT NULL,
                    sent_at       TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_personal_notices_due ON personal_notices(status, deliver_after);
                CREATE INDEX IF NOT EXISTS idx_personal_notices_person ON personal_notices(email, created_at);
                CREATE INDEX IF NOT EXISTS idx_personal_notices_ref ON personal_notices(ref);
                CREATE TABLE IF NOT EXISTS notify_prefs (
                    email      TEXT NOT NULL,
                    kind       TEXT NOT NULL,
                    enabled    INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (email, kind)
                );
            """)

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------ 저장 도우미
    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @retry_locked
    def _exec(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock, self._conn:
            return self._conn.execute(sql, tuple(args)).rowcount

    def get(self, notice_id: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM personal_notices WHERE id=?", (notice_id,))
        return rows[0] if rows else None

    # ------------------------------------------------------------------ 수신 설정
    def prefs(self, email: str) -> list[dict[str, Any]]:
        em = (email or "").strip().lower()
        saved = {r["kind"]: bool(r["enabled"]) for r in
                 self._rows("SELECT kind, enabled FROM notify_prefs WHERE email=?", (em,))}
        return [{"kind": k.kind, "label": k.label, "mandatory": k.mandatory,
                 "enabled": True if k.mandatory else saved.get(k.kind, True)} for k in KINDS.values()]

    def enabled(self, email: str, kind: str) -> bool:
        k = kind_of(kind)
        if k.mandatory:
            return True
        rows = self._rows("SELECT enabled FROM notify_prefs WHERE email=? AND kind=?",
                          ((email or "").strip().lower(), k.kind))
        return bool(rows[0]["enabled"]) if rows else True

    def set_pref(self, email: str, kind: str, enabled: bool) -> list[dict[str, Any]]:
        k = KINDS.get(kind)
        if k is None:
            raise KeyError(kind)
        if k.mandatory and not enabled:
            raise ValueError(f"「{k.label}」 알림은 끌 수 없습니다.")
        self._exec("INSERT INTO notify_prefs(email, kind, enabled, updated_at) VALUES (?, ?, ?, ?) "
                   "ON CONFLICT(email, kind) DO UPDATE SET enabled=excluded.enabled, updated_at=excluded.updated_at",
                   ((email or "").strip().lower(), kind, 1 if enabled else 0, _iso(datetime.now(timezone.utc))))
        return self.prefs(email)

    def set_prefs(self, email: str, enabled_kinds: Iterable[str]) -> list[dict[str, Any]]:
        """App Home 체크박스처럼 「켜 둔 종류 목록」을 한 번에 받는다. 끌 수 없는 종류는 늘 켜진다."""
        on = set(enabled_kinds)
        for k in KINDS.values():
            if not k.mandatory:
                self.set_pref(email, k.kind, k.kind in on)
        return self.prefs(email)

    # ------------------------------------------------------------------ 정책
    def sent_today(self, email: str, now: Optional[datetime] = None) -> int:
        now = (now or self.clock()).astimezone(KST)
        start = datetime.combine(now.date(), time(0, 0), KST)
        scheduled = tuple(k.kind for k in KINDS.values() if k.scheduled)
        marks = ",".join("?" * len(scheduled))
        rows = self._rows(f"SELECT COUNT(*) AS n FROM personal_notices WHERE email=? AND status='sent' "
                          f"AND sent_at>=? AND kind NOT IN ({marks})",
                          ((email or "").lower(), _iso(start), *scheduled))
        return int(rows[0]["n"]) if rows else 0

    def _last_sent(self, email: str, bundle: str, since: datetime) -> Optional[dict[str, Any]]:
        kind, project_id = bundle.split("|", 1)
        rows = self._rows("SELECT * FROM personal_notices WHERE email=? AND kind=? AND project_id=? AND status='sent' "
                          "AND sent_at>=? ORDER BY sent_at DESC LIMIT 1", (email, kind, project_id, _iso(since)))
        return rows[0] if rows else None

    def decide(self, email: str, kind: str, project_id: str, now: datetime, *,
               bundle: bool = True) -> tuple[str, str, datetime]:
        """(status, reason, deliver_after). status 는 queued(바로 또는 나중) · muted.
        bundle=False: 처리 버튼이 달린 알림(4.45.0)은 묶지 않는다. 버튼은 한 건에만 붙일 수 있기 때문이다."""
        k = kind_of(kind)
        if not self.enabled(email, kind):
            return "muted", "수신 꺼짐", now
        p = self.policy
        if p.quiet(now):
            return "queued", "조용한 시간", next_workday_at(now, p.quiet_end)
        if not k.scheduled:
            last = self._last_sent(email, f"{kind}|{project_id}", now - timedelta(minutes=p.bundle_minutes)) \
                if bundle else None
            if last:
                window_end = datetime.fromisoformat(last["sent_at"]) + timedelta(minutes=p.bundle_minutes)
                return "queued", "묶음", max(window_end.astimezone(KST), now)
            if p.daily_cap > 0 and self.sent_today(email, now) >= p.daily_cap:
                return "queued", "하루 상한", next_workday_at(now + timedelta(minutes=1), p.cap_release,
                                                         include_today=False)
        return "queued", "", now

    def submit(self, email: str, kind: str, text: str, *, slack_user_id: str = "", project_id: str = "",
               ref: str = "", link: str = "", blocks: Optional[list[dict[str, Any]]] = None,
               now: Optional[datetime] = None) -> dict[str, Any]:
        """알림 한 건을 대기열에 넣는다. 바로 보낼 것도 queued 로 들어가며 deliver_after 가 지금이다."""
        now = (now or self.clock()).astimezone(KST)
        em = (email or "").strip().lower()
        status, reason, after = self.decide(em, kind, project_id, now, bundle=not blocks)
        if not slack_user_id and status == "queued":
            status, reason = "muted", "Slack 미연결"
        nid = f"pn_{uuid.uuid4().hex[:12]}"
        self._exec("INSERT INTO personal_notices(id, email, slack_user_id, kind, project_id, ref, text, link, "
                   "blocks_json, status, reason, deliver_after, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (nid, em, slack_user_id, kind, project_id, ref[:200],
                    text[:3000], link[:500], json.dumps(blocks, ensure_ascii=False) if blocks else "", status, reason,
                    _iso(after), _iso(now)))
        return self.get(nid)  # type: ignore[return-value]

    # ------------------------------------------------------------------ 발송
    def due(self, now: Optional[datetime] = None) -> list[list[dict[str, Any]]]:
        """보낼 때가 된 알림을 (사람 · 종류 · 과제) 묶음으로 돌려준다. 묶음 안은 만든 순서."""
        now = (now or self.clock()).astimezone(KST)
        rows = self._rows("SELECT * FROM personal_notices WHERE status='queued' AND deliver_after<=? "
                          "ORDER BY created_at", (_iso(now),))
        groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for r in rows:
            alone = kind_of(r["kind"]).scheduled or bool(r["blocks_json"])  # 정기 발송 · 처리 버튼 알림은 한 건씩
            key = (r["email"], r["id"], "") if alone else (r["email"], r["kind"], r["project_id"])
            groups.setdefault(key, []).append(r)
        return list(groups.values())

    def mark_sent(self, items: list[dict[str, Any]], channel: str, ts: str, now: Optional[datetime] = None) -> None:
        at = _iso((now or self.clock()))
        head = items[0]["id"]
        self._exec("UPDATE personal_notices SET status='sent', attempts=attempts+1, slack_channel=?, slack_ts=?, "
                   "sent_at=?, last_error='' WHERE id=?", (channel, ts, at, head))
        for r in items[1:]:
            self._exec("UPDATE personal_notices SET status='merged', merged_into=?, slack_channel=?, slack_ts=?, "
                       "sent_at=? WHERE id=?", (head, channel, ts, at, r["id"]))

    def mark_failed(self, items: list[dict[str, Any]], error: str, now: Optional[datetime] = None) -> None:
        now = (now or self.clock()).astimezone(KST)
        for r in items:
            attempts = int(r["attempts"]) + 1
            if attempts >= MAX_ATTEMPTS:
                self._exec("UPDATE personal_notices SET status='failed', attempts=?, last_error=? WHERE id=?",
                           (attempts, error[:300], r["id"]))
            else:  # 5분 · 10분 뒤 다시
                retry = now + timedelta(minutes=5 * attempts)
                self._exec("UPDATE personal_notices SET attempts=?, last_error=?, deliver_after=? WHERE id=?",
                           (attempts, error[:300], _iso(retry), r["id"]))

    async def flush(self, send: Optional[Sender], render: Renderer,
                    now: Optional[datetime] = None) -> dict[str, int]:
        """보낼 때가 된 알림을 보낸다. Slack 이 없으면 아무것도 하지 않고 대기열에 둔다."""
        counts = {"sent": 0, "failed": 0, "merged": 0}
        if send is None:
            return counts
        for items in self.due(now):
            text, blocks = render(items)
            try:
                res = await send(items[0]["slack_user_id"], text, blocks)
            except Exception as exc:  # noqa: BLE001
                res = {"ok": False, "error": str(exc) or exc.__class__.__name__}
            if res.get("ok"):
                self.mark_sent(items, res.get("channel", ""), res.get("ts", ""), now)
                counts["sent"] += 1
                counts["merged"] += len(items) - 1
            else:
                self.mark_failed(items, res.get("error", "전송 실패"), now)
                counts["failed"] += 1
        return counts

    # ------------------------------------------------------------------ 조회
    def merged_into(self, notice_id: str) -> int:
        """이 알림 메시지에 함께 묶여 간 다른 알림 수 (묶인 메시지는 한 건 처리로 통째 고치지 않는다)."""
        rows = self._rows("SELECT COUNT(*) AS n FROM personal_notices WHERE merged_into=?", (notice_id,))
        return int(rows[0]["n"]) if rows else 0

    def cancel_ref(self, ref: str, reason: str = "처리됨") -> int:
        """5.0 단위 16: 다른 곳에서 이미 처리한 대상의 아직 안 간 알림을 거둔다(조용한 시간 · 묶음 대기 포함)."""
        if not ref:
            return 0
        return self._exec("UPDATE personal_notices SET status='cancelled', reason=? WHERE ref=? AND status='queued'",
                          (reason[:60], ref))

    def by_ref(self, ref: str) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM personal_notices WHERE ref=? AND status IN ('sent','merged') "
                          "ORDER BY sent_at DESC", (ref,))

    def recent(self, email: str = "", limit: int = 50) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM personal_notices", []
        if email:
            sql += " WHERE email=?"
            args.append(email.strip().lower())
        return self._rows(sql + " ORDER BY created_at DESC LIMIT ?", (*args, max(1, min(limit, 200))))

    def stats(self, since: datetime) -> dict[str, int]:
        rows = self._rows("SELECT status, COUNT(*) AS n FROM personal_notices WHERE created_at>=? GROUP BY status",
                          (_iso(since),))
        out = {s: 0 for s in STATUSES}
        out.update({r["status"]: int(r["n"]) for r in rows})
        return out


def public(row: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """화면용: 본문 일부와 상태만."""
    if not row:
        return None
    return {k: row[k] for k in ("id", "kind", "project_id", "status", "reason", "deliver_after", "attempts",
                                "last_error", "created_at", "sent_at")} | {
        "label": kind_of(row["kind"]).label, "summary": row["text"][:120]}
