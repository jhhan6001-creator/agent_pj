"""Platform 4.87.0 · 팀장 전용 결정 · 지원 · 근거 화면 (RD-AX 5.0 작업 단위 12, ADR 089).

설계안 v1.2 9장(팀장 전용 코파일럿) · 12장 1절(자료 경계) · 18장 1절 「지원 · 근거 확인과 본인 정정, 직원 자동 점수 없음」.
코파일럿 통합개발기준 C5: 팀장 화면에 개인별 제안 수락 성향을 보이지 않는다.

여는 조건(9.2): 활성 계정 + 실제 역할 팀장(미리보기 중이면 낮은 역할) + 「팀 운영 화면」 권한. 관리자 권한만으로는 열리지 않는다.
모든 근거는 그 팀장이 볼 수 있는 과제로 거른다(ADR 080 can_view_rule). 볼 수 없는 과제는 건수 · 이유 · 제목에 남지 않는다.

근거로 쓰는 것: 합의한 계획의 단계 배정 · 과제 담당(PM) · 공식 협조 요청 · 병목 · 승인 대기 · 주간보고 제출 여부(제출본 내용은 읽지 않음).
쓰지 않는 것: 개인방 · 개인 초안 · 개인 기억 · 활동 타임라인 · Slack 개인 대화 · 접속 시간 · 토큰 · 모델 사용량 · 제안 수락 성향.
자동 점수 · 순위 · 「역량 낮음」 같은 단정은 만들지 않는다. 팀원 카드는 이름 순이다.

저장(lead_desk 표 셋)
- lead_notes      : 1:1 질문 · 상담 메모. 자료 등급 lead_private(작성한 팀장만, ADR 078).
- lead_support    : 지원 약속. 받는 사람에게는 요청 내용 · 근거 · 기한만 보인다. 미응답은 동의로 보지 않는다.
- lead_corrections: 당사자의 근거 정정 요청과 팀장의 판단(사유 필수). 받아들인 정정은 다음 요약에서 빠지고, 요청 때 근거판을 남긴다.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import data_scope
from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger(__name__)

KST = timezone(timedelta(hours=9))
LEAD_PERMISSION = "view_team_operations"
RECENT_DAYS = 28            # 팀원 카드의 「최근 4주」
RISK_DAYS = 2               # 마감 위험: 오늘부터 이틀 안
MAX_TEXT = 300

SUPPORT_KINDS = {"collab": "협조 요청", "schedule": "일정 조율", "review": "추가 검토", "confirm": "담당자 확인", "support": "지원 약속"}
SUPPORT_STATUS = {"open": "답 기다림", "accepted": "수락", "adjusted": "조율 제안", "done": "해소 확인", "dropped": "취소"}
CORRECTION_STATUS = {"requested": "확인 대기", "accepted": "정정 반영", "rejected": "유지"}
SECTION_ORDER = ("decision", "shared", "deadline", "thin")
SECTION_LABELS = {"decision": "내 결정", "shared": "여러 과제를 막는 공통 원인", "deadline": "마감 위험", "thin": "자료 불충분"}
DISCIPLINE_LABELS = {"lead": "팀장", "planner": "기획", "hw": "회로", "fw": "펌웨어", "me": "기구"}


class LeadDeskError(ValueError):
    """사용자에게 그대로 보일 입력 오류."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _kst_date(iso: str) -> Optional[date]:
    if not iso:
        return None
    try:
        if len(iso) == 10:
            return date.fromisoformat(iso)
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(KST).date()
    except ValueError:
        return None


def _clean(text: Any, limit: int = MAX_TEXT) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


# ---------------------------------------------------------------- 여는 조건
def lead_allowed(ctx: Any) -> bool:
    """서버 판정(9.2). 버튼 숨김과 따로 매 요청에서 다시 본다. 역할을 회수하면 다음 요청부터 바로 닫힌다."""
    return bool(getattr(ctx, "active", False) and getattr(ctx, "role", "") == "lead" and not getattr(ctx, "preview", False)
                and ctx.can(LEAD_PERMISSION))


# ---------------------------------------------------------------- 저장
class LeadDeskStore:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS lead_notes (
                    id TEXT PRIMARY KEY,
                    author_account TEXT NOT NULL,
                    member_email TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_lead_notes_author ON lead_notes(author_account, member_email);
                CREATE TABLE IF NOT EXISTS lead_support (
                    id TEXT PRIMARY KEY,
                    lead_account TEXT NOT NULL,
                    lead_email TEXT NOT NULL DEFAULT '',
                    to_email TEXT NOT NULL,
                    member_email TEXT NOT NULL DEFAULT '',
                    project_id TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL,
                    what TEXT NOT NULL,
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    due_date TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'open',
                    answer_due TEXT NOT NULL DEFAULT '',
                    answered_at TEXT NOT NULL DEFAULT '',
                    closed_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_lead_support_to ON lead_support(to_email, status);
                CREATE TABLE IF NOT EXISTS lead_corrections (
                    id TEXT PRIMARY KEY,
                    member_email TEXT NOT NULL,
                    member_account TEXT NOT NULL DEFAULT '',
                    evidence_key TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'requested',
                    decided_by TEXT NOT NULL DEFAULT '',
                    decision_reason TEXT NOT NULL DEFAULT '',
                    decided_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_lead_corr_member ON lead_corrections(member_email, status);
            """)

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @retry_locked
    def _exec(self, sql: str, args: Any = ()) -> int:
        with self._lock, self._conn:
            return self._conn.execute(sql, args).rowcount

    # -- 1:1 질문 · 상담 메모(lead_private)
    def add_note(self, author_account: str, member_email: str, body: str) -> dict[str, Any]:
        body = _clean(body, 2000)
        if not author_account:
            raise LeadDeskError("로그인한 팀장만 메모를 남길 수 있습니다.")
        if not body:
            raise LeadDeskError("메모 내용이 필요합니다.")
        nid, now = "ln_" + uuid.uuid4().hex[:12], now_iso()
        self._exec("INSERT INTO lead_notes(id, author_account, member_email, body, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                   (nid, author_account, (member_email or "").strip().lower(), body, now, now))
        return self.note(nid) or {}

    def note(self, nid: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM lead_notes WHERE id=?", (nid,))
        return rows[0] if rows else None

    def notes(self, author_account: str, member_email: str = "") -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM lead_notes WHERE author_account=?", [author_account]
        if member_email:
            sql += " AND member_email=?"
            args.append(member_email.strip().lower())
        return self._rows(sql + " ORDER BY created_at DESC LIMIT 100", args)

    def delete_note(self, nid: str) -> bool:
        return self._exec("DELETE FROM lead_notes WHERE id=?", (nid,)) > 0

    # -- 지원 약속
    def add_support(self, *, lead_account: str, lead_email: str, to_email: str, member_email: str, project_id: str,
                    kind: str, what: str, evidence: list[dict[str, Any]], due_date: str) -> dict[str, Any]:
        if kind not in SUPPORT_KINDS:
            raise LeadDeskError(f"지원 종류는 {', '.join(SUPPORT_KINDS)} 중 하나입니다.")
        what = _clean(what)
        if not what:
            raise LeadDeskError("무엇을 지원할지 한 줄로 적어 주세요.")
        if due_date:
            try:
                date.fromisoformat(due_date)
            except ValueError as exc:
                raise LeadDeskError("기한은 YYYY-MM-DD 입니다.") from exc
        sid, now = "ls_" + uuid.uuid4().hex[:12], now_iso()
        ev = [{k: _clean(e.get(k), 120) for k in ("key", "label") if e.get(k)} for e in evidence[:6] if isinstance(e, dict)]
        self._exec("INSERT INTO lead_support(id, lead_account, lead_email, to_email, member_email, project_id, kind, what, evidence_json, "
                   "due_date, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (sid, lead_account, (lead_email or "").lower(), to_email.strip().lower(), (member_email or to_email).strip().lower(),
                    project_id or "", kind, what, json.dumps(ev, ensure_ascii=False), due_date or "", "open", now, now))
        return self.support(sid) or {}

    @staticmethod
    def _support_out(r: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in r.items() if k not in ("evidence_json", "lead_account")}
        try:
            out["evidence"] = json.loads(r.get("evidence_json") or "[]")
        except ValueError:
            out["evidence"] = []
        out["kind_label"] = SUPPORT_KINDS.get(r["kind"], r["kind"])
        out["status_label"] = SUPPORT_STATUS.get(r["status"], r["status"])
        out["waiting_days"] = 0
        if r["status"] == "open":
            d = _kst_date(r["created_at"])
            out["waiting_days"] = max(0, (datetime.now(KST).date() - d).days) if d else 0
        return out

    def support(self, sid: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM lead_support WHERE id=?", (sid,))
        return self._support_out(rows[0]) if rows else None

    def support_raw(self, sid: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM lead_support WHERE id=?", (sid,))
        return rows[0] if rows else None

    def supports(self, *, lead_account: str = "", to_email: str = "", member_email: str = "",
                 open_only: bool = False) -> list[dict[str, Any]]:
        where, args = [], []
        if lead_account:
            where.append("lead_account=?"), args.append(lead_account)
        if to_email:
            where.append("to_email=?"), args.append(to_email.strip().lower())
        if member_email:
            where.append("member_email=?"), args.append(member_email.strip().lower())
        if open_only:
            where.append("status IN ('open','accepted','adjusted')")
        sql = "SELECT * FROM lead_support" + (" WHERE " + " AND ".join(where) if where else "")
        return [self._support_out(r) for r in self._rows(sql + " ORDER BY created_at DESC LIMIT 200", args)]

    def answer_support(self, sid: str, to_email: str, answer: str, due_date: str = "") -> dict[str, Any]:
        """받는 사람의 답. 수락 · 조율 제안만. 답하지 않으면 그대로 「답 기다림」이다."""
        r = self.support_raw(sid)
        if r is None or r["to_email"] != (to_email or "").strip().lower():
            raise KeyError(sid)
        if answer not in ("accepted", "adjusted"):
            raise LeadDeskError("답은 수락(accepted) 또는 조율 제안(adjusted)입니다.")
        if r["status"] not in ("open", "accepted", "adjusted"):
            raise LeadDeskError("이미 닫힌 지원입니다.")
        if answer == "adjusted":
            try:
                date.fromisoformat(due_date)
            except ValueError as exc:
                raise LeadDeskError("조율 제안에는 새 기한(YYYY-MM-DD)이 필요합니다.") from exc
        now = now_iso()
        self._exec("UPDATE lead_support SET status=?, answer_due=?, answered_at=?, updated_at=? WHERE id=?",
                   (answer, due_date if answer == "adjusted" else "", now, now, sid))
        return self.support(sid) or {}

    def close_support(self, sid: str, lead_account: str, status: str, note: str = "") -> dict[str, Any]:
        """팀장이 닫는다: 해소 확인(done) · 취소(dropped) · 조율안 받아들이기(open 으로 기한 바꿈)."""
        r = self.support_raw(sid)
        if r is None or r["lead_account"] != lead_account:
            raise KeyError(sid)
        now = now_iso()
        if status == "agree_adjusted":
            if r["status"] != "adjusted":
                raise LeadDeskError("조율 제안이 온 지원만 새 기한으로 바꿀 수 있습니다.")
            self._exec("UPDATE lead_support SET status='accepted', due_date=answer_due, updated_at=? WHERE id=?", (now, sid))
        elif status in ("done", "dropped"):
            self._exec("UPDATE lead_support SET status=?, closed_note=?, updated_at=? WHERE id=?", (status, _clean(note), now, sid))
        else:
            raise LeadDeskError("status 는 done · dropped · agree_adjusted 중 하나입니다.")
        return self.support(sid) or {}

    # -- 근거 정정
    def request_correction(self, member_email: str, member_account: str, evidence: dict[str, Any], reason: str) -> dict[str, Any]:
        reason = _clean(reason)
        if not reason:
            raise LeadDeskError("정정할 이유를 한 줄로 적어 주세요.")
        em = member_email.strip().lower()
        key = evidence["key"]
        if self._rows("SELECT id FROM lead_corrections WHERE member_email=? AND evidence_key=? AND status='requested'", (em, key)):
            raise LeadDeskError("이 근거에 대한 정정 요청이 이미 확인을 기다리고 있습니다.")
        cid = "lc_" + uuid.uuid4().hex[:12]
        self._exec("INSERT INTO lead_corrections(id, member_email, member_account, evidence_key, reason, snapshot_json, status, created_at) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (cid, em, member_account, key, reason, json.dumps(evidence, ensure_ascii=False), "requested", now_iso()))
        return self.correction(cid) or {}

    @staticmethod
    def _corr_out(r: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in r.items() if k not in ("snapshot_json", "member_account")}
        try:
            out["snapshot"] = json.loads(r.get("snapshot_json") or "{}")
        except ValueError:
            out["snapshot"] = {}
        out["status_label"] = CORRECTION_STATUS.get(r["status"], r["status"])
        return out

    def correction(self, cid: str) -> Optional[dict[str, Any]]:
        rows = self._rows("SELECT * FROM lead_corrections WHERE id=?", (cid,))
        return self._corr_out(rows[0]) if rows else None

    def corrections(self, *, member_email: str = "", status: str = "") -> list[dict[str, Any]]:
        where, args = [], []
        if member_email:
            where.append("member_email=?"), args.append(member_email.strip().lower())
        if status:
            where.append("status=?"), args.append(status)
        sql = "SELECT * FROM lead_corrections" + (" WHERE " + " AND ".join(where) if where else "")
        return [self._corr_out(r) for r in self._rows(sql + " ORDER BY created_at DESC LIMIT 200", args)]

    def decide_correction(self, cid: str, decided_by: str, decision: str, reason: str) -> dict[str, Any]:
        r = self.correction(cid)
        if r is None:
            raise KeyError(cid)
        if r["status"] != "requested":
            raise LeadDeskError("이미 판단한 정정 요청입니다.")
        if decision not in ("accepted", "rejected"):
            raise LeadDeskError("decision 은 accepted 또는 rejected 입니다.")
        reason = _clean(reason)
        if not reason:
            raise LeadDeskError("판단 사유를 적어 주세요. 당사자에게 그대로 보입니다.")
        self._exec("UPDATE lead_corrections SET status=?, decided_by=?, decision_reason=?, decided_at=? WHERE id=?",
                   (decision, decided_by, reason, now_iso(), cid))
        return self.correction(cid) or {}

    def excluded_keys(self) -> dict[str, set[str]]:
        """받아들인 정정: 사람별로 다음 요약 · 집계에서 빼는 근거."""
        out: dict[str, set[str]] = {}
        for r in self._rows("SELECT member_email, evidence_key FROM lead_corrections WHERE status='accepted'"):
            out.setdefault(r["member_email"], set()).add(r["evidence_key"])
        return out


# ---------------------------------------------------------------- 읽기: 공통 재료
class _Part:
    def __init__(self) -> None:
        self.failed: list[str] = []

    def run(self, area: str, fn: Callable[[], Any], default: Any) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - 한 영역을 못 읽어도 나머지는 준다. 못 읽은 영역은 이름으로 알린다
            log.warning("팀장 화면 %s 조회 실패", area, exc_info=True)
            self.failed.append(area)
            return default


def period_of(week: date) -> tuple[date, date]:
    """보고 주(금요일) → 그 주 월요일 ~ 일요일."""
    start = week - timedelta(days=week.weekday())
    return start, start + timedelta(days=6)


class Material:
    """한 요청 동안 한 번만 읽는 공통 재료. 모든 줄은 보는 사람이 볼 수 있는 과제로 이미 걸러져 있다."""

    def __init__(self, engine: Any, viewer: Any, week: date, today: Optional[date] = None):
        from .project_status import open_bottlenecks, status_list
        self.engine, self.viewer, self.week = engine, viewer, week
        self.today = today or datetime.now(KST).date()
        self.start, self.end = period_of(week)
        self.part = _Part()
        listed = self.part.run("projects", lambda: status_list(engine, viewer, scope="visible"), {"items": [], "as_of": ""})
        self.as_of = listed.get("as_of") or datetime.now(KST).isoformat(timespec="seconds")
        self.projects = {p["project_id"]: p for p in listed["items"]}
        self.names = {pid: p["project_name"] for pid, p in self.projects.items()}
        pids = set(self.projects)
        self.bottlenecks = [b for pid, rows in self.part.run("bottlenecks", lambda: open_bottlenecks(engine), {}).items()
                            if pid in pids for b in rows]
        plans = getattr(engine, "plans", None)
        self.stages = self.part.run("plans", lambda: plans.store.official_stages(pids), []) if plans is not None else []
        collab = getattr(engine, "collab", None)
        self.collabs = [c for c in (self.part.run("collab", lambda: collab.list_collabs(limit=100), []) if collab is not None else [])
                        if c.get("project_id") in pids]
        self.owners = self.part.run("owners", lambda: engine.ops.project_owners(), {})
        self.users = {u["email"].lower(): u for u in self.part.run("users", lambda: engine.ops.list_users(), [])
                      if u.get("is_active") and u.get("account_status", "active") not in ("pending", "rejected")}
        flow = getattr(engine, "weekly_flow", None)
        self.weekly = self.part.run("weekly", lambda: flow.store.status(week), None) if flow is not None else None
        self.weekly_items = self.part.run("weekly", lambda: flow.store.items(), []) if flow is not None else []
        last = self.part.run("changes", self._last_change, {})
        self.last_change = last

    def _last_change(self) -> dict[str, Any]:
        allowed = [k for k, v in (getattr(self.viewer.ctx, "permissions", {}) or {}).items() if v]
        rows, _ = self.engine.changes.list(limit=20, allowed=allowed)
        for r in rows:
            if not r.get("project_id") or r["project_id"] in self.projects:
                return {"change_id": r.get("id"), "at": r.get("at", "")}
        return {}

    def name(self, email: str) -> str:
        u = self.users.get((email or "").lower())
        return (u.get("display_name") if u else "") or (email.split("@")[0] if email else "담당 미지정")

    def pname(self, pid: str) -> str:
        return self.names.get(pid, "공통")


def _ev(key: str, kind: str, label: str, *, project_id: str = "", at: str = "", project_name: str = "") -> dict[str, Any]:
    return {"key": key, "kind": kind, "label": label, "project_id": project_id, "project_name": project_name, "at": at}


# ---------------------------------------------------------------- 아침 요약(9.1 · 9.4 의 1)
def briefing(engine: Any, viewer: Any, week: date, *, store: Optional[LeadDeskStore] = None,
             today: Optional[date] = None) -> dict[str, Any]:
    m = Material(engine, viewer, week, today)
    today = m.today
    soon = today + timedelta(days=RISK_DAYS)
    items: list[dict[str, Any]] = []

    def add(section: str, key: str, title: str, why: str, evidence: list[dict[str, Any]], *, project_id: str = "",
            actions: Iterable[str] = (), sort: str = "", owner: str = "", draft: Optional[dict[str, Any]] = None) -> None:
        items.append({"key": key, "section": section, "section_label": SECTION_LABELS[section], "title": title, "why": why,
                      "project_id": project_id, "project_name": m.pname(project_id) if project_id else "",
                      "owner_email": owner, "owner_name": m.name(owner) if owner else "",
                      "evidence": evidence, "actions": list(actions), "draft": draft, "_sort": (SECTION_ORDER.index(section), sort or "9999", title)})

    # 1) 내 결정: 승인 대기 · 팀장 개입 병목 · 조율 제안이 온 지원 · 정정 요청
    for pid, p in m.projects.items():
        ap = p.get("approvals") or {}
        if ap.get("waiting") and viewer.can("approve_gates"):
            lc = p.get("last_change") or {}
            add("decision", f"gate:{pid}", f"{p['project_name']} {ap.get('label') or '승인 대기'}",
                "승인하면 다음 단계가 이어집니다.",
                [_ev(f"gate:{pid}", "approval", ap.get("label") or "승인 대기", project_id=pid, project_name=p["project_name"],
                     at=lc.get("at", ""))], project_id=pid, actions=("open",), sort=lc.get("at", ""))
    for b in m.bottlenecks:
        if b.get("status") == "escalated":
            add("decision", f"bn:{b['id']}", f"{m.pname(b['project_id'])} · {b['title']}",
                f"팀장 개입으로 올라온 병목입니다 · {b.get('d_label', '')}",
                [_ev(f"bn:{b['id']}", "bottleneck", f"병목 {b.get('d_label', '')} · {b.get('counterparty') or '상대 미기재'}",
                     project_id=b["project_id"], project_name=m.pname(b["project_id"]), at=b.get("updated_at", ""))],
                project_id=b["project_id"], owner=b.get("owner_email", ""),
                actions=("collab", "confirm"), sort=b.get("reported_at", ""),
                draft=_collab_draft(m, b["project_id"], b.get("owner_email", ""), b["title"], f"bn:{b['id']}"))
    if store is not None:
        for s in m.part.run("support", lambda: store.supports(lead_account=viewer.account, open_only=True), []):
            if s["status"] == "adjusted" and (not s["project_id"] or s["project_id"] in m.projects):
                add("decision", f"support:{s['id']}", f"{m.name(s['to_email'])}님이 기한 조율을 제안했습니다",
                    f"{s['what']} · 제안 기한 {s['answer_due']}",
                    [_ev(f"support:{s['id']}", "support", s["kind_label"], project_id=s["project_id"], project_name=m.pname(s["project_id"]) if s["project_id"] else "",
                         at=s["answered_at"])], project_id=s["project_id"], actions=("support_answer",), sort=s["answered_at"])
        for c in m.part.run("corrections", lambda: store.corrections(status="requested"), []):
            pid = (c.get("snapshot") or {}).get("project_id", "")
            if pid and pid not in m.projects:
                continue  # 볼 수 없는 과제의 근거에 대한 정정은 그 과제를 볼 수 있는 팀장이 판단한다
            add("decision", f"correction:{c['id']}", f"{m.name(c['member_email'])}님의 근거 정정 요청",
                c["reason"], [_ev(c["evidence_key"], "correction", (c.get("snapshot") or {}).get("label", c["evidence_key"]),
                                  project_id=pid, project_name=m.pname(pid) if pid else "", at=c["created_at"])],
                project_id=pid, actions=("correction",), sort=c["created_at"])

    # 2) 여러 과제를 막는 공통 원인: 같은 상대(협력사 · 부서)를 기다리는 열린 병목이 두 과제 이상
    groups: dict[str, list[dict[str, Any]]] = {}
    for b in m.bottlenecks:
        cp = re.sub(r"\s+", "", (b.get("counterparty") or "")).lower()
        if cp:
            groups.setdefault(cp, []).append(b)
    shared = 0
    for cp, rows in groups.items():
        pids = sorted({r["project_id"] for r in rows})
        if len(pids) < 2:
            continue
        shared += 1
        who = rows[0].get("counterparty") or cp
        add("shared", f"shared:{cp}", f"{who} 회신 대기가 과제 {len(pids)}건을 함께 막고 있습니다",
            " · ".join(f"{m.pname(r['project_id'])} {r['title']} {r.get('d_label', '')}" for r in rows[:4]),
            [_ev(f"bn:{r['id']}", "bottleneck", f"{r['title']} · {r.get('d_label', '')}", project_id=r["project_id"],
                 project_name=m.pname(r["project_id"]), at=r.get("updated_at", "")) for r in rows[:6]],
            actions=("collab", "compare"), sort=min(r.get("reported_at", "") for r in rows),
            draft=_collab_draft(m, pids[0], rows[0].get("owner_email", ""), f"{who} 회신 일정 확인", f"shared:{cp}"))

    # 3) 마감 위험: 막힌 단계 · 이틀 안 마감 단계 · 예정일 지난 병목 · 기한 임박 협조 요청
    for s in m.stages:
        due = _kst_date(s.get("due_date") or "")
        if s["status"] == "blocked" or (s["status"] in ("active", "todo") and due and due <= soon):
            late = bool(due and due < today)
            why = "단계가 막혔습니다" if s["status"] == "blocked" else ("기한이 지났습니다" if late else "이틀 안에 마감입니다")
            add("deadline", f"stage:{s['stage_id']}", f"{m.pname(s['project_id'])} · {s['title']}",
                f"{why} · 기한 {s.get('due_date') or '미정'}",
                [_ev(f"stage:{s['stage_id']}", "stage", f"계획 단계 {s['seq']} · {_stage_status(s['status'])}", project_id=s["project_id"],
                     project_name=m.pname(s["project_id"]), at=s.get("updated_at", ""))],
                project_id=s["project_id"], owner=s.get("owner_email", ""), actions=("confirm", "schedule"), sort=s.get("due_date", ""),
                draft=_collab_draft(m, s["project_id"], s.get("owner_email", ""), s["title"], f"stage:{s['stage_id']}"))
    for b in m.bottlenecks:
        if b.get("overdue") and b.get("status") != "escalated":
            add("deadline", f"bn:{b['id']}", f"{m.pname(b['project_id'])} · {b['title']}",
                f"해소 예정일 {b.get('expected_resolve_date')}이 지났습니다 · {b.get('d_label', '')}",
                [_ev(f"bn:{b['id']}", "bottleneck", f"병목 {b.get('d_label', '')}", project_id=b["project_id"],
                     project_name=m.pname(b["project_id"]), at=b.get("updated_at", ""))],
                project_id=b["project_id"], owner=b.get("owner_email", ""), actions=("confirm",), sort=b.get("expected_resolve_date", ""))
    for c in m.collabs:
        due = _kst_date(c.get("confirmed_due") or c.get("due_date") or "")
        if c.get("status") in ("pending", "discussing") and due and due <= soon:
            add("deadline", f"collab:{c['id']}", f"{m.pname(c['project_id'])} · 협조 요청 {c['title']}",
                f"{c.get('turn_text') or c.get('status_label', '')} · 기한 {due.isoformat()}",
                [_ev(f"collab:{c['id']}", "collab", f"협조 요청 · {c.get('status_label', '')}", project_id=c["project_id"],
                     project_name=m.pname(c["project_id"]), at=c.get("updated_at", ""))],
                project_id=c["project_id"], owner=c.get("waiting_on", ""), actions=("confirm",), sort=due.isoformat())

    # 4) 자료 불충분: 판단할 근거 자체가 비어 있는 곳
    stages_by_pid: dict[str, list[dict[str, Any]]] = {}
    for s in m.stages:
        stages_by_pid.setdefault(s["project_id"], []).append(s)
    for pid, p in m.projects.items():
        if p.get("lifecycle_stage") not in ("ACTIVE", "", None):
            continue
        gaps = []
        if not (p.get("progress") or {}).get("has_plan"):
            gaps.append("합의한 계획 없음")
        rows = stages_by_pid.get(pid, [])
        no_owner = sum(1 for s in rows if s["status"] != "done" and not s.get("owner_email"))
        no_due = sum(1 for s in rows if s["status"] in ("active", "blocked") and not s.get("due_date"))
        if no_owner:
            gaps.append(f"담당 미지정 단계 {no_owner}")
        if no_due:
            gaps.append(f"기한 없는 진행 단계 {no_due}")
        if gaps:
            add("thin", f"thin:{pid}", f"{p['project_name']} 판단 근거가 부족합니다", " · ".join(gaps),
                [_ev(f"project:{pid}", "project", "과제 계획 · 담당", project_id=pid, project_name=p["project_name"])],
                project_id=pid, actions=("open",), sort="9999")
    if m.weekly and m.weekly.get("unassigned"):
        add("thin", "thin:weekly", "주간보고 담당이 없는 보고 과제가 있습니다", f"{len(m.weekly['unassigned'])}건",
            [_ev("weekly:unassigned", "weekly", "주간보고 보고 과제 · 담당")], actions=("open_weekly",))

    items.sort(key=lambda x: x.pop("_sort"))
    conflicts = schedule_conflicts(m)
    decisions = sum(1 for i in items if i["section"] == "decision")
    weekly = m.weekly or {}
    counts = {
        "decisions": {"value": decisions, "label": "내 결정",
                      "basis": "승인 대기 · 팀장 개입 병목 · 조율 제안이 온 지원 · 정정 요청. 볼 수 있는 과제만."},
        "shared": {"value": shared, "label": "공동 병목",
                   "basis": "같은 상대를 기다리는 열린 병목이 두 과제 이상인 묶음 수. 상대를 적지 않은 병목은 묶지 않는다."},
        "conflicts": {"value": len(conflicts), "label": "일정 충돌",
                      "basis": f"{m.start.isoformat()} ~ {m.end.isoformat()} 중 한 사람이 같은 날 마감 두 건 이상(합의한 계획 단계 · 수락한 협조 요청). "
                               "기한 없는 일은 세지 않는다. 과제 수만으로 과부하를 판정하지 않는다."},
        "weekly": {"value": weekly.get("submitted", 0), "total": weekly.get("total", 0), "label": "주간보고 제출",
                   "basis": "보고 과제 담당자 중 맡은 과제를 모두 낸 사람 수. 여러 번 고쳐 내도 한 사람. 제출본 내용은 읽지 않는다."},
    }
    return {"week": week.isoformat(), "period": {"start": m.start.isoformat(), "end": m.end.isoformat()}, "as_of": m.as_of,
            "last_change": m.last_change, "counts": counts, "items": items, "conflicts": conflicts,
            "sections": [{"id": s, "label": SECTION_LABELS[s], "count": sum(1 for i in items if i["section"] == s)} for s in SECTION_ORDER],
            "scope": {"projects": len(m.projects), "note": "볼 수 있는 과제만 셉니다. 개인방 · 개인 초안 · 활동 기록 · 제안 수락 성향은 쓰지 않습니다."},
            "partial": sorted(set(m.part.failed))}


def _stage_status(s: str) -> str:
    return {"todo": "대기", "active": "진행", "blocked": "막힘", "done": "완료"}.get(s, s)


def _collab_draft(m: Material, project_id: str, assignee: str, title: str, key: str) -> dict[str, Any]:
    """협조 요청 초안: 받는 사람에게는 요청 내용 · 근거 · 기한만(9.4 의 4). 보내지 않는다. 팀장이 고쳐서 협조 요청 화면으로 보낸다."""
    return {"project_id": project_id, "assignee_email": assignee or "", "assignee_name": m.name(assignee) if assignee else "",
            "title": f"{title} 지원 요청"[:120], "evidence_key": key,
            "due_date": (m.today + timedelta(days=3)).isoformat()}


def schedule_conflicts(m: Material) -> list[dict[str, Any]]:
    """한 사람 · 같은 날 마감 두 건 이상. 기간 안, 기한이 있는 일만."""
    by: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for s in m.stages:
        d = _kst_date(s.get("due_date") or "")
        em = (s.get("owner_email") or "").lower()
        if em and d and m.start <= d <= m.end and s["status"] != "done":
            by.setdefault((em, d.isoformat()), []).append({"key": f"stage:{s['stage_id']}", "title": s["title"],
                                                          "project_name": m.pname(s["project_id"])})
    for c in m.collabs:
        d = _kst_date(c.get("confirmed_due") or "")
        em = (c.get("assignee_email") or "").lower()
        if c.get("status") == "accepted" and em and d and m.start <= d <= m.end:
            by.setdefault((em, d.isoformat()), []).append({"key": f"collab:{c['id']}", "title": c["title"],
                                                          "project_name": m.pname(c["project_id"])})
    return [{"email": em, "name": m.name(em), "date": d, "items": rows} for (em, d), rows in sorted(by.items(), key=lambda x: (x[0][1], x[0][0]))
            if len(rows) >= 2]


# ---------------------------------------------------------------- 팀원별 근거(9.3) — 점수 없음
def evidence_of(m: Material, email: str, excluded: set[str]) -> list[dict[str, Any]]:
    """한 사람에게 연결된 공식 근거. 볼 수 있는 과제만. 받아들인 정정은 빼고 corrected 로 센다."""
    em = email.lower()
    since = m.today - timedelta(days=RECENT_DAYS)
    out: list[dict[str, Any]] = []

    def put(section: str, key: str, kind: str, label: str, project_id: str = "", at: str = "", status: str = "", due: str = "") -> None:
        out.append({"key": key, "section": section, "kind": kind, "label": label, "project_id": project_id,
                    "project_name": m.pname(project_id) if project_id else "", "at": at, "status": status, "due_date": due,
                    "excluded": key in excluded})

    for s in m.stages:
        if (s.get("owner_email") or "").lower() != em:
            continue
        key = f"stage:{s['stage_id']}"
        done_on = _kst_date(s.get("updated_at") or "")
        if s["status"] == "done":
            if done_on and done_on >= since:
                put("confirmed", key, "stage", f"{s['title']} 완료", s["project_id"], s.get("updated_at", ""), "done", s.get("due_date", ""))
        else:
            put("assigned", key, "stage", s["title"], s["project_id"], s.get("updated_at", ""), s["status"], s.get("due_date", ""))
    for pid, o in m.owners.items():
        if pid in m.projects and (o.get("owner_email") or "").lower() == em:
            put("assigned", f"pm:{pid}", "pm", "과제 담당(PM)", pid, o.get("owner_set_at", ""))
    for b in m.bottlenecks:
        if (b.get("owner_email") or "").lower() == em:
            put("external", f"bn:{b['id']}", "bottleneck", f"{b['title']} · {b.get('counterparty') or '상대 미기재'} 대기 {b.get('d_label', '')}",
                b["project_id"], b.get("updated_at", ""), b.get("status", ""), b.get("expected_resolve_date", ""))
    for c in m.collabs:
        assignee, requester = (c.get("assignee_email") or "").lower(), (c.get("requester_email") or "").lower()
        upd = _kst_date(c.get("updated_at") or "")
        if assignee == em and c.get("status") == "done" and upd and upd >= since:
            put("contribution", f"collab:{c['id']}", "collab", f"{c.get('requester_name') or '동료'}님 협조 요청 완료 · {c['title']}",
                c["project_id"], c.get("updated_at", ""), "done")
        elif assignee == em and c.get("status") == "accepted":
            put("assigned", f"collab:{c['id']}", "collab", f"수락한 협조 요청 · {c['title']}", c["project_id"], c.get("updated_at", ""),
                "accepted", c.get("confirmed_due") or c.get("due_date", ""))
        elif requester == em and c.get("status") in ("pending", "discussing"):
            put("external", f"collab:{c['id']}", "collab", f"보낸 협조 요청 답 대기 · {c['title']}", c["project_id"], c.get("updated_at", ""),
                c.get("status", ""), c.get("due_date", ""))
    for it in m.weekly_items:
        if em in [o.lower() for o in it.get("owners", [])]:
            put("assigned", f"weekly:{it['id']}", "weekly", f"주간보고 과제 · {it['title']}")
    return out


def _questions(card: dict[str, Any]) -> list[str]:
    """1:1 준비 질문(저장하지 않는 제안). 단정 · 평가어 없이 확인할 점과 지원만 묻는다."""
    qs: list[str] = []
    ext = card["external"]
    if ext:
        qs.append(f"「{ext[0]['label'].split(' · ')[0]}」이(가) 기다리는 회신을 앞당기려면 제가 누구에게 요청하면 됩니까?")
    late = [a for a in card["assigned"] if a.get("due_date") and a["due_date"] < card["_today"] and a.get("status") != "done"]
    if late:
        qs.append(f"「{late[0]['label']}」 기한이 지났습니다. 범위 조정 · 일정 변경 · 검토자 추가 중 어느 쪽이 도움이 됩니까?")
    if card["contribution"]:
        qs.append("다른 과제를 도운 일 중 보고서에 빠진 기여가 있습니까?")
    if card["thin"]:
        qs.append("최근 맡은 일 중 시스템에 기록되지 않은 결과나 대기 조건이 있습니까?")
    return qs[:3]


def member_cards(engine: Any, viewer: Any, week: date, *, store: Optional[LeadDeskStore] = None,
                 today: Optional[date] = None, material: Optional[Material] = None, only: str = "") -> dict[str, Any]:
    m = material or Material(engine, viewer, week, today)
    excluded = store.excluded_keys() if store is not None else {}
    supports = store.supports(lead_account=viewer.account, open_only=True) if store is not None else []
    pending_corr = store.corrections(status="requested") if store is not None else []
    weekly_people = {p["email"].lower(): p for p in ((m.weekly or {}).get("people") or [])}
    me = (viewer.email or "").lower()
    cards = []
    for em, u in sorted(m.users.items(), key=lambda x: (x[1].get("display_name") or x[0])):
        if em == me or (only and em != only.lower()):
            continue
        ev = evidence_of(m, em, excluded.get(em, set()))
        live = [e for e in ev if not e["excluded"]]
        card: dict[str, Any] = {
            "email": em, "name": m.name(em), "discipline_label": DISCIPLINE_LABELS.get(u.get("discipline") or "", ""),
            "assigned": [e for e in live if e["section"] == "assigned"],
            "confirmed": [e for e in live if e["section"] == "confirmed"],
            "external": [e for e in live if e["section"] == "external"],
            "contribution": [e for e in live if e["section"] == "contribution"],
            "support": [s for s in supports if s["member_email"] == em and (not s["project_id"] or s["project_id"] in m.projects)],
            "corrected": sum(1 for e in ev if e["excluded"]),
            "correction_pending": sum(1 for c in pending_corr if c["member_email"] == em),
            "_today": m.today.isoformat(),
        }
        wp = weekly_people.get(em)
        card["weekly"] = {"owner": bool(wp), "done": bool(wp and wp["done"]), "submitted": wp["submitted"] if wp else 0,
                          "items": wp["items"] if wp else 0}
        card["thin"] = not (card["assigned"] or card["confirmed"] or card["contribution"] or card["external"])
        card["thin_label"] = "확인할 자료 부족" if card["thin"] else ""
        card["questions"] = _questions(card)
        card.pop("_today")
        cards.append(card)
    return {"week": week.isoformat(), "as_of": m.as_of, "recent_days": RECENT_DAYS, "members": cards,
            "note": "한 사람이 맡은 결과와 당시 여건을 근거로 봅니다. 점수 · 순위 · 활동량 비교는 만들지 않습니다.",
            "partial": sorted(set(m.part.failed))}


def member_evidence(engine: Any, viewer: Any, week: date, email: str, *, store: Optional[LeadDeskStore] = None,
                    today: Optional[date] = None) -> Optional[dict[str, Any]]:
    """한 팀원의 근거 화면(개인방 없이). 정정 이력과 받아들인 정정의 근거판을 함께 준다."""
    m = Material(engine, viewer, week, today)
    em = (email or "").strip().lower()
    if em not in m.users:
        return None
    excluded = store.excluded_keys().get(em, set()) if store is not None else set()
    ev = evidence_of(m, em, excluded)
    corr = store.corrections(member_email=em) if store is not None else []
    corr = [c for c in corr if not (c.get("snapshot") or {}).get("project_id") or c["snapshot"]["project_id"] in m.projects]
    return {"email": em, "name": m.name(em), "as_of": m.as_of, "recent_days": RECENT_DAYS, "evidence": ev, "corrections": corr,
            "excluded_sources": ["개인방 대화 · 파일 · 기억", "개인 주간보고 초안", "개인 PC 활동 · 접속 시간", "Slack 개인 대화",
                                 "토큰 · 모델 사용량", "제안 수락 성향"],
            "partial": sorted(set(m.part.failed))}


def my_evidence(engine: Any, viewer: Any, week: date, *, store: Optional[LeadDeskStore] = None,
                today: Optional[date] = None) -> dict[str, Any]:
    """당사자 화면: 팀장 화면에 나에게 연결되어 보이는 근거와 정정 요청 · 판단 사유. 볼 수 있는 과제로만 거른다."""
    m = Material(engine, viewer, week, today)
    em = (viewer.email or "").lower()
    excluded = store.excluded_keys().get(em, set()) if store is not None else set()
    corr = store.corrections(member_email=em) if store is not None else []
    support = store.supports(to_email=em) if store is not None else []
    support = [{k: s[k] for k in ("id", "kind", "kind_label", "what", "evidence", "due_date", "status", "status_label", "answer_due", "created_at", "project_id")}
               | {"project_name": m.pname(s["project_id"]) if s["project_id"] else ""}
               for s in support if not s["project_id"] or s["project_id"] in m.projects]
    return {"email": em, "as_of": m.as_of, "evidence": evidence_of(m, em, excluded) if em else [], "corrections": corr,
            "support": support, "note": "팀장 화면에는 공식 배정 · 협조 요청 · 병목 · 주간보고 제출 여부만 보입니다. 개인방과 개인 초안은 보이지 않습니다."}


def find_evidence(engine: Any, viewer: Any, week: date, key: str) -> Optional[dict[str, Any]]:
    m = Material(engine, viewer, week)
    em = (viewer.email or "").lower()
    return next((e for e in evidence_of(m, em, set()) if e["key"] == key), None)


def can_decide_correction(viewer: Any, correction: dict[str, Any]) -> bool:
    pid = (correction.get("snapshot") or {}).get("project_id", "")
    return not pid or viewer.allowed(pid)


def note_decision(viewer: Any, note: dict[str, Any]) -> data_scope.Decision:
    """1:1 메모 = lead_private. 작성한 팀장만(ADR 078)."""
    subj = data_scope.Subject(account=viewer.account, role=str(getattr(viewer.ctx, "role", "")),
                              active=bool(getattr(viewer.ctx, "active", False)),
                              permissions=dict(getattr(viewer.ctx, "permissions", {}) or {}))
    return data_scope.decide(subj, data_scope.Resource("lead_private", owner=note.get("author_account", "")))
