"""Platform 4.94.0 · Engine 4.30.0 · 주간보고 ↔ 제안 · 협조 요청 · 일정의 결과 연결 (RD-AX 5.0 작업 단위 15, ADR 096).

설계 기준: 통합설계안 v1.2 15.1(목요일에는 거의 완성된 보고서) · 15.2(일정 · 협조 요청) · 18.1(목 15시 검토, 직접 제출, 금요일 취합),
AX 코파일럿 · AI 엔진 통합개발기준 4장 15행(개선안 6.3: 공식 근거 우선, 기여 구분, 그 줄만 갱신, 접수 후 제안 종료) · S07 · S17(보고 행).

근거를 더하는 세 갈래 (weekly_evidence.collect 가 부른다. 모두 연결 과제 · 볼 수 있는 과제 안에서만)
  proposal  단위 08 의 제안 사건. 본인이 한 사건은 본인 기여(검토 · 결정 · 수행 · 검증)로, 남이 본인 제안을 처리한 사건은 「제안」 기여로 적는다.
            채택은 「반영 전」이고, 반영은 변경 번호가 있을 때만 완료 근거다. 접수는 시도이지 완료가 아니다.
  collab    협조 요청. 받은 요청을 본인이 완료한 것은 수행, 보낸 요청을 상대가 완료한 것은 「요청」 기여(본인 완료 근거가 아니다).
            열려 있는 보낸 요청은 지원 요청 후보(section=support)다. 「요청 보냄」과 「상대방 작업 완료」를 섞지 않는다.
  calendar  개인 비서 일정(pa_events) 중 연결 과제의 다음 주 확정 일정 → 다음 주 계획 후보. 회의는 실적이 되지 못한다.

제출 전 점검(S17 「이대로 진행해도 돼?」): 실적 줄마다 근거를 대어 기록으로 확인되는 줄과 완료 기록이 없는 줄을 나누고,
완료 기록이 없는 줄만 다음 주 계획으로 옮기는 변경 전후를 보인다. 옮기기는 본인이 누를 때 그 줄만 바꾼다.

시범 지표(개선안 6.3 ⑤): 제출까지 걸린 시간, AI 가 쓴 줄 중 사람이 다시 쓴 줄 수, 완료 기록 없이 제출한 실적 줄 수.
개인 원문은 따로 모으지 않고 수만 남긴다. 팀장에게는 팀 합계만 보인다(개인별 점수 없음, 통합개발기준 C5).
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Optional

from .weekly_evidence import Evidence, _clean, _section, evidence_id
from .weekly_writer import DONE_WORDS, DRAFT_WORDS

PROGRESS_WORDS = ("진행", "중", "준비", "예정", "대기", "착수", "검토 중", "확인 중")
# 제안 사건 → (본인이 했을 때의 문장 꼬리 · 종류 · 기여 · 완료 근거 여부)
_MINE = {
    "take": ("검토 착수", "proposal_review", "검토", False),
    "ask": ("보완 요청(검토 의견 전달)", "proposal_review", "검토", True),
    "adopt": ("채택 결정(반영 전)", "decision", "결정", True),
    "apply": ("반영", "proposal_apply", "수행", True),
    "correct": ("반영 정정", "proposal_apply", "수행", True),
    "verify": ("검증 완료", "proposal_verify", "검증", True),
    "hold": ("보류 결정", "decision", "결정", True),
    "reject": ("반려 결정", "decision", "결정", True),
    "merge": ("다른 제안에 합침", "decision", "결정", True),
    "received": ("제안 접수(검토 전)", "proposal_sent", "제안", False),
    "resubmit": ("보완한 사본 보냄(검토 전)", "proposal_sent", "제안", False),
}
# 남이 본인 제안을 처리했을 때
_THEIRS = {
    "adopt": ("채택(반영 전)", "proposal_mine", False),
    "apply": ("반영됨", "proposal_mine_applied", True),
    "correct": ("반영 뒤 정정됨", "proposal_mine_applied", True),
    "verify": ("검증 완료", "proposal_mine_applied", True),
    "ask": ("보완 요청 받음", "proposal_mine", False),
    "hold": ("보류됨", "proposal_mine", False),
    "reject": ("반려됨", "proposal_mine", False),
}
OPEN_COLLAB = ("pending", "discussing", "accepted")


# ------------------------------------------------------------------ 근거 세 갈래
def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def proposal_evidence(engine: Any, email: str, pids: set[str], since: str, per: dict[str, Any]) -> list[Evidence]:
    """단위 08 의 제안 사건. 표가 없으면(08 이전 DB) 빈 목록. 제안 본문 · 개인방 번호는 읽지 않는다."""
    if not pids:
        return []
    try:
        acct = engine.ops.account_id(email, create=False)
    except Exception:  # noqa: BLE001
        acct = ""
    if not acct:
        return []
    try:
        with closing(sqlite3.connect(str(engine.settings.db_path), timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            if not (_has_table(conn, "proposal_events") and _has_table(conn, "proposals")):
                return []
            marks = ",".join("?" * len(pids))
            rows = [dict(r) for r in conn.execute(
                "SELECT e.id, e.proposal_id, e.project_id, e.at, e.actor, e.actor_name, e.action, e.to_status, e.change_id, "
                "p.seq, p.title, p.proposer, p.contributors_json FROM proposal_events e JOIN proposals p ON p.id = e.proposal_id "
                f"WHERE e.project_id IN ({marks}) AND e.at >= ? AND e.at <= ? ORDER BY e.id",
                (*sorted(pids), since, per["end"]))]
    except sqlite3.Error:
        return []
    last: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in rows:
        try:
            contrib = {c.get("account") for c in json.loads(r.get("contributors_json") or "[]") if isinstance(c, dict)}
        except ValueError:
            contrib = set()
        mine_prop = acct == r["proposer"] or acct in contrib
        if r["actor"] == acct and r["action"] in _MINE:
            last[(r["proposal_id"], r["action"], "me")] = r
        elif mine_prop and r["actor"] != acct and r["action"] in _THEIRS:
            last[(r["proposal_id"], r["action"], "them")] = r
    out: list[Evidence] = []
    for (pid_, action, who), r in sorted(last.items(), key=lambda kv: kv[1]["id"]):
        no = f"PRP-{r['seq']}"
        change = f" · 변경 #{r['change_id']}" if r.get("change_id") else ""
        if who == "me":
            tail, kind, contribution, done = _MINE[action]
            if action in ("apply", "correct") and not r.get("change_id"):
                done = False   # 변경 번호가 없으면 반영 완료로 쓰지 않는다(ADR 089)
            text = f"{no} 「{r['title']}」 {tail}{change}"
        else:
            tail, kind, done = _THEIRS[action]
            contribution = "제안"
            by = _clean(r.get("actor_name") or "")
            text = f"내 제안 {no} 「{r['title']}」 {tail}" + (f"({by}{change})" if by or change else "")
        at = r["at"]
        out.append(Evidence(evidence_id("proposal", str(r["id"]), action + who), "proposal", kind, _section(per, at), _clean(text),
                            r["project_id"], r["proposal_id"], at, can_back_done=done, contribution=contribution))
    return out


def _done_at(c: dict[str, Any]) -> str:
    for r in reversed(c.get("responses") or []):
        if r.get("action") == "done":
            return r.get("created_at") or ""
    return c.get("updated_at") or ""


def collab_evidence(engine: Any, email: str, pids: set[str], since: str, per: dict[str, Any]) -> list[Evidence]:
    """협조 요청. 본인이 받은 요청의 완료는 수행, 보낸 요청의 상대 완료는 「요청」(완료 근거 아님), 열린 보낸 요청은 지원 요청 후보."""
    store = getattr(engine, "collab", None)
    if store is None or not pids:
        return []
    em = email.strip().lower()
    try:
        rows = store.list_collabs(involving_email=em, include_closed=True, limit=100)
    except Exception:  # noqa: BLE001
        return []
    out: list[Evidence] = []
    for c in rows:
        if c.get("project_id") not in pids:
            continue
        mine_in = (c.get("assignee_email") or "").lower() == em
        mine_out = (c.get("requester_email") or "").lower() == em
        title, status = _clean(c.get("title") or ""), c.get("status") or ""
        if status == "done":
            at = _done_at(c)
            if not (since <= at <= per["end"]):
                continue
            if mine_in:
                out.append(Evidence(evidence_id("collab", c["id"], "done"), "collab", "collab_done", _section(per, at),
                                    _clean(f"맡은 협조 완료: {title} (맡긴 사람 {c.get('requester_name') or '동료'})"),
                                    c["project_id"], c["id"], at, can_back_done=True, contribution="수행"))
            elif mine_out:
                out.append(Evidence(evidence_id("collab", c["id"], "done_by"), "collab", "collab_done_by_other", _section(per, at),
                                    _clean(f"요청한 협조 완료: {title} (처리: {c.get('assignee_name') or '받는 사람'})"),
                                    c["project_id"], c["id"], at, contribution="요청"))
            continue
        if status not in OPEN_COLLAB:
            continue
        due = c.get("confirmed_due") or c.get("due_date") or ""
        if mine_out:
            state = c.get("turn_text") or c.get("status_label") or ""
            out.append(Evidence(evidence_id("collab", c["id"], "open" + status + due), "collab", "support_open", "support",
                                _clean(f"지원 요청: {title} · {state}" if state else f"지원 요청: {title}"),
                                c["project_id"], c["id"], c.get("updated_at") or "", due, contribution="요청"))
        elif mine_in and status == "accepted" and due:
            if per["next_start"] <= due <= per["next_end"]:
                section = "next_week"
            elif per["monday"] <= due < per["next_start"]:
                section = "carry_over"
            else:
                continue
            out.append(Evidence(evidence_id("collab", c["id"], "due" + due), "collab", "collab_due", section,
                                _clean(f"{due} 맡은 협조 기한: {title} (맡긴 사람 {c.get('requester_name') or '동료'})"),
                                c["project_id"], c["id"], due_date=due, contribution="수행"))
    return out


def calendar_evidence(engine: Any, email: str, pids: set[str], per: dict[str, Any]) -> list[Evidence]:
    """다음 주 확정 일정(개인 비서 일정). 주인이거나 참석자인 연결 과제 일정만. 실적이 아니라 계획 후보다."""
    store = getattr(engine, "assistant", None)
    if store is None or not pids:
        return []
    try:
        end = (date.fromisoformat(per["next_end"]) + timedelta(days=1)).isoformat()
        rows = store.events_between(per["next_start"], end, email=email)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for e in rows:
        if e.get("project_id") not in pids:
            continue
        out.append(Evidence(evidence_id("calendar", e["id"], e["date"] + e.get("start", "")), "calendar", "meeting", "next_week",
                            _clean(f"{e['date']} {e.get('start', '')} {e['title']}"), e["project_id"], e["id"],
                            due_date=e["date"], scope="mine", contribution="참석"))
    return out


def link_evidence(engine: Any, email: str, pids: set[str], since: str, per: dict[str, Any]) -> list[Evidence]:
    return (proposal_evidence(engine, email, pids, since, per) + collab_evidence(engine, email, pids, since, per)
            + calendar_evidence(engine, email, pids, per))


# ------------------------------------------------------------------ 제출 전 점검 (S17)
def bullet_lines(text: str) -> list[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip().lstrip("-•·* ").strip()]


def _core(line: str) -> str:
    return line.strip().lstrip("-•·* ").strip()


_WORD = re.compile(r"[0-9A-Za-z가-힣]{2,}")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text or ""))


def _match(line: str, evidence: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """사람이 적은 줄에 근거 ID 가 없을 때: 낱말이 두 개 이상 겹치는 근거."""
    w = _words(_core(line))
    out = []
    for e in evidence:
        if e.get("source") == "baseline" or e.get("section") in ("next_week", "support"):
            continue
        if len(w & _words(e.get("text", ""))) >= 2:
            out.append(e)
    return out


def classify(result: str, lines: dict[str, Any], evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """실적 줄마다 backed(완료 기록으로 확인) · unbacked(완료라 썼는데 완료 기록 없음) · progress(진행 중이라 적음) · unmatched(기록을 못 찾음)."""
    by_id = {e["id"]: e for e in evidence}
    ai = {r.get("text", ""): r for r in (lines or {}).get("results", []) if isinstance(r, dict)}
    rows = []
    for ln in bullet_lines(result):
        core = _core(ln)
        r = ai.get(core)
        cited = [by_id[x] for x in (r or {}).get("evidence_ids", []) if x in by_id] if r else []
        if not cited:
            cited = _match(ln, evidence)
        claims_done = any(w in core for w in DONE_WORDS) or (r or {}).get("state") == "done"
        done_ok = [e for e in cited if e.get("can_back_done") and not (any(w in e.get("text", "") for w in DRAFT_WORDS)
                                                                     and not any(w in core for w in DRAFT_WORDS))]
        if done_ok:
            state = "backed"
        elif claims_done:
            state = "unbacked"      # 완료라고 썼는데 완료 기록이 없다(과장 후보)
        elif any(w in core for w in PROGRESS_WORDS):
            state = "progress"
        else:
            state = "unmatched"     # 완료라고 쓰지 않았고 기록도 못 찾았다. 그대로 둔다
        rows.append({"line": ln, "state": state, "evidence": [{"id": e["id"], "kind": e["kind"], "text": e["text"],
                                                               "contribution": e.get("contribution", "")} for e in cited[:3]]})
    return rows


def as_plan(line: str) -> str:
    core = _core(line)
    for w in DONE_WORDS:
        core = core.replace(w, "")
    core = " ".join(core.split()).rstrip(" ·,.")
    return f"- {core} 결과 확인 예정" if core else ""


def _short(rows: list[dict[str, Any]], n: int = 2) -> str:
    parts = [_core(r["line"])[:24] for r in rows[:n]]
    more = f" 외 {len(rows) - n}줄" if len(rows) > n else ""
    return "「" + "」 · 「".join(parts) + "」" + more


def stale_support(text: str, closed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """초안에 남은, 이미 끝난 보낸 협조 요청. 자동으로 지우지 않고 빼기를 제안한다."""
    out = []
    for c in closed:
        title = (c.get("title") or "").strip()
        if len(title) >= 4 and title in (text or ""):
            out.append({"id": c["id"], "title": title, "status": c.get("status_label") or c.get("status", ""),
                        "text": f"「{title}」 요청은 {c.get('status_label') or '종료'} 상태입니다. 초안에서 뺄지 확인해 주세요."})
    return out


class WeeklyLinks:
    """제출 전 점검 · 그 줄만 옮기기 · 시범 지표. 규칙은 이 파일에, 주소는 api_server 에 있다."""

    def __init__(self, engine: Any):
        self.engine = engine
        self._lock = threading.RLock()
        self._db = Path(engine.settings.db_path)
        from .work_calendar import KST

        self.clock = lambda: datetime.now(KST)  # 시험에서 바꾼다
        with closing(sqlite3.connect(str(self._db), timeout=5)) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS weekly_pilot_metrics(
                week TEXT NOT NULL, email TEXT NOT NULL, item_id TEXT NOT NULL,
                first_seen_at TEXT NOT NULL DEFAULT '', submitted_at TEXT NOT NULL DEFAULT '', seconds INTEGER NOT NULL DEFAULT -1,
                ai_lines INTEGER NOT NULL DEFAULT 0, rewritten INTEGER NOT NULL DEFAULT 0,
                overclaims INTEGER NOT NULL DEFAULT 0, moved INTEGER NOT NULL DEFAULT 0, via TEXT NOT NULL DEFAULT '',
                PRIMARY KEY(week, email, item_id))""")

    @property
    def store(self) -> Any:
        return self.engine.weekly

    def _exec(self, sql: str, args: tuple[Any, ...]) -> None:
        with self._lock, closing(sqlite3.connect(str(self._db), timeout=5)) as conn, conn:
            conn.execute(sql, args)

    def _rows(self, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        with closing(sqlite3.connect(str(self._db), timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(r) for r in conn.execute(sql, args)]

    # ------------------------------------------------------------ 근거와 점검
    def _item_bundle(self, email: str, week: date, item_id: str, now: Optional[datetime]) -> dict[str, Any]:
        from .weekly_evidence import collect

        bundle = collect(self.engine, email, week, now or self.clock())
        return next((i for i in bundle["items"] if i["item_id"] == item_id), {"evidence": []})

    def _closed_requests(self, email: str, pids: set[str]) -> list[dict[str, Any]]:
        return [c for c in self.sent_requests(email) if c.get("project_id") in pids and c.get("status") not in OPEN_COLLAB]

    def sent_requests(self, email: str) -> list[dict[str, Any]]:
        """본인이 보낸 협조 요청(열림 · 끝남). 초안 화면이 한 번 읽어 과제마다 나눠 쓴다."""
        store = getattr(self.engine, "collab", None)
        if store is None:
            return []
        try:
            return store.list_collabs(requester_email=email, include_closed=True, limit=100)
        except Exception:  # noqa: BLE001
            return []

    def support_view(self, email: str, item_id: str, draft_text: str, sent: list[dict[str, Any]]) -> dict[str, Any]:
        """초안 화면용(근거 묶음을 다시 만들지 않는다): 이 과제의 열린 보낸 협조 요청과, 초안에 남은 이미 끝난 요청."""
        pids = set(self.store.projects_of(item_id))
        rows = [c for c in sent if c.get("project_id") in pids and self._can_see(email, c.get("project_id", ""))]
        open_ = [{"id": c["id"], "title": c.get("title", ""), "state": c.get("turn_text") or c.get("status_label", ""),
                  "due": c.get("confirmed_due") or c.get("due_date", "")} for c in rows if c.get("status") in OPEN_COLLAB]
        return {"support": open_[:5], "stale_support": stale_support(draft_text, [c for c in rows if c.get("status") not in OPEN_COLLAB])}

    def _can_see(self, email: str, pid: str) -> bool:
        from .weekly_evidence import _visible

        return _visible(self.engine, self.engine.ops.get_user(email), pid)

    def check(self, email: str, week: date, item_id: str, *, now: Optional[datetime] = None) -> dict[str, Any]:
        """「이대로 진행해도 돼?」(S17 보고 행): 본인 기여 · 시험 기록 · 제출 상태를 근거로 답하고, 바꿀 줄만 변경 전후로 보인다."""
        em = (email or "").strip().lower()
        if item_id not in {i["id"] for i in self.store.items_for(em)}:
            raise ValueError("맡지 않은 보고 과제입니다.")
        d = self.store.personal_draft(week, em, item_id) or {}
        entry = next((e for e in self.store.entries(week, email=em) if e["item_id"] == item_id), None)
        item = self._item_bundle(em, week, item_id, now)
        evs = item.get("evidence", [])
        support = [{"id": e["ref"], "text": e["text"], "due": e.get("due_date", "")} for e in evs if e["section"] == "support"]
        base = {"item_id": item_id, "evidence": ["본인 기여", "시료 · 시험 기록", "제출 상태"], "support": support}
        if self.store.is_locked(week):
            return {**base, "state": "locked", "answer": "이번 주 보고는 팀장이 확정했습니다. 새 기록은 다음 보고로 넘어갑니다.", "rows": []}
        if entry and (not d or (d.get("result", "").strip(), d.get("plan", "").strip()) == (entry["result"], entry["plan"])):
            return {**base, "state": "submitted", "rows": [],
                    "answer": "이미 제출했습니다. 제출 뒤 생긴 기록은 차이로만 보이고, 다시 낼지는 직접 정합니다."}
        result, plan = d.get("result", ""), d.get("plan", "")
        rows = classify(result, d.get("lines") or {}, evs)
        pids = {p["id"] for p in item.get("projects", [])}
        stale = stale_support(result + "\n" + plan, [c for c in self._closed_requests(em, pids) if self._can_see(em, c["project_id"])])
        backed = [r for r in rows if r["state"] == "backed"]
        unbacked = [r for r in rows if r["state"] == "unbacked"]
        if not rows:
            answer = "적은 실적이 없습니다. 근거를 보고 직접 적거나 초안을 먼저 만들어 주세요."
        elif unbacked:
            head = f"{_short(backed)}는 기록으로 확인되고, " if backed else ""
            answer = f"{head}{_short(unbacked)}는 아직 완료 기록이 없습니다. 실적과 다음 주 계획으로 나눠 드릴까요?"
        else:
            loose = [r for r in rows if r["state"] == "unmatched"]
            answer = (f"실적 {len(rows) - len(loose)}줄은 본인 기록으로 확인됩니다." if len(loose) < len(rows) else "")
            if loose:
                answer += f" {_short(loose)}는 기록에서 찾지 못해 그대로 둡니다."
            if support:
                answer += f" 지원 요청 {len(support)}건은 회신 대기입니다."
            answer = answer.strip()
        preview = None
        if unbacked:
            moved = [r["line"] for r in unbacked]
            keep = [ln for ln in bullet_lines(result) if ln not in moved]
            add = [p for p in (as_plan(m) for m in moved) if p and p not in bullet_lines(plan)]
            preview = {"lines": moved, "result_before": result, "result_after": "\n".join(keep),
                       "plan_before": plan, "plan_after": "\n".join([*bullet_lines(plan), *add]),
                       "version": d.get("version", 0), "button": "이 두 줄만 비교"}
        return {**base, "state": "needs_split" if unbacked else "ok", "answer": answer, "rows": rows,
                "preview": preview, "stale_support": stale}

    def split(self, email: str, week: date, item_id: str, lines: list[str], version: Optional[int], *,
              now: Optional[datetime] = None) -> dict[str, Any]:
        """본인이 고른 완료 기록 없는 줄만 실적에서 빼 다음 주 계획으로 옮긴다. 다른 줄 · 다른 과제는 그대로."""
        got = self.check(email, week, item_id, now=now)
        pv = got.get("preview")
        allowed = set((pv or {}).get("lines") or [])
        want = [ln for ln in lines if ln in allowed]
        if not want:
            raise ValueError("옮길 줄이 없습니다. 초안이 바뀌었으면 다시 확인해 주세요.")
        em = email.strip().lower()
        d = self.store.personal_draft(week, em, item_id) or {}
        keep = [ln for ln in bullet_lines(d.get("result", "")) if ln not in want]
        plan = bullet_lines(d.get("plan", ""))
        plan += [p for p in (as_plan(m) for m in want) if p and p not in plan]
        saved = self.store.save_draft(week, em, item_id, result="\n".join(keep), plan="\n".join(plan),
                                      base_version=version, via="user:split")
        self._exec("INSERT INTO weekly_pilot_metrics(week, email, item_id, moved) VALUES (?,?,?,?) "
                   "ON CONFLICT(week, email, item_id) DO UPDATE SET moved = moved + excluded.moved",
                   (week.isoformat(), em, item_id, len(want)))
        return saved

    # ------------------------------------------------------------ 시범 지표
    def seen(self, email: str, week: date, drafts: dict[str, dict[str, Any]], at: str) -> None:
        """초안을 처음 연 시각(과제별). 이미 있으면 그대로 둔다."""
        em = email.strip().lower()
        rows = [(week.isoformat(), em, iid, at) for iid, d in drafts.items() if d.get("result") or d.get("plan")]
        if not rows:
            return
        with self._lock, closing(sqlite3.connect(str(self._db), timeout=5)) as conn, conn:
            conn.executemany("INSERT INTO weekly_pilot_metrics(week, email, item_id, first_seen_at) VALUES (?,?,?,?) "
                             "ON CONFLICT(week, email, item_id) DO UPDATE SET first_seen_at = CASE WHEN first_seen_at='' "
                             "THEN excluded.first_seen_at ELSE first_seen_at END", rows)

    def record_submit(self, email: str, week: date, drafts: dict[str, dict[str, Any]], *, via: str,
                      now: Optional[datetime] = None) -> None:
        """제출 한 번의 수만 남긴다: 걸린 시간, AI 줄 중 다시 쓴 줄, 완료 기록 없이 낸 실적 줄. 문장은 남기지 않는다.
        drafts 에는 이번에 실제로 바뀐 과제만 넘긴다(같은 값을 다시 누르면 지표를 바꾸지 않는다)."""
        if not drafts:
            return
        from .weekly_evidence import collect

        em = email.strip().lower()
        moment = now or self.clock()
        at = moment.astimezone(timezone.utc).isoformat(timespec="seconds")
        bundle = {i["item_id"]: i for i in collect(self.engine, em, week, moment)["items"]}
        old = {r["item_id"]: r for r in self._rows("SELECT * FROM weekly_pilot_metrics WHERE week=? AND email=?",
                                                    (week.isoformat(), em))}
        for iid, d in drafts.items():
            ln = d.get("lines") or {}
            ai = [r.get("text", "") for key in ("results", "plans") for r in ln.get(key, []) if isinstance(r, dict)]
            ai = [t for t in ai if t]   # AI 가 쓴 줄만 lines 에 남는다(사람이 고쳐도 원래 줄은 그대로)
            sent = {_core(x) for x in bullet_lines(d.get("result", "")) + bullet_lines(d.get("plan", ""))}
            rewritten = sum(1 for t in ai if t not in sent)
            over = sum(1 for r in classify(d.get("result", ""), ln, bundle.get(iid, {}).get("evidence", [])) if r["state"] == "unbacked")
            start = (old.get(iid) or {}).get("first_seen_at") or d.get("created_at") or ""
            try:
                secs = max(0, int((moment.astimezone(timezone.utc) - datetime.fromisoformat(start)).total_seconds())) if start else -1
            except ValueError:
                secs = -1
            self._exec("INSERT INTO weekly_pilot_metrics(week, email, item_id, first_seen_at, submitted_at, seconds, ai_lines, "
                       "rewritten, overclaims, via) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(week, email, item_id) DO UPDATE SET "
                       "submitted_at=excluded.submitted_at, seconds=excluded.seconds, ai_lines=excluded.ai_lines, "
                       "rewritten=excluded.rewritten, overclaims=excluded.overclaims, via=excluded.via",
                       (week.isoformat(), em, iid, start, at, secs, len(ai), rewritten, over, via[:20]))

    def mine(self, email: str, week: date) -> dict[str, Any]:
        rows = self._rows("SELECT * FROM weekly_pilot_metrics WHERE week=? AND email=? AND submitted_at<>''",
                          (week.isoformat(), email.strip().lower()))
        return _summary(rows, people=False)

    def team(self, week: date) -> dict[str, Any]:
        """팀 합계만. 이름 · 계정 · 과제별 값은 넣지 않는다(개인별 점수 없음)."""
        rows = self._rows("SELECT * FROM weekly_pilot_metrics WHERE week=? AND submitted_at<>''", (week.isoformat(),))
        return _summary(rows, people=True)


def _summary(rows: list[dict[str, Any]], *, people: bool) -> dict[str, Any]:
    secs = [r["seconds"] for r in rows if r["seconds"] >= 0]
    out = {"items": len(rows), "median_minutes": round(median(secs) / 60, 1) if secs else None,
           "ai_lines": sum(r["ai_lines"] for r in rows), "rewritten": sum(r["rewritten"] for r in rows),
           "overclaims": sum(r["overclaims"] for r in rows), "moved": sum(r["moved"] for r in rows)}
    if people:
        out["people"] = len({r["email"] for r in rows})
    return out
