"""RD-AX 5.0 단위 16 · 한 결정은 한 번만 (Platform 4.95.0, ADR 097).

설계 기준: 통합설계안 v1.2 6.3 「승인 · 담당 수락 · 병목 해소 — 대상 상태와 결정 번호로 한 번만 유효한 전환, 뒤늦은 Slack 버튼에는
완료자 · 시각과 현 상태」, 10.5 「같은 작업을 웹과 Slack 에서 누른 경우에도 최종 전환은 한 번」, 22.3 「대기 중인 Slack 발송 취소,
이미 보낸 카드의 버튼은 현 상태로」, 13장 병목 해소 「같은 해결 번호로 모두 종료, 오래된 처리 신호로 재개하지 않음」.

- 결정 기록(decision_claims): (종류 · 대상 · 결정 표식)마다 한 줄. 먼저 잡은 사람만 전환을 일으킨다. 늦게 온 쪽은 그 줄을 받아
  「누가 · 언제 · 어디서 · 무엇을」 했는지 보인다. 표식은 게이트면 게이트 번호(gate_id, 옛 게이트는 실행 번호), 병목이면 해소 시각처럼 그 결정 하나에만 맞는 값이다.
- 잡아 둔 뒤 전환이 일어나지 않았으면(실행 차단 · 피드백 대기) 놓아서 다시 누를 수 있게 한다. 서버가 잡은 채로 멈췄을 때는
  일정 시간이 지나고 대상이 여전히 열려 있으면 다음 사람이 이어받는다.
- 이 모듈은 기록만 한다. 실제 전환(engine.resume · bottlenecks.resolve_once · collab 판 번호 · 제안 결정 번호)은 각 저장 경로가 한다.
"""
from __future__ import annotations

import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from .db_utils import connect, retry_locked
from .work_calendar import KST

CODE = "already_decided"
STALE_AFTER = timedelta(minutes=10)

VIA_LABEL = {"web": "웹", "slack": "Slack", "slack_dm": "Slack DM", "slack_thread": "과제 스레드", "copilot": "AX 코파일럿",
             "mobile": "모바일"}

_DDL = """
CREATE TABLE IF NOT EXISTS decision_claims (
    key        TEXT PRIMARY KEY,
    kind       TEXT NOT NULL,
    target     TEXT NOT NULL,
    token      TEXT NOT NULL,
    verb       TEXT NOT NULL DEFAULT '',
    actor      TEXT NOT NULL DEFAULT '',
    actor_name TEXT NOT NULL DEFAULT '',
    via        TEXT NOT NULL DEFAULT '',
    state      TEXT NOT NULL DEFAULT 'claimed',
    created_at TEXT NOT NULL,
    settled_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_decision_claims_target ON decision_claims(kind, target, created_at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def key_of(kind: str, target: str, token: str) -> str:
    return f"{kind}|{target}|{token}"


class DecisionLedger:
    def __init__(self, db_path: Path | str, clock: Callable[[], str] = now_iso):
        self._db = Path(db_path)
        self._clock = clock
        self._lock = threading.Lock()
        with closing(connect(self._db)) as conn, conn:
            conn.executescript(_DDL)

    @retry_locked
    def claim(self, kind: str, target: str, token: str, *, verb: str, actor: str = "", actor_name: str = "",
              via: str = "web", still_open: Optional[Callable[[], bool]] = None) -> Optional[dict[str, Any]]:
        """처음 잡으면 None. 이미 있으면 그 기록(dict)을 돌려준다.
        잡은 채로 STALE_AFTER 가 지났고 still_open() 이 참이면(서버가 멈춘 경우) 이 사람이 이어받는다."""
        key = key_of(kind, target, str(token or ""))
        now = self._clock()
        with self._lock, closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "INSERT OR IGNORE INTO decision_claims(key, kind, target, token, verb, actor, actor_name, via, state, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'claimed', ?)",
                (key, kind, target, str(token or ""), verb, (actor or "").lower(), actor_name, via, now))
            if cur.rowcount:
                return None
            row = dict(conn.execute("SELECT * FROM decision_claims WHERE key=?", (key,)).fetchone())
            if row["state"] == "claimed" and _older(row["created_at"], now, STALE_AFTER) and still_open is not None:
                try:
                    reopen = bool(still_open())
                except Exception:  # noqa: BLE001
                    reopen = False
                if reopen:
                    conn.execute("UPDATE decision_claims SET verb=?, actor=?, actor_name=?, via=?, created_at=? WHERE key=?",
                                 (verb, (actor or "").lower(), actor_name, via, now, key))
                    return None
            return row

    @retry_locked
    def settle(self, kind: str, target: str, token: str) -> None:
        with self._lock, closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE decision_claims SET state='done', settled_at=? WHERE key=? AND state='claimed'",
                         (self._clock(), key_of(kind, target, str(token or ""))))

    @retry_locked
    def release(self, kind: str, target: str, token: str, actor: str = "") -> None:
        """전환이 일어나지 않았을 때 놓는다. 다른 사람이 이어받은 기록은 건드리지 않는다."""
        with self._lock, closing(connect(self._db)) as conn, conn:
            conn.execute("DELETE FROM decision_claims WHERE key=? AND state='claimed' AND actor=?",
                         (key_of(kind, target, str(token or "")), (actor or "").lower()))

    def record(self, kind: str, target: str, token: str, *, verb: str, actor: str = "", actor_name: str = "",
               via: str = "web") -> Optional[dict[str, Any]]:
        """이미 일어난 전환(예: 조건부 갱신으로 해소된 병목)을 남긴다. 처음이면 None."""
        prior = self.claim(kind, target, token, verb=verb, actor=actor, actor_name=actor_name, via=via)
        if prior is None:
            self.settle(kind, target, token)
        return prior

    def get(self, kind: str, target: str, token: str) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            row = conn.execute("SELECT * FROM decision_claims WHERE key=?", (key_of(kind, target, str(token or "")),)).fetchone()
        return dict(row) if row else None

    def last(self, kind: str, target: str) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            row = conn.execute("SELECT * FROM decision_claims WHERE kind=? AND target=? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                               (kind, target)).fetchone()
        return dict(row) if row else None


def _older(then: str, now: str, span: timedelta) -> bool:
    try:
        return datetime.fromisoformat(now) - datetime.fromisoformat(then) >= span
    except ValueError:
        return False


def ledger(engine: Any) -> DecisionLedger:
    """엔진마다 하나. 웹 · Slack · 과제 스레드가 같은 기록을 본다."""
    found = getattr(engine, "decisions", None)
    if found is None:
        found = DecisionLedger(engine.settings.db_path)
        engine.decisions = found
    return found


# ---------------------------------------------------------------- 문장
def when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(KST).strftime("%m/%d %H:%M")
    except (TypeError, ValueError):
        return ""


def who_did(prior: Optional[dict[str, Any]]) -> str:
    """「한팀장님이 01/02 18:10 Slack DM 에서 승인했습니다」. 기록이 없으면 빈 값."""
    if not prior:
        return ""
    name = prior.get("actor_name") or prior.get("actor") or "다른 팀원"
    where = VIA_LABEL.get(prior.get("via") or "", prior.get("via") or "")
    at = when(prior.get("settled_at") or prior.get("created_at") or "")
    verb = prior.get("verb") or "처리"
    tail = f"{verb}하는 중입니다" if prior.get("state") == "claimed" else f"{verb}했습니다"
    return " ".join(p for p in (f"{name}님이", at, f"{where}에서" if where else "", tail) if p) + "."


def already_text(prior: Optional[dict[str, Any]], state_label: str = "") -> str:
    head = "이미 처리된 결정입니다."
    did = who_did(prior)
    if did:
        head += " " + did
    if state_label:
        head += f" 지금 상태: {state_label}."
    return head


def conflict_detail(prior: Optional[dict[str, Any]], state_label: str = "") -> dict[str, Any]:
    """409 detail. 화면은 code 로 가르고 message 를 그대로 보인다."""
    p = prior or {}
    return {"code": CODE, "message": already_text(prior, state_label), "by": p.get("actor_name", ""),
            "at": p.get("settled_at") or p.get("created_at", ""), "via": p.get("via", ""), "verb": p.get("verb", ""),
            "state": state_label}


# ---------------------------------------------------------------- 승인 대기(게이트)
GATE = "gate"


def gate_token(gate: Optional[dict[str, Any]]) -> str:
    """게이트 하나에만 맞는 값. 새 게이트는 gate_id, 그 전에 저장된 게이트는 실행 번호 · 종류."""
    g = gate or {}
    return str(g.get("gate_id") or g.get("run_id") or g.get("kind") or "")


def gate_open(engine: Any, project_id: str, token: str) -> bool:
    """그 게이트가 아직 열려 있고 실행 중이 아닌가."""
    try:
        gate = engine.bb.get_project(project_id).pending_human_gate
    except Exception:  # noqa: BLE001
        return False
    return bool(gate) and gate_token(gate) == token and not engine.is_busy(project_id)


def claim_gate(engine: Any, project_id: str, gate: dict[str, Any], *, verb: str, actor: str, actor_name: str,
               via: str) -> Optional[dict[str, Any]]:
    token = gate_token(gate)
    return ledger(engine).claim(GATE, project_id, token, verb=verb, actor=actor, actor_name=actor_name, via=via,
                                still_open=lambda: gate_open(engine, project_id, token))


def finish_gate(engine: Any, project_id: str, token: str, actor: str) -> bool:
    """resume 이 끝난 뒤: 게이트가 닫혔으면 확정, 그대로면(차단 · 피드백 대기) 놓는다. 닫혔으면 True."""
    try:
        gate = engine.bb.get_project(project_id).pending_human_gate
    except Exception:  # noqa: BLE001
        gate = None
    if gate and gate_token(gate) == token:
        ledger(engine).release(GATE, project_id, token, actor)
        return False
    ledger(engine).settle(GATE, project_id, token)
    return True


def gate_gone_text(engine: Any, project_id: str) -> str:
    """대기 중인 게이트가 없을 때의 안내. 마지막 결정 기록이 있으면 누가 언제 했는지 붙인다."""
    prior = ledger(engine).last(GATE, project_id)
    return already_text(prior) if prior else "이미 처리된 승인 요청입니다. AX 에서 지금 상태를 확인해 주세요."


# ---------------------------------------------------------------- 병목 해소
BOTTLENECK = "bottleneck"


def bottleneck_resolved_by(engine: Any, row: dict[str, Any]) -> Optional[dict[str, Any]]:
    return ledger(engine).get(BOTTLENECK, str(row.get("id") or ""), str(row.get("resolved_at") or ""))


def record_bottleneck(engine: Any, row: dict[str, Any], *, actor: str, actor_name: str, via: str) -> None:
    ledger(engine).record(BOTTLENECK, str(row.get("id") or ""), str(row.get("resolved_at") or ""), verb="해소 처리",
                          actor=actor, actor_name=actor_name, via=via)


def bottleneck_already(engine: Any, row: dict[str, Any]) -> dict[str, Any]:
    prior = bottleneck_resolved_by(engine, row) or {
        "actor_name": "", "via": "", "verb": "해소 처리", "state": "done", "settled_at": row.get("resolved_at") or ""}
    return conflict_detail(prior, row.get("status_label") or "해소됨")
