"""Platform 4.91.0 · 기존 과제의 반영 위치 · 승인 · 결과 회신 (RD-AX 5.0 작업 단위 08, ADR 093).

설계 기준: 통합설계안 v1.2 5.1(기존 과제에 연결 3 · 6 · 7단계) · 5.3(반영할 곳 찾기) · 5.5(의견이 실제 변경이 되는 조건) ·
13.1(proposal · change · handoff) · 13.2(/api/projects/{id}/proposals) · 13.4(검토 제안 결정의 동기화) · 17장(반영 위치 적합성 · 업무 연결 완주),
AX 코파일럿 · AI 엔진 통합개발기준 2.2 9단계(결과 회수: 반영 직전 판 재확인, 접수 · 생성 · 사용 · 검증 · 정정 구분) · 2.7(학습 신호표) · S06.

- 제안(proposal)은 팀 업무 자료다. 과제 권한이 있는 사람이 「검토할 제안」에서 본다. 제안자의 개인방 번호는 여기에 없다.
  원래 방과 공용 번호의 대응은 제안자만 보는 전달 기록(handoff, 단위 07)에 있고, 회신은 제안자 계정의 회신함(me_proposal_returns)에 쌓인다.
  그래서 팀 화면에서 개인방으로 거슬러 가는 길이 없다.
- 상태: 접수 → 검토 중 → (보완 요청 ↔ 검토 중) → 채택 → 반영 → 검증 완료, 그리고 보류 · 반려 · 철회 · 합침.
  상태 전환은 결정 번호(decision_no)가 맞을 때 한 번만 된다. 늦게 누른 단추에는 누가 언제 무엇을 했는지와 지금 상태를 돌려준다.
- 「반영」은 실제 값이 바뀐 변경 번호(change_log 번호)가 있어야 된다. 두 길만 있다.
  · 기준판 작업안 항목의 칸: 반영 직전에 그 칸의 지금 값을 다시 읽어, 제안할 때 본 값과 같으면 바꾸고 변경 번호를 남긴다.
    다르면 바꾸지 않고 「제안할 때 값 · 지금 팀 값 · 제안 값」 세 값을 돌려준다(6.1 · 6.2). 승인판이면 쓰지 않는다.
  · 전용 수정 기능이 없는 대상: 담당자가 원래 도구에서 고친 뒤 그 변경 번호를 붙인다. 같은 과제 · 채택 뒤의 변경이어야 한다.
  초안을 만든 것 · 담당자가 읽은 것 · 채택한 것만으로는 반영으로 치지 않는다.
- 결과 회수 단계: 접수(received) · 생성(채택, 변경안 준비) · 사용(반영, 변경 번호) · 검증(확인 항목과 책임자) · 정정(반영 뒤 고친 변경).
  보완 요청 · 보류 · 반려 · 합침도 사유와 함께 회신한다. 회신 문장에는 과제 · 제안 번호 · 변경 번호 · 판 · 바뀐 값 · 결정자 · 시각을 넣어 그대로 인용할 수 있다.
  제안자가 지금 과제를 볼 수 없으면 상태와 결론만 보이고 과제 상세(바뀐 값 · 변경 번호)는 가린다.
- 학습 신호(통합개발기준 2.7): 사건마다 신호를 하나 붙인다. 접수는 시도이지 완료가 아니고, 일부 채택은 그 부분만, 도구로 검증한 반영은 그 판 · 조건에서만
  유효하다. 통계에는 계정 키 · 과제 · 사건 종류 · 단계 · 시간 간격만 남기고 본문은 남기지 않는다.
"""
from __future__ import annotations

import json
import re
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from . import change_log
from .db_utils import connect, retry_locked

STATUSES = ("received", "reviewing", "needs_info", "adopted", "applied", "verified", "held", "rejected", "withdrawn", "merged")
STATUS_LABEL = {"received": "접수", "reviewing": "검토 중", "needs_info": "보완 요청", "adopted": "채택", "applied": "반영",
                "verified": "검증 완료", "held": "보류", "rejected": "반려", "withdrawn": "철회", "merged": "다른 제안에 합침"}
OPEN = ("received", "reviewing", "needs_info", "adopted")
CLOSED = ("verified", "rejected", "withdrawn", "merged")

# 결과 회수 단계(통합개발기준 2.2 9단계). 단계가 아닌 결정(보완 요청 · 보류 · 반려 · 합침)은 decision
STAGES = {"received": "접수", "created": "생성", "used": "사용", "verified": "검증", "corrected": "정정", "decision": "결정"}

# 행동 → (허용되는 현재 상태, 다음 상태, 필요한 권한, 결과 단계). 권한 "proposer" 는 제안자 본인
ACTIONS: dict[str, tuple[tuple[str, ...], str, str, str]] = {
    "take":     (("received",), "reviewing", "edit_project_plans", "decision"),
    "ask":      (("reviewing",), "needs_info", "edit_project_plans", "decision"),
    "resubmit": (("needs_info",), "reviewing", "proposer", "received"),
    "adopt":    (("reviewing",), "adopted", "approve_gates", "created"),
    "apply":    (("adopted",), "applied", "edit_project_plans", "used"),
    "verify":   (("applied",), "verified", "approve_gates", "verified"),
    "correct":  (("applied", "verified"), "applied", "edit_project_plans", "corrected"),
    "hold":     (("received", "reviewing", "needs_info", "adopted"), "held", "edit_project_plans", "decision"),
    "reopen":   (("held",), "reviewing", "edit_project_plans", "decision"),
    "reject":   (("received", "reviewing", "needs_info", "adopted"), "rejected", "approve_gates", "decision"),
    "withdraw": (("received", "reviewing", "needs_info", "held"), "withdrawn", "proposer", "decision"),
    "merge":    (("received", "reviewing", "needs_info"), "merged", "edit_project_plans", "decision"),
}
ACTION_LABEL = {"take": "검토 맡기", "ask": "보완 요청", "resubmit": "보완한 사본 보내기", "adopt": "채택", "apply": "반영",
                "verify": "검증 완료", "correct": "정정", "hold": "보류", "reopen": "다시 검토", "reject": "반려", "withdraw": "철회",
                "merge": "다른 제안에 합치기"}

# 학습 신호(통합개발기준 2.7): 사건 → (신호, 뜻, 금지하는 해석)
SIGNALS: dict[str, tuple[str, str, str]] = {
    "view": ("exposure", "노출과 관심", "정답 판정"),
    "received": ("attempt", "시도", "완료 판정"),
    "partial": ("partial_use", "그 부분 활용", "나머지 부분 · 수치까지 정답 처리"),
    "adopt": ("direction_agreed", "방향 동의, 검증 전", "반영 · 검증 완료"),
    "apply_tool": ("valid_in_version", "그 판 · 조건에서 유효", "조건이 달라도 재사용"),
    "apply_link": ("applied_elsewhere", "원래 도구에서 반영", "이 시스템이 값을 검증함"),
    "verify": ("verified", "지정한 확인 항목 통과", "다른 판 · 조건의 합격"),
    "correct": ("recheck_needed", "근거 · 조건 재확인 필요", "정정 값을 공식 기준으로 학습"),
    "later": ("timing", "시점 조정", "해당 업무 영구 제외"),
    "reject": ("declined", "이 제안을 받지 않음", "제안자 · 주제 전체의 거절"),
    "link_failure": ("no_signal", "연결 장애 · 판단 불가", "거절로 학습"),
}
LATER_WORDS = ("나중", "다음 주", "다음주", "금요일", "이번엔 말고", "이번 주는", "미뤄")

MAX_TITLE = 80
MAX_TEXT = 2000
MAX_REASON = 500
MAX_PLACEMENTS = 3
NOT_FOUND = "찾을 수 없거나 볼 수 없는 제안입니다."

_REF = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{1,3}[0-9]{1,4}[A-Za-z]?)(?![A-Za-z0-9])")
_REQ = re.compile(r"(?<![A-Za-z0-9])((?:REQ|RQ|R)-?[0-9]{1,4})(?![0-9])", re.I)

# 5.3 표: 선택 자료에 든 정보 → 우선 열어 줄 위치. (낱말, 위치 종류, 위치 이름, 만들 결과, 자동 처리하지 않을 것)
TOPICS: tuple[tuple[tuple[str, ...], str, str, str, str], ...] = (
    (("가설", "목표", "근거가 약", "너무 넓"), "overview", "개요 · 근거의 가설 문단", "기존 문구와 검증 가능한 대안 비교", "승인한 성과 목표 교체"),
    (("일정", "마일스톤", "하루 더", "이틀 더", "연기", "기한"), "plan", "과제 계획과 해당 마일스톤", "일정 변경 전후 · 연쇄 영향 · 참석자", "회의 통지와 마감 변경"),
    (("시험", "재부팅", "재현", "리셋", "측정"), "test", "해당 빌드와 시험 기록 · 미해결 병목", "재현 조건 · 기대값 · 관찰값을 담은 검토안", "원인 확정과 책임 판단"),
    (("대체품", "대체", "부품", "센서", "BOM", "단종"), "part", "BOM 행 · 회로 요구 · 구매 견적", "사양 차이 · 미확인 항목 · 대체 검토", "승인 부품 대체 또는 발주"),
    (("단가", "견적", "비용", "금액"), "cost", "견적 · 구매", "금액 전후와 근거", "발주 · 결재"),
)


class ProposalError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "", extra: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.status, self.code, self.extra = status, code, extra or {}

    def detail(self) -> dict[str, Any]:
        return {"code": self.code or "proposal_error", "message": str(self), **self.extra}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _para(value: Any, limit: int) -> str:
    """줄바꿈은 살리고 앞뒤 빈칸만 정리한 본문."""
    lines = [" ".join(x.split()) for x in str(value or "").replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip()[:limit]


def _rowdict(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: row[i] for i, d in enumerate(cur.description)}


def _key(text: str) -> str:
    """항목 참조명 정규화(대소문자 · 빈칸 무시). 기준판 item_key 와 같은 규칙이다."""
    return re.sub(r"\s+", "", str(text or "")).upper()


def signal_of(kind: str, *, reason: str = "", parts: int = 0, total: int = 0) -> dict[str, str]:
    """사건 하나의 학습 신호. 본문 없이 코드 · 뜻 · 금지하는 해석만."""
    key = kind
    if kind == "adopt" and total and 0 < parts < total:
        key = "partial"
    elif kind == "hold" and any(w in reason for w in LATER_WORDS):
        key = "later"
    elif kind in ("take", "ask", "resubmit", "reopen", "withdraw", "merge", "hold"):
        return {"signal": "", "meaning": "", "not": ""}
    code, meaning, forbidden = SIGNALS.get(key, ("", "", ""))
    return {"signal": code, "meaning": meaning, "not": forbidden}


_DDL = (
    """CREATE TABLE IF NOT EXISTS proposals(
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, seq INTEGER NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL,
        proposer TEXT NOT NULL, proposer_name TEXT NOT NULL DEFAULT '', target_json TEXT NOT NULL DEFAULT '{}',
        related_json TEXT NOT NULL DEFAULT '[]', base_json TEXT NOT NULL DEFAULT '{}', changes_json TEXT NOT NULL DEFAULT '[]',
        current_text TEXT NOT NULL DEFAULT '', proposed_text TEXT NOT NULL DEFAULT '', basis TEXT NOT NULL DEFAULT '',
        success TEXT NOT NULL DEFAULT '', copies_json TEXT NOT NULL DEFAULT '[]', contributors_json TEXT NOT NULL DEFAULT '[]',
        reviewer TEXT NOT NULL DEFAULT '', reviewer_name TEXT NOT NULL DEFAULT '', decision_no INTEGER NOT NULL DEFAULT 1,
        decided_by TEXT NOT NULL DEFAULT '', decided_at TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
        recheck TEXT NOT NULL DEFAULT '', question TEXT NOT NULL DEFAULT '', adopted_json TEXT NOT NULL DEFAULT '[]',
        adopted_at TEXT NOT NULL DEFAULT '', adopted_mark INTEGER NOT NULL DEFAULT 0, change_json TEXT NOT NULL DEFAULT '{}', checks_json TEXT NOT NULL DEFAULT '[]',
        merged_into TEXT NOT NULL DEFAULT '', request_key TEXT NOT NULL DEFAULT '', body_hash TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE(project_id, seq))""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_proposals_request ON proposals(request_key) WHERE request_key <> ''",
    "CREATE INDEX IF NOT EXISTS idx_proposals_project ON proposals(project_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_proposals_proposer ON proposals(proposer)",
    """CREATE TABLE IF NOT EXISTS proposal_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, proposal_id TEXT NOT NULL, project_id TEXT NOT NULL, at TEXT NOT NULL,
        actor TEXT NOT NULL DEFAULT '', actor_name TEXT NOT NULL DEFAULT '', action TEXT NOT NULL, from_status TEXT NOT NULL DEFAULT '',
        to_status TEXT NOT NULL DEFAULT '', stage TEXT NOT NULL DEFAULT '', decision_no INTEGER NOT NULL DEFAULT 0,
        reason TEXT NOT NULL DEFAULT '', change_id INTEGER NOT NULL DEFAULT 0, cite TEXT NOT NULL DEFAULT '',
        signal TEXT NOT NULL DEFAULT '', detail_json TEXT NOT NULL DEFAULT '{}')""",
    "CREATE INDEX IF NOT EXISTS idx_proposal_events ON proposal_events(proposal_id, id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_proposal_change ON proposal_events(change_id) WHERE change_id > 0 AND action IN ('apply','correct')",
    """CREATE TABLE IF NOT EXISTS me_proposal_returns(
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, proposal_id TEXT NOT NULL, project_id TEXT NOT NULL,
        event_id INTEGER NOT NULL, stage TEXT NOT NULL, status TEXT NOT NULL, text TEXT NOT NULL DEFAULT '',
        cite TEXT NOT NULL DEFAULT '', conclusion TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, read_at TEXT NOT NULL DEFAULT '',
        UNIQUE(owner, event_id))""",
    "CREATE INDEX IF NOT EXISTS idx_me_proposal_returns ON me_proposal_returns(owner, proposal_id, id)",
)


OriginLookup = Callable[[str, str], Optional[Mapping[str, Any]]]  # (제안자 계정, 제안 번호 proposals.id) → {room_id, turn_id}


class ProposalStore:
    def __init__(self, db_path: Path, *, baselines: Any = None, bottlenecks: Any = None,
                 origin_of: Optional[OriginLookup] = None, clock: Callable[[], str] = now_iso):
        self._db = Path(db_path)
        self.baselines = baselines
        self.bottlenecks = bottlenecks
        self.origin_of = origin_of
        self._clock = clock
        # 5.0 단위 16: 접수 · 결정 뒤 부른다(project_id, proposal_id, action, actor_name). Slack 검토 DM 을 고치고 보낸다.
        # 실패해도 제안 저장은 그대로다.
        self.listeners: list[Callable[[str, str, str, str], None]] = []
        with closing(connect(self._db)) as conn, conn:
            for sql in _DDL:
                conn.execute(sql)
            change_log.ensure_schema(conn)

    # ------------------------------------------------------------ 읽기 도구
    def _conn(self) -> Any:
        conn = connect(self._db)
        conn.row_factory = _rowdict
        return conn

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return conn.execute(sql, args).fetchall()

    def _row(self, project_id: str, proposal_id: str) -> dict[str, Any]:
        rows = self._all("SELECT * FROM proposals WHERE project_id=? AND (id=? OR ('PRP-' || seq)=?)",
                         (project_id, proposal_id, str(proposal_id).upper()))
        if not rows:
            raise ProposalError(NOT_FOUND, 404, "not_found")
        return rows[0]

    @staticmethod
    def number(row: Mapping[str, Any]) -> str:
        return f"PRP-{row['seq']}"

    def _out(self, r: Mapping[str, Any], viewer: str = "", can: Optional[Callable[[str], bool]] = None) -> dict[str, Any]:
        out = {k: r[k] for k in ("id", "project_id", "title", "status", "proposer_name", "current_text", "proposed_text", "basis",
                                  "success", "reviewer_name", "decision_no", "decided_by", "decided_at", "reason", "recheck",
                                  "question", "adopted_at", "adopted_mark", "merged_into", "created_at", "updated_at")}
        out["number"] = f"PRP-{r['seq']}"
        out["status_label"] = STATUS_LABEL.get(r["status"], r["status"])
        for k in ("target", "related", "base", "changes", "copies", "contributors", "adopted", "change", "checks"):
            out[k] = json.loads(r[f"{k}_json"])
        out["source_label"] = "제안자가 제공한 발췌본"
        # 계정 번호는 내보내지 않는다. 이름과 그 사람이 낸 제안 번호만(원래 기여자 유지)
        out["contributors"] = [{"name": c.get("name", ""), "proposal": c.get("proposal", "")} for c in out["contributors"]]
        out["mine"] = bool(viewer) and viewer == r["proposer"]
        if can is not None:
            out["actions"] = self.actions_for(r, viewer, can)
        return out

    # ------------------------------------------------------------ 반영 위치 후보(5.3)
    def placements(self, project_id: str, text: str, *, board: str = "") -> dict[str, Any]:
        """최대 3개. 같은 판 안의 고유 참조명이 맞으면 첫 후보를 고른 채로 준다(auto).
        같은 참조명이 여러 보드에 있으면 보드부터 묻는다(ask=board). 문장만 비슷하면 고르지 않는다.
        이유는 판본 · 참조명 · 좌표처럼 확인 가능한 것만 쓰고 확률 수치는 쓰지 않는다. 개인방 · 다른 과제는 찾지 않는다."""
        text = _para(text, MAX_TEXT)
        refs = list(dict.fromkeys(_key(m) for m in _REF.findall(text) + _REQ.findall(text)))
        found: list[dict[str, Any]] = []
        ask = ""
        hits: list[dict[str, Any]] = []
        for b, items, state in self._boards(project_id):
            if board and b["board"] != board:
                continue
            for ref in refs:
                it = items.get(ref)
                if not it:
                    continue
                hits.append({"kind": "baseline_item", "baseline_id": b["id"], "board": b["board"], "board_rev": b["board_rev"],
                             "version": b["version"], "state": state, "item_key": it["key"], "item_title": it["title"],
                             "item_kind": it["kind"], "fields": it["fields"]})
        boards_hit = {h["board"] for h in hits}
        if len(boards_hit) > 1 and not board:
            ask = "board"
        for h in hits:
            step = "작업안" if h["state"] == "draft" else "승인판"
            reasons = [f"{h['board']} {h['board_rev']} {step} v{h['version']}", f"참조명 {h['item_key']} 일치"]
            xy = [f"{k}={h['fields'][k]}" for k in ("x_mm", "y_mm") if h["fields"].get(k)]
            if xy:
                reasons.append("좌표 " + " · ".join(xy))
            found.append({"target": {"kind": "baseline_item", "baseline_id": h["baseline_id"], "board": h["board"],
                                     "board_rev": h["board_rev"], "item_key": h["item_key"], "version": h["version"],
                                     "state": h["state"], "label": f"{h['board']} {h['board_rev']} > {h['item_title']}"},
                          "why": reasons, "result": "변경 영향과 재검사 순서", "not": "승인판 편집이나 합격 선언",
                          "strength": "exact"})
        low = text.lower()
        for words, kind, label, result, forbidden in TOPICS:
            if any(w.lower() in low for w in words):
                hit = next(w for w in words if w.lower() in low)
                found.append({"target": {"kind": kind, "label": label}, "why": [f"「{hit}」 언급"], "result": result,
                              "not": forbidden, "strength": "topic"})
        for bn in self._open_bottlenecks(project_id):
            title = str(bn.get("title") or "")
            if refs and any(r in _key(title) for r in refs):
                found.append({"target": {"kind": "bottleneck", "ref": bn.get("id", ""), "label": f"미해결 병목 · {title[:40]}"},
                              "why": ["열린 병목 제목에 같은 참조명"], "result": "재현 조건 · 기대값 · 관찰값 검토안",
                              "not": "원인 확정", "strength": "related"})
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for f in found:
            t = f["target"]
            k = json.dumps([t.get("kind"), t.get("baseline_id", ""), t.get("item_key", ""), t.get("ref", ""), t.get("label", "")])
            if k in seen:
                continue
            seen.add(k)
            out.append(f)
        out = out[:MAX_PLACEMENTS]
        if not out:
            out = [{"target": {"kind": "inbox", "label": "검토할 제안(위치 미정)"}, "why": ["정확히 맞는 위치를 찾지 못함"],
                    "result": "위치 미정의 의견과 담당 역할 후보", "not": "관련성이 약한 문단에 강제 삽입", "strength": "none"}]
        exact = [i for i, f in enumerate(out) if f["strength"] == "exact"]
        auto = exact[0] if len(exact) == 1 and not ask and len({(out[i]["target"]["baseline_id"]) for i in exact}) == 1 else None
        return {"candidates": out, "auto": auto, "ask": ask, "refs": refs}

    def _boards(self, project_id: str) -> list[tuple[dict[str, Any], dict[str, dict[str, Any]], str]]:
        """보드마다 열린 작업안이 있으면 그것, 없으면 지금 쓰는 승인판. 승인판과 작업안은 섞지 않는다."""
        if self.baselines is None:
            return []
        out = []
        drafts = {b["board"]: b for b in self.baselines.list(project_id) if b["status"] == "draft"}
        for b in self.baselines.currents(project_id):
            if b["board"] not in drafts:
                out.append((b, self.baselines.items(b["id"]), "approved"))
        for b in drafts.values():
            out.append((b, self.baselines.items(b["id"]), "draft"))
        return out

    def _open_bottlenecks(self, project_id: str) -> list[dict[str, Any]]:
        if self.bottlenecks is None:
            return []
        try:
            return [b for b in self.bottlenecks.list(project_id=project_id) if b.get("status") not in ("resolved", "done")]
        except Exception:  # noqa: BLE001 — 병목 목록은 보조 근거다
            return []

    # ------------------------------------------------------------ 접수
    @retry_locked
    def receive(self, project_id: str, proposer: str, proposer_name: str, snapshot: Mapping[str, Any],
                target: Optional[Mapping[str, Any]] = None, *, request_id: str = "", body_hash: str = "",
                related: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
        """공유 사본 한 건을 과제의 「검토할 제안」으로 접수한다. 같은 요청 번호 + 같은 내용이면 처음 결과를 돌려준다.
        snapshot: {id, title, text, current, proposed, basis, success, changes[{field, label, before, after, unit}], base{baseline_id, version}}"""
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            out = self.receive_in(conn, project_id, proposer, proposer_name, snapshot, target, request_id=request_id,
                                  body_hash=body_hash, related=related)
        if not out.get("repeated"):  # 거래가 끝난 뒤 알린다(5.0 단위 16)
            self._emit(project_id, out["id"], "received", proposer_name)
        return out

    def receive_in(self, conn: Any, project_id: str, proposer: str, proposer_name: str, snapshot: Mapping[str, Any],
                   target: Optional[Mapping[str, Any]] = None, *, request_id: str = "", body_hash: str = "",
                   related: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
        """부르는 쪽이 연 쓰기 거래 안에서 접수한다(공유 사본 · 전달 기록과 한 거래, 단위 07). 연결의 row_factory 는 건드리지 않는다."""
        if not proposer:
            raise ProposalError("로그인한 계정만 제안할 수 있습니다.", 403, "anonymous")
        title = _text(snapshot.get("title"), MAX_TITLE)
        proposed = _para(snapshot.get("proposed") or snapshot.get("text"), MAX_TEXT)
        if not title or not proposed:
            raise ProposalError("제안 제목과 제안 내용을 적어 주세요.", 400, "empty")
        tgt = self._clean_target(project_id, target or {"kind": "inbox", "label": "검토할 제안(위치 미정)"})
        changes = self._clean_changes(snapshot.get("changes") or [], tgt)
        base = dict(snapshot.get("base") or {})
        if tgt["kind"] == "baseline_item":
            base = {"baseline_id": tgt["baseline_id"], "version": tgt.get("version"), "state": tgt.get("state", "")}
        rkey = f"{proposer}|{project_id}|{request_id}" if request_id else ""
        q = conn.cursor()
        q.row_factory = _rowdict
        if rkey:
            prev = q.execute("SELECT * FROM proposals WHERE request_key=?", (rkey,)).fetchone()
            if prev:
                if body_hash and prev["body_hash"] and prev["body_hash"] != body_hash:
                    raise ProposalError("같은 요청 번호로 다른 내용이 왔습니다. 화면을 새로 고친 뒤 다시 보내 주세요.", 409, "request_id_reused")
                return {**self._out(prev, proposer), "repeated": True}
        seq = (q.execute("SELECT MAX(seq) AS m FROM proposals WHERE project_id=?", (project_id,)).fetchone()["m"] or 0) + 1
        now = self._clock()
        copy = {"n": 1, "snapshot_id": _text(snapshot.get("id"), 80), "text": proposed, "basis": _para(snapshot.get("basis"), MAX_TEXT),
                "by": proposer_name, "at": now}
        row = {"id": "prp_" + uuid.uuid4().hex[:16], "project_id": project_id, "seq": seq, "title": title, "status": "received",
               "proposer": proposer, "proposer_name": _text(proposer_name, 60), "target_json": json.dumps(tgt, ensure_ascii=False),
               "related_json": json.dumps([dict(r) for r in related][:10], ensure_ascii=False),
               "base_json": json.dumps(base, ensure_ascii=False), "changes_json": json.dumps(changes, ensure_ascii=False),
               "current_text": _para(snapshot.get("current"), MAX_TEXT), "proposed_text": proposed,
               "basis": copy["basis"], "success": _para(snapshot.get("success"), MAX_REASON),
               "copies_json": json.dumps([copy], ensure_ascii=False),
               "contributors_json": json.dumps([{"account": proposer, "name": _text(proposer_name, 60), "proposal": f"PRP-{seq}"}], ensure_ascii=False),
               "request_key": rkey, "body_hash": body_hash, "created_at": now, "updated_at": now}
        conn.execute(f"INSERT INTO proposals({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})", row)
        r = q.execute("SELECT * FROM proposals WHERE id=?", (row["id"],)).fetchone()
        self._event(conn, r, "received", "", "received", "received", actor=proposer, actor_name=proposer_name, reason="",
                    detail={"target": tgt.get("label", "")})
        change_log.write(conn, entity="proposal", area="info", label="검토할 제안", project_id=project_id, entity_id=row["id"],
                         title=f"PRP-{seq} {title}", action="create", verb="제안 접수", summary=tgt.get("label", ""),
                         need="view_artifacts")
        return {**self._out(r, proposer), "repeated": False}

    def _emit(self, project_id: str, proposal_id: str, action: str, actor_name: str) -> None:
        for fn in list(self.listeners):
            try:
                fn(project_id, proposal_id, action, actor_name)
            except Exception:  # noqa: BLE001
                import logging

                logging.getLogger("rdax.proposals").warning("제안 알림 처리 실패", exc_info=True)

    def proposer_of(self, project_id: str, proposal_id: str) -> str:
        """제안자 계정 번호. 알림 대상에서 제안자를 빼는 데만 쓴다(응답에는 내보내지 않는다)."""
        return str(self._row(project_id, proposal_id)["proposer"])

    def _clean_target(self, project_id: str, raw: Mapping[str, Any]) -> dict[str, Any]:
        kind = str(raw.get("kind") or "inbox")
        if kind == "baseline_item":
            if self.baselines is None:
                raise ProposalError("과제 기준을 읽을 수 없습니다.", 503, "no_baselines")
            b = self.baselines.get(project_id, str(raw.get("baseline_id") or ""))
            if not b:
                raise ProposalError("선택한 기준판을 찾을 수 없습니다.", 404, "target_missing")
            key = _key(raw.get("item_key"))
            it = self.baselines.items(b["id"]).get(key)
            if not it:
                raise ProposalError("선택한 항목이 그 기준판에 없습니다.", 404, "target_missing")
            return {"kind": kind, "baseline_id": b["id"], "board": b["board"], "board_rev": b["board_rev"], "item_key": key,
                    "item_kind": it["kind"], "version": b["version"], "state": b["status"],
                    "label": f"{b['board']} {b['board_rev']} > {it['title']}"}
        label = _text(raw.get("label"), 120) or "검토할 제안(위치 미정)"
        return {"kind": kind if kind in ("overview", "plan", "test", "part", "cost", "bottleneck", "inbox", "doc") else "inbox",
                "ref": _text(raw.get("ref"), 80), "label": label}

    def _clean_changes(self, raw: Iterable[Mapping[str, Any]], tgt: Mapping[str, Any]) -> list[dict[str, Any]]:
        """기준판 항목이면 칸마다 「제안할 때 값」을 서버가 다시 읽어 적는다(화면이 보낸 이전 값을 믿지 않는다)."""
        out = []
        item = None
        specs: dict[str, Any] = {}
        if tgt.get("kind") == "baseline_item" and self.baselines is not None:
            from .baselines import field_specs
            item = self.baselines.items(tgt["baseline_id"]).get(tgt["item_key"])
            specs = field_specs(tgt["item_kind"])
        for c in list(raw)[:10]:
            field = _text(c.get("field"), 40)
            after = _text(c.get("after"), 300)
            if not field or after == "":
                continue
            if item is not None:
                if field not in specs:
                    raise ProposalError(f"「{field}」 칸은 이 항목에 없습니다.", 400, "bad_field")
                label, unit, _aspect, _num = specs[field]
                from .baselines import clean_fields
                after = str(clean_fields(tgt["item_kind"], {field: after}).get(field, after))  # 기준판과 같은 표기(숫자 정리)
                out.append({"field": field, "label": label, "unit": unit, "before": str(item["fields"].get(field, "")), "after": after})
            else:
                out.append({"field": field, "label": _text(c.get("label"), 40) or field, "unit": _text(c.get("unit"), 10),
                            "before": _text(c.get("before"), 300), "after": after})
        return out

    # ------------------------------------------------------------ 목록 · 상세
    def list(self, project_id: str, *, status: str = "", viewer: str = "", can: Optional[Callable[[str], bool]] = None) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM proposals WHERE project_id=?", [project_id]
        if status == "open":
            sql += f" AND status IN ({','.join('?' * len(OPEN))})"
            args += list(OPEN)
        elif status in STATUSES:
            sql += " AND status=?"
            args.append(status)
        return [self._out(r, viewer, can) for r in self._all(sql + " ORDER BY seq DESC", tuple(args))]

    def get(self, project_id: str, proposal_id: str, *, viewer: str = "", can: Optional[Callable[[str], bool]] = None) -> dict[str, Any]:
        r = self._row(project_id, proposal_id)
        out = self._out(r, viewer, can)
        out["events"] = [{k: e[k] for k in ("id", "at", "actor_name", "action", "from_status", "to_status", "stage", "decision_no",
                                             "reason", "change_id", "cite", "signal")}
                         | {"action_label": ACTION_LABEL.get(e["action"], "접수" if e["action"] == "received" else e["action"]),
                            "stage_label": STAGES.get(e["stage"], "")}
                         for e in self._all("SELECT * FROM proposal_events WHERE proposal_id=? ORDER BY id", (r["id"],))]
        return out

    def actions_for(self, row: Mapping[str, Any], account: str, can: Callable[[str], bool]) -> list[dict[str, str]]:
        """지금 이 사람이 누를 수 있는 단추. 서버가 다시 판정하므로 표시용이다."""
        out = []
        for name, (froms, _to, need, _stage) in ACTIONS.items():
            if row["status"] not in froms:
                continue
            ok = (account == row["proposer"]) if need == "proposer" else can(need)
            if ok:
                out.append({"action": name, "label": ACTION_LABEL[name]})
        return out

    # ------------------------------------------------------------ 상태 전환
    def _check(self, conn: Any, project_id: str, proposal_id: str, action: str, actor: str, can: Callable[[str], bool],
               decision_no: Any) -> dict[str, Any]:
        """권한 · 결정 번호 · 상태를 한 번에 판정한다. 늦게 누른 단추에는 누가 언제 무엇을 했는지와 지금 상태를 돌려준다."""
        froms, _to, need, _stage = ACTIONS[action]
        r = conn.execute("SELECT * FROM proposals WHERE project_id=? AND (id=? OR ('PRP-' || seq)=?)",
                         (project_id, proposal_id, str(proposal_id).upper())).fetchone()
        if not r:
            raise ProposalError(NOT_FOUND, 404, "not_found")
        allowed = (actor == r["proposer"]) if need == "proposer" else can(need)
        if not allowed:
            raise ProposalError("제안자 본인만 할 수 있습니다." if need == "proposer" else "이 단계는 권한이 있는 사람이 합니다.", 403, "forbidden")
        try:
            expected = int(decision_no)
        except (TypeError, ValueError):
            raise ProposalError("화면을 새로 고친 뒤 다시 눌러 주세요.", 409, "decision_required") from None
        if expected != r["decision_no"] or r["status"] not in froms:
            last = conn.execute("SELECT actor_name, at, action FROM proposal_events WHERE proposal_id=? ORDER BY id DESC LIMIT 1",
                                (r["id"],)).fetchone() or {}
            raise ProposalError(f"이미 처리된 제안입니다. 지금 상태: {STATUS_LABEL.get(r['status'], r['status'])}.", 409, "stale_decision",
                                {"status": r["status"], "status_label": STATUS_LABEL.get(r["status"], r["status"]),
                                 "decision_no": r["decision_no"], "by": last.get("actor_name", ""), "at": last.get("at", ""),
                                 "last_action": ACTION_LABEL.get(last.get("action", ""), "")})
        return r

    @retry_locked
    def _reserve(self, project_id: str, proposal_id: str, action: str, actor: str, can: Callable[[str], bool], decision_no: Any) -> dict[str, Any]:
        """기준판에 쓰기 전에 이 전환을 먼저 잡아 둔다(결정 번호 +1). 다른 사람이 같은 단추를 늦게 누르면 stale 로 막힌다."""
        with closing(self._conn()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            r = self._check(conn, project_id, proposal_id, action, actor, can, decision_no)
            conn.execute("UPDATE proposals SET decision_no=decision_no+1 WHERE id=?", (r["id"],))
            return r

    @retry_locked
    def _release(self, r: Mapping[str, Any]) -> None:
        with closing(self._conn()) as conn, conn:
            conn.execute("UPDATE proposals SET decision_no=? WHERE id=? AND decision_no=?", (r["decision_no"], r["id"], r["decision_no"] + 1))

    def act(self, project_id: str, proposal_id: str, action: str, *, actor: str, actor_name: str,
            can: Callable[[str], bool], decision_no: Any, reason: str = "", recheck: str = "", parts: Iterable[str] = (),
            change_id: Any = None, value_mode: str = "", checks: Iterable[Mapping[str, Any]] = (), copy: Optional[Mapping[str, Any]] = None,
            into: str = "", project_name: str = "") -> dict[str, Any]:
        if action not in ACTIONS:
            raise ProposalError("알 수 없는 행동입니다.", 400, "bad_action")
        reason = _para(reason, MAX_REASON)
        written: Optional[dict[str, Any]] = None
        if action == "apply" and value_mode == "write":
            held = self._reserve(project_id, proposal_id, action, actor, can, decision_no)
            try:
                tgt = json.loads(held["target_json"])
                adopted = set(json.loads(held["adopted_json"]))
                changes = [c for c in json.loads(held["changes_json"]) if not adopted or c["field"] in adopted]
                if tgt.get("kind") != "baseline_item" or not changes:
                    raise ProposalError("이 제안은 전용 수정 기능이 없는 대상입니다. 원래 도구에서 고친 뒤 변경 번호를 붙여 주세요.", 400, "no_writer")
                written = self._write_baseline(held, tgt, changes, actor=actor, actor_name=actor_name, reason=reason)
            except Exception:
                self._release(held)
                raise
            decision_no = held["decision_no"] + 1
        out = self._act(project_id, proposal_id, action, actor=actor, actor_name=actor_name, can=can, decision_no=decision_no,
                        reason=reason, recheck=recheck, parts=parts, change_id=change_id, checks=checks, copy=copy, into=into,
                        project_name=project_name, written=written)
        self._emit(project_id, out["id"], action, actor_name)
        return out

    @retry_locked
    def _act(self, project_id: str, proposal_id: str, action: str, *, actor: str, actor_name: str, can: Callable[[str], bool],
             decision_no: Any, reason: str, recheck: str, parts: Iterable[str], change_id: Any, checks: Iterable[Mapping[str, Any]],
             copy: Optional[Mapping[str, Any]], into: str, project_name: str, written: Optional[dict[str, Any]]) -> dict[str, Any]:
        _froms, to, _need, stage = ACTIONS[action]
        with closing(self._conn()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            r = self._check(conn, project_id, proposal_id, action, actor, can, decision_no)
            upd: dict[str, Any] = {}
            detail: dict[str, Any] = {}
            cid = 0
            changes = json.loads(r["changes_json"])
            parts = [p for p in parts if p]
            if action == "ask":
                if not reason:
                    raise ProposalError("무엇을 보완하면 되는지 질문 하나와 필요한 근거를 적어 주세요.", 400, "reason_required")
                upd["question"] = reason
            elif action == "resubmit":
                if not copy or not _para(copy.get("proposed") or copy.get("text"), MAX_TEXT):
                    raise ProposalError("보완한 제안 내용을 적어 주세요.", 400, "empty")
                copies = json.loads(r["copies_json"])
                new = {"n": len(copies) + 1, "snapshot_id": _text(copy.get("id"), 80), "text": _para(copy.get("proposed") or copy.get("text"), MAX_TEXT),
                       "basis": _para(copy.get("basis"), MAX_TEXT), "by": actor_name, "at": self._clock(), "answers": r["question"]}
                copies.append(new)  # 이전 사본은 그대로 남긴다
                upd.update(copies_json=json.dumps(copies, ensure_ascii=False), proposed_text=new["text"], basis=new["basis"] or r["basis"],
                           question="")
            elif action in ("hold", "reject"):
                if not reason:
                    raise ProposalError("사유를 적어 주세요.", 400, "reason_required")
                upd["reason"], upd["recheck"] = reason, _para(recheck, MAX_REASON)
                if action == "hold" and not upd["recheck"]:
                    raise ProposalError("언제 다시 볼지(재검토 조건)를 적어 주세요.", 400, "recheck_required")
            elif action == "take":
                upd.update(reviewer=actor, reviewer_name=actor_name)
            elif action == "adopt":
                keep = [c for c in changes if not parts or c["field"] in set(parts)]
                if parts and not keep:
                    raise ProposalError("채택할 부분을 고르세요.", 400, "parts_required")
                # 채택 시점의 변경 이력 끝 번호. 반영 근거는 이 번호 뒤의 변경이어야 한다(시각 표기 차이에 흔들리지 않게 번호로 견준다)
                mark = conn.execute("SELECT COALESCE(MAX(id), 0) AS m FROM change_log").fetchone()["m"]
                upd.update(adopted_json=json.dumps([c["field"] for c in keep] if parts else [], ensure_ascii=False),
                           adopted_at=self._clock(), adopted_mark=int(mark), reason=reason)
                detail["parts"], detail["total"] = len(keep), len(changes)
            elif action in ("apply", "correct"):
                res = written or self._link(conn, r, action, change_id)
                cid = res["change_id"]
                upd["change_json"] = json.dumps(res["change"], ensure_ascii=False)
                detail.update(res["detail"])
                if action == "correct":
                    detail["corrected"] = True
            elif action == "verify":
                rows = [{"label": _text(c.get("label"), 80), "result": _text(c.get("result"), 120)} for c in checks if _text(c.get("label"), 80)]
                if not rows or any(not c["result"] for c in rows):
                    raise ProposalError("확인 항목과 결과를 하나 이상 적어 주세요.", 400, "checks_required")
                for c in rows:
                    c.update(by=actor_name, at=self._clock())
                upd["checks_json"] = json.dumps(rows, ensure_ascii=False)
                detail["checks"] = rows
            elif action == "merge":
                target = conn.execute("SELECT * FROM proposals WHERE project_id=? AND (id=? OR ('PRP-' || seq)=?)",
                                      (project_id, into, str(into).upper())).fetchone()
                if not target or target["id"] == r["id"] or target["status"] in CLOSED:
                    raise ProposalError("합칠 제안을 찾을 수 없거나 이미 끝난 제안입니다.", 400, "bad_merge")
                contrib = json.loads(target["contributors_json"])
                for c in json.loads(r["contributors_json"]):
                    if not any(x["account"] == c["account"] for x in contrib):
                        contrib.append(c)
                conn.execute("UPDATE proposals SET contributors_json=?, updated_at=? WHERE id=?",
                             (json.dumps(contrib, ensure_ascii=False), self._clock(), target["id"]))
                upd["merged_into"] = f"PRP-{target['seq']}"
                detail["into"] = upd["merged_into"]
            now = self._clock()
            upd.update(status=to, decision_no=r["decision_no"] + 1, decided_by=actor_name, decided_at=now, updated_at=now)
            sets = ", ".join(f"{k}=?" for k in upd)
            conn.execute(f"UPDATE proposals SET {sets} WHERE id=?", (*upd.values(), r["id"]))
            r2 = conn.execute("SELECT * FROM proposals WHERE id=?", (r["id"],)).fetchone()
            ev = self._event(conn, r2, action, r["status"], to, stage, actor=actor, actor_name=actor_name, reason=reason,
                             change_id=cid, detail=detail, project_name=project_name)
            change_log.write(conn, entity="proposal", area="info", label="검토할 제안", project_id=project_id, entity_id=r["id"],
                             title=f"PRP-{r['seq']} {r['title']}", action="update", verb=ACTION_LABEL[action],
                             summary=ev["cite"], need="view_artifacts",
                             changes=[change_log.change("상태", STATUS_LABEL.get(r["status"], ""), STATUS_LABEL.get(to, ""))])
        return self.get(project_id, r["id"], viewer=actor, can=can)

    def _link(self, conn: Any, r: Mapping[str, Any], action: str, change_id: Any) -> dict[str, Any]:
        """원래 도구에서 고친 변경 번호를 붙인다. 실제 변경 번호가 없으면 어떤 경우에도 반영으로 치지 않는다."""
        try:
            cid = int(change_id)
        except (TypeError, ValueError):
            raise ProposalError("실제로 바뀐 변경 번호를 붙여 주세요. 초안이나 읽은 기록으로는 반영 처리하지 않습니다.", 400, "change_required") from None
        row = conn.execute("SELECT * FROM change_log WHERE id=?", (cid,)).fetchone()
        if not row or row["project_id"] != r["project_id"]:
            raise ProposalError("이 과제의 변경 번호가 아닙니다.", 400, "change_not_found")
        if row["entity"] == "proposal" or row["action"] in ("view", "read"):
            raise ProposalError("제안 기록이나 열람 기록은 반영 근거가 될 수 없습니다. 실제 값을 바꾼 변경 번호를 붙여 주세요.", 400, "change_not_real")
        used = conn.execute("SELECT proposal_id FROM proposal_events WHERE change_id=? AND action IN ('apply','correct')", (cid,)).fetchone()
        if used:
            raise ProposalError("이미 제안의 반영 근거로 쓴 변경 번호입니다.", 409, "change_used")
        since = r["adopted_mark"] if action == "apply" else int((json.loads(r["change_json"]) or {}).get("change_id") or r["adopted_mark"])
        if cid <= since:
            raise ProposalError("채택(또는 이전 반영) 전에 있었던 변경입니다. 그 뒤에 고친 변경 번호를 붙여 주세요.", 400, "change_too_old")
        return {"change_id": cid, "change": {"change_id": cid, "at": row["at"], "title": row["title"], "verb": row["verb"],
                                              "by": row["actor_name"] or row["actor_email"], "mode": "link"},
                "detail": {"mode": "link", "change_title": row["title"], "change_verb": row["verb"]}}

    def _write_baseline(self, r: Mapping[str, Any], tgt: Mapping[str, Any], changes: list[dict[str, Any]], *,
                        actor: str, actor_name: str, reason: str) -> dict[str, Any]:
        """반영 직전 판 재확인(통합개발기준 2.2 ⑨): 지금 기준판 · 항목 · 칸을 다시 읽어 제안할 때 값과 대조한다."""
        from .baselines import BaselineConflict

        b = self.baselines.get(r["project_id"], tgt["baseline_id"])
        if not b:
            raise ProposalError("대상 기준판이 없어졌습니다. 반영 위치를 다시 고르세요.", 409, "target_gone")
        if b["status"] != "draft":
            raise ProposalError(f"{b['board']} {b['board_rev']} 기준판은 승인되어 고칠 수 없습니다. 새 작업안을 열어 비교해 주세요.", 409,
                                "target_sealed", {"baseline_id": b["id"]})
        item = self.baselines.items(b["id"]).get(tgt["item_key"])
        if not item:
            raise ProposalError("고칠 항목이 작업안에서 빠졌습니다. 반영 위치를 다시 고르세요.", 409, "target_gone")
        from .baselines import field_specs
        specs = field_specs(item["kind"])
        conflicts, same = [], []
        for c in changes:
            now_v = str(item["fields"].get(c["field"], ""))
            if _same(now_v, c["after"]):
                same.append(c["field"])
            elif not _same(now_v, c["before"]):
                conflicts.append({"field": c["field"], "label": c["label"], "unit": c.get("unit", ""), "base": c["before"],
                                  "current": now_v, "mine": c["after"], "by": item.get("set_by", ""), "at": item.get("set_at", "")})
        if conflicts:
            raise ProposalError("제안한 뒤 같은 칸을 다른 사람이 고쳤습니다. 세 값을 비교해 주세요.", 409, "edit_conflict",
                                {"conflicts": conflicts, "version": b["version"]})
        if len(same) == len(changes):
            raise ProposalError("이미 제안한 값과 같습니다. 그 값을 바꾼 변경 번호를 붙여 반영해 주세요.", 409, "already_same")
        fields = dict(item["fields"])
        for c in changes:
            if c["field"] in specs:
                fields[c["field"]] = c["after"]
        body = {"kind": item["kind"], "title": item["title"], "fields": fields,
                "evidence": _text(f"PRP-{r['seq']} 반영 · {reason}" if reason else f"PRP-{r['seq']} 반영", 300)}
        try:
            with change_log.acting(actor, name=actor_name, via="web"):
                out = self.baselines.put_item(r["project_id"], b["id"], item["key"], body, actor, version=b["version"],
                                              source=item.get("source") or None)
        except BaselineConflict as exc:
            raise ProposalError(str(exc), 409, "version_moved") from exc
        cid = int(out.get("change_id") or 0)
        if not cid:
            raise ProposalError("값을 바꾸지 못했습니다. 변경 번호가 생기지 않았습니다.", 409, "no_change")
        before_v, after_v = b["version"], out.get("version", b["version"] + 1)
        return {"change_id": cid,
                "change": {"change_id": cid, "at": self._clock(), "mode": "write", "baseline_id": b["id"], "board": b["board"],
                           "board_rev": b["board_rev"], "version_before": before_v, "version_after": after_v, "item_key": item["key"],
                           "rows": [{"label": c["label"], "before": c["before"], "after": c["after"], "unit": c.get("unit", "")}
                                    for c in changes if c["field"] not in same], "by": actor_name},
                "detail": {"mode": "write", "board": f"{b['board']} {b['board_rev']}", "version_before": before_v, "version_after": after_v,
                           "rows": [f"{c['label']} {c['before'] or '빈 값'}→{c['after']}{c.get('unit', '')}" for c in changes if c["field"] not in same]}}

    def change_candidates(self, project_id: str, since: int = 0, limit: int = 60) -> list[dict[str, Any]]:
        """반영에 붙일 수 있는 변경 번호: 이 과제 · since 번호 뒤 · 제안 기록이 아닌 것 · 아직 다른 제안에 쓰이지 않은 것."""
        rows = self._all("SELECT id, at, entity, label, title, verb, actor_name, actor_email, need FROM change_log WHERE project_id=? AND id>? "
                         "AND entity<>'proposal' AND id NOT IN (SELECT change_id FROM proposal_events WHERE change_id>0) ORDER BY id DESC LIMIT ?",
                         (project_id, int(since or 0), limit))
        return [{"change_id": r["id"], "at": r["at"], "label": r["label"], "title": r["title"], "verb": r["verb"],
                 "by": r["actor_name"] or r["actor_email"], "need": r["need"]} for r in rows]

    # ------------------------------------------------------------ 사건 · 회신
    def _event(self, conn: Any, r: Mapping[str, Any], action: str, from_s: str, to_s: str, stage: str, *, actor: str,
               actor_name: str, reason: str = "", change_id: int = 0, detail: Optional[Mapping[str, Any]] = None,
               project_name: str = "") -> dict[str, Any]:
        detail = dict(detail or {})
        sig = signal_of("apply_tool" if action in ("apply",) and detail.get("mode") == "write" else
                        "apply_link" if action == "apply" else action if action != "received" else "received",
                        reason=reason, parts=int(detail.get("parts") or 0), total=int(detail.get("total") or 0))
        pname = project_name or change_log.project_name(conn, r["project_id"]) or r["project_id"]
        cite = cite_text(pname, r, action, to_s, actor_name, self._clock(), change_id=change_id, detail=detail, reason=reason)
        cur = conn.execute("INSERT INTO proposal_events(proposal_id, project_id, at, actor, actor_name, action, from_status, to_status, stage, "
                           "decision_no, reason, change_id, cite, signal, detail_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (r["id"], r["project_id"], self._clock(), actor, _text(actor_name, 60), action, from_s, to_s, stage,
                            r["decision_no"], reason, change_id, cite, sig["signal"], json.dumps(detail, ensure_ascii=False)))
        ev_id = int(cur.lastrowid or 0)
        if action != "withdraw":  # 본인이 철회한 것은 본인에게 다시 알리지 않는다
            text = return_text(to_s, r, detail, reason)
            conclusion = f"{STATUS_LABEL.get(to_s, to_s)}" + (f" · {reason}" if reason and to_s in ("held", "rejected", "needs_info") else "")
            for c in json.loads(r["contributors_json"]) or [{"account": r["proposer"]}]:
                if not c.get("account"):
                    continue
                conn.execute("INSERT OR IGNORE INTO me_proposal_returns(owner, proposal_id, project_id, event_id, stage, status, text, cite, "
                             "conclusion, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (c["account"], r["id"], r["project_id"], ev_id, stage, to_s, text, cite, conclusion, self._clock()))
        return {"id": ev_id, "cite": cite, "signal": sig}

    def returns(self, owner: str, *, can_view: Callable[[str], bool], room_id: str = "", unread_only: bool = False) -> list[dict[str, Any]]:
        """제안자 본인의 회신. 지금 과제를 볼 수 없으면 상태와 결론만(인용 문장 · 바뀐 값은 가린다).
        room_id 가 오면 전달 기록(단위 07)으로 그 방에서 보낸 제안만 고른다."""
        rows = self._all("SELECT x.*, p.seq, p.title, p.status AS now_status FROM me_proposal_returns x JOIN proposals p ON p.id = x.proposal_id "
                         "WHERE x.owner=? ORDER BY x.id", (owner,))
        by: dict[str, dict[str, Any]] = {}
        for x in rows:
            if unread_only and x["read_at"]:
                continue
            number = f"PRP-{x['seq']}"
            if room_id:
                o = self._origin(owner, x["proposal_id"])
                if not o or o.get("room_id") != room_id:
                    continue
            visible = can_view(x["project_id"])
            card = by.setdefault(x["proposal_id"], {"proposal_id": x["proposal_id"], "number": number,
                                                   "title": x["title"] if visible else "", "project_id": x["project_id"] if visible else "",
                                                   "status": x["now_status"], "status_label": STATUS_LABEL.get(x["now_status"], ""),
                                                   "visible": visible, "returns": [], "unread": 0,
                                                   "origin": self._origin(owner, x["proposal_id"]) if not room_id else {"room_id": room_id}})
            card["returns"].append({"id": x["id"], "stage": x["stage"], "stage_label": STAGES.get(x["stage"], ""),
                                    "status": x["status"], "status_label": STATUS_LABEL.get(x["status"], ""), "at": x["at"],
                                    "text": x["text"] if visible else x["conclusion"], "cite": x["cite"] if visible else "",
                                    "read": bool(x["read_at"])})
            card["unread"] += 0 if x["read_at"] else 1
        return sorted(by.values(), key=lambda c: c["returns"][-1]["at"], reverse=True)

    def _origin(self, owner: str, proposal_id: str) -> Optional[dict[str, Any]]:
        if self.origin_of is None:
            return None
        try:
            o = self.origin_of(owner, proposal_id)
        except Exception:  # noqa: BLE001 — 원래 방을 못 찾아도 회신함에는 남는다
            return None
        return {"room_id": str(o.get("room_id") or ""), "turn_id": str(o.get("turn_id") or "")} if o else None

    @retry_locked
    def mark_read(self, owner: str, proposal_id: str) -> int:
        with closing(self._conn()) as conn, conn:
            cur = conn.execute("UPDATE me_proposal_returns SET read_at=? WHERE owner=? AND proposal_id=? AND read_at=''",
                               (self._clock(), owner, proposal_id))
            return cur.rowcount

    # ------------------------------------------------------------ 학습 신호 · 지표(17장)
    def signals(self, project_id: str = "") -> dict[str, Any]:
        """본문 없는 통계. 계정 키 · 과제 · 사건 · 단계 · 신호 · 시각만."""
        sql = "SELECT e.actor, e.project_id, e.action, e.stage, e.signal, e.at FROM proposal_events e"
        rows = self._all(sql + (" WHERE e.project_id=?" if project_id else "") + " ORDER BY e.id", (project_id,) if project_id else ())
        counts: dict[str, int] = {}
        for e in rows:
            if e["signal"]:
                counts[e["signal"]] = counts.get(e["signal"], 0) + 1
        props = self._all("SELECT status FROM proposals" + (" WHERE project_id=?" if project_id else ""), (project_id,) if project_id else ())
        decided = [p for p in props if p["status"] in ("applied", "verified", "rejected", "held", "merged")]
        returned = self._all("SELECT COUNT(DISTINCT x.proposal_id) AS n FROM me_proposal_returns x JOIN proposals p ON p.id = x.proposal_id "
                             "WHERE x.status = p.status AND p.status IN ('applied','verified','rejected','held','merged')"
                             + (" AND p.project_id=?" if project_id else ""), (project_id,) if project_id else ())[0]["n"]
        return {"events": [{k: e[k] for k in ("actor", "project_id", "action", "stage", "signal", "at")} for e in rows],
                "counts": counts, "completion": {"decided": len(decided), "returned": returned},
                "meaning": {code: {"meaning": m, "not": n} for code, m, n in SIGNALS.values()}}


def _same(a: Any, b: Any) -> bool:
    try:
        from .edit_conflict import same_value  # 09 의 비교 규칙(숫자 표기 · 빈칸 차이는 같은 값)
        return bool(same_value(a, b))
    except ImportError:
        pass
    na, nb = " ".join(str(a or "").split()), " ".join(str(b or "").split())
    try:
        return float(na.replace(",", "")) == float(nb.replace(",", ""))
    except ValueError:
        return na == nb


def cite_text(project_name: str, r: Mapping[str, Any], action: str, to_status: str, actor_name: str, at: str, *,
              change_id: int = 0, detail: Optional[Mapping[str, Any]] = None, reason: str = "") -> str:
    """그대로 인용할 수 있는 한 줄: 과제 · 제안 번호 · 단계 · 변경 번호 · 판 · 바뀐 값 · 결정자 · 시각."""
    d = detail or {}
    parts = [project_name, f"PRP-{r['seq']}", STATUS_LABEL.get(to_status, to_status) if action != "correct" else "정정"]
    if change_id:
        parts.append(f"변경 #{change_id}")
    if d.get("mode") == "write":
        parts.append(f"{d.get('board', '')} 작업안 v{d.get('version_before')}→v{d.get('version_after')}")
        parts += list(d.get("rows") or [])
    elif d.get("mode") == "link" and d.get("change_title"):
        parts.append(f"{d.get('change_verb', '')} {d['change_title']}".strip())
    if d.get("checks"):
        parts.append("확인 " + ", ".join(f"{c['label']}: {c['result']}" for c in d["checks"]))
    if d.get("into"):
        parts.append(f"{d['into']}에 합침")
    if reason and to_status in ("held", "rejected", "needs_info"):
        parts.append(f"사유 {reason[:80]}")
    parts += [actor_name or "", at[:16].replace("T", " ")]
    return " · ".join(p for p in parts if p)


def return_text(to_status: str, r: Mapping[str, Any], detail: Mapping[str, Any], reason: str) -> str:
    """원래 방에 보일 한 문장. 접수 · 생성(채택) · 사용(반영) · 검증 · 정정을 섞지 않는다."""
    n = f"PRP-{r['seq']}"
    if to_status == "received":
        return f"{n} 제안이 접수되었습니다. 아직 검토 전입니다."
    if to_status == "reviewing":
        return f"{n} 제안을 검토하고 있습니다."
    if to_status == "needs_info":
        return f"{n} 보완 요청: {reason}"
    if to_status == "adopted":
        part = detail.get("parts") and detail.get("total") and detail["parts"] < detail["total"]
        return f"{n} 제안이 채택되었습니다" + (f"(변경 {detail['parts']}/{detail['total']}칸)" if part else "") + ". 아직 반영 · 검증 전입니다."
    if to_status == "applied":
        head = "정정되었습니다" if detail.get("corrected") else "반영되었습니다"
        return f"{n} 제안이 {head}. 검증은 아직입니다."
    if to_status == "verified":
        return f"{n} 제안의 반영을 확인했습니다."
    if to_status == "held":
        return f"{n} 제안이 보류되었습니다. 사유: {reason}"
    if to_status == "rejected":
        return f"{n} 제안이 반려되었습니다. 사유: {reason}"
    if to_status == "merged":
        return f"{n} 제안을 {detail.get('into', '다른 제안')}에 합쳤습니다. 이후 결과는 그 제안으로 이어서 알려 드립니다."
    return f"{n} {STATUS_LABEL.get(to_status, to_status)}"
