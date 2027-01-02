"""Engine 3.1.0 · RD-AX 3.0 Phase 2: 합의형 과제 계획 (Living Project Blueprint).

과제마다 하나의 계획(project_plans)과 단계(project_plan_stages)를 두고, 이것을 과제 진행의 단일 진실 원천으로 쓴다.

흐름
1. 과제 시작(킥오프) 때 최종 산출물(유형 · 무형)과 구체 산출물명을 받는다.
2. AI(개인 구독 우선 · 실제 작업 경로)가 맞춤 단계 3~7개와 단계별 산출물 · 담당 직군 · 완료 기준(다음 단계 전환 조건) · 일정 초안을 만든다.
   AI 를 쓸 수 없으면 트랙 프리셋으로 초안을 만든다(0 토큰).
3. 팀원이 단계를 고치고(제목 · 산출물 · 담당 · 마감 · 추가 · 삭제 · 순서) 의견을 단다.
   「AI에게 의견 반영해 계획 재정리」는 해결 안 된 의견을 모아 계획을 다시 짠다.
4. 팀장(승인 권한자)이 확정(Lock vN)하면 스냅숏을 남기고, 이후 구조 변경은 v(N+1) 개정 협의로 연다.
   단계 진행 상태(할 일 · 진행 · 막힘 · 완료)와 단계 완료 · 다음 전환은 판본을 올리지 않는다.

확정된 계획은 네 곳에 같은 내용을 준다.
- 과제 상단 GPS 바: gps()
- 일정 · 달력: milestones_and_meetings 에 단계 마감을 마일스톤으로 동기화(linked_milestone_id)
- 팀원별 업무: active_stages_for(email) (Phase 3 「내 업무 데스크」가 읽는다)
- AI 에이전트 맥락: gps_text() → 프롬프트 맨 앞 <current_plan_gps> 블록

기존 과제(트랙 스테퍼 · 개요서)는 계획이 없어도 그대로 동작하고, 「맞춤 계획으로 전환」으로 언제든 계획을 만든다.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
import uuid
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Literal, Optional

from pydantic import BaseModel, Field

from . import change_log
from .change_log import Entity, Field as Logged, Target, tracking
from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger("rdax.plan")

KST = timezone(timedelta(hours=9))
PLAN_STATUSES = ("draft", "reviewing", "locked")
PLAN_STATUS_LABELS = {"draft": "초안", "reviewing": "협의 중", "locked": "확정"}
STAGE_STATUSES = ("todo", "active", "blocked", "done")
STAGE_STATUS_LABELS = {"todo": "대기", "active": "진행", "blocked": "막힘", "done": "완료"}
KINDS = ("tangible", "intangible")
KIND_LABELS = {"tangible": "유형 산출물", "intangible": "무형 산출물"}
DISCIPLINES = ("planner", "hw", "fw", "me", "lead")
DISCIPLINE_LABELS = {"lead": "팀장", "planner": "기획", "hw": "회로", "fw": "펌웨어", "me": "기구"}
MAX_STAGES = 12
ORIGIN_LABELS = {"preset": "트랙 기본 틀", "ai": "AI 맞춤 초안"}
MILESTONE_MARK = "[과제 계획]"  # 이 표시로 시작하는 마일스톤은 계획이 관리한다 (삭제된 단계 정리용)
_TEXT_LIMITS = {"title": 120, "goal": 600, "stage_deliverable": 400, "handoff_criteria": 400,
                "final_deliverable": 300, "definition_of_done": 600, "summary": 800}
_ITEM_STATUS = {"todo": "open", "active": "in_progress", "blocked": "open", "done": "done"}
_STRUCT_FIELDS = ("title", "goal", "stage_deliverable", "handoff_criteria", "owner_discipline", "owner_email", "due_date")


class _WholePlan(Entity):
    """단계를 통째로 바꾸는 일(AI 초안 · 재정리 · 전환)은 단계마다 한 줄씩이 아니라 「단계 구성」 한 줄로 남긴다."""

    def row(self, conn: sqlite3.Connection, key: Any) -> Optional[dict[str, Any]]:
        head = super().row(conn, key)
        if head is None:
            return None
        lines = []
        for st in conn.execute("SELECT * FROM project_plan_stages WHERE plan_id = ? ORDER BY seq", (key,)).fetchall():
            who = change_log.person_name(conn, st["owner_email"]) or DISCIPLINE_LABELS.get(st["owner_discipline"], "")
            lines.append(f"{st['seq']}. {st['title']}" + (f" · {who}" if who else "")
                         + (f" · {st['due_date']}" if st["due_date"] else ""))
            lines += [f"   {label}: {st[k]}" for k, label in (("goal", "목표"), ("stage_deliverable", "산출물"),
                                                             ("handoff_criteria", "완료 기준")) if st[k]]
        return {**head, "stages": "\n".join(lines)}


_PLAN_LOGGED = (Logged("deliverable_kind", "산출물 구분", "choice", KIND_LABELS), Logged("final_deliverable", "최종 산출물", "long"),
                Logged("definition_of_done", "완료 기준", "long"), Logged("summary", "계획 요약", "long"),
                Logged("status", "상태", "choice", PLAN_STATUS_LABELS, first="draft"),
                Logged("version", "판본", read=lambda v: f"v{v}", first=1))
PLAN = Entity("plan", "과제 계획", "plan", "project_plans", _PLAN_LOGGED, pk="plan_id", title="")
WHOLE_PLAN = _WholePlan("plan", "과제 계획", "plan", "project_plans", (*_PLAN_LOGGED, Logged("stages", "단계 구성", "long")),
                        pk="plan_id", title="")
STAGE = Entity("plan_stage", "계획 단계", "plan", "project_plan_stages", (
    Logged("title", "단계 이름"), Logged("seq", "순서", read=lambda v: f"{v}번째"),
    Logged("status", "진행", "choice", STAGE_STATUS_LABELS, first="todo"), Logged("owner_email", "담당자", "person"),
    Logged("owner_discipline", "담당 직군", "choice", DISCIPLINE_LABELS), Logged("due_date", "마감", "date"),
    Logged("goal", "목표", "long"), Logged("stage_deliverable", "산출물", "long"),
    Logged("handoff_criteria", "완료 기준", "long")), pk="stage_id")
COMMENT = Entity("plan_comment", "계획 의견", "talk", "project_plan_comments", (
    Logged("body", "의견", "long"), Logged("resolved", "처리", "choice", {0: "열림", 1: "정리됨"}, first=0)),
    title="", project="", made="남김")

SCHEMA = """
CREATE TABLE IF NOT EXISTS project_plans (
    plan_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'draft',
    deliverable_kind TEXT NOT NULL DEFAULT 'intangible',
    final_deliverable TEXT NOT NULL DEFAULT '',
    definition_of_done TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    locked_by TEXT NOT NULL DEFAULT '',
    locked_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_plan_project ON project_plans(project_id);
CREATE TABLE IF NOT EXISTS project_plan_stages (
    stage_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    title TEXT NOT NULL,
    goal TEXT NOT NULL DEFAULT '',
    stage_deliverable TEXT NOT NULL DEFAULT '',
    handoff_criteria TEXT NOT NULL DEFAULT '',
    owner_discipline TEXT NOT NULL DEFAULT '',
    owner_email TEXT NOT NULL DEFAULT '',
    due_date TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    linked_milestone_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plan_stage_plan ON project_plan_stages(plan_id, seq);
CREATE INDEX IF NOT EXISTS idx_plan_stage_owner ON project_plan_stages(owner_email, status);
CREATE TABLE IF NOT EXISTS project_plan_comments (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    stage_id TEXT NOT NULL DEFAULT '',
    author_email TEXT NOT NULL,
    author_name TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plan_comment_plan ON project_plan_comments(plan_id, created_at);
CREATE TABLE IF NOT EXISTS project_plan_revisions (
    plan_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    snapshot_json TEXT NOT NULL,
    locked_by TEXT NOT NULL DEFAULT '',
    locked_at TEXT NOT NULL,
    PRIMARY KEY (plan_id, version)
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def today_kst() -> date:
    return datetime.now(KST).date()


AI_AUTHOR = "ai@rd-ax"  # AI 재정리 기록 의견의 작성자 (읽음 표시 대상 아님)


class PlanError(ValueError):
    """입력 오류 (400)."""


class PlanNotFound(LookupError):
    """계획이 없음 (404)."""


class PlanConflict(Exception):
    """다른 사람이 먼저 고쳤음 (409). current 에 지금 계획을 담는다."""

    def __init__(self, message: str, current: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.current = current or {}


class PlanEditConflict(PlanConflict):
    """4.86.0 (ADR 086): 문단(칸) 단위 세 값 대조의 충돌. code: edit_conflict · target_gone. conflicts 는 세 값 목록."""

    def __init__(self, code: str, message: str, conflicts: Optional[list[dict[str, Any]]] = None,
                 current: Optional[dict[str, Any]] = None):
        super().__init__(message, current)
        self.code = code
        self.conflicts = conflicts or []


class _Stale(Exception):
    """읽은 뒤 저장하기 전에 다른 저장이 끼어들었다. 다시 읽고 다시 대조한다."""


STAGE_LABELS = {"title": "단계 이름", "goal": "목표", "stage_deliverable": "산출물", "handoff_criteria": "완료 기준",
                "owner_discipline": "담당 직군", "owner_email": "담당자", "due_date": "마감"}
HEADER_LABELS = {"deliverable_kind": "산출물 구분", "final_deliverable": "최종 산출물", "definition_of_done": "완료 기준",
                 "summary": "계획 요약"}


class PlanAIUnavailable(RuntimeError):
    """AI 재정리를 지금 쓸 수 없음 (503)."""


# ---------------------------------------------------------------- AI 초안 스키마 (Tier-B)
class PlanStageLLM(BaseModel):
    title: str = Field(description="단계 이름. 이 과제에 맞는 구체 작업 (예: 'GaN 보드 제작 및 발열 측정')")
    goal: str = Field(default="", description="단계 목표 1~2문장")
    stage_deliverable: str = Field(default="", description="이 단계가 끝날 때 나오는 산출물")
    handoff_criteria: str = Field(default="", description="완료 기준(다음 단계 전환 조건). 측정 가능한 기준")
    owner_discipline: Literal["planner", "hw", "fw", "me", "lead"] = Field(
        default="planner", description="주 담당 직군: planner 기획 · hw 회로 · fw 펌웨어 · me 기구 · lead 팀장")
    duration_days: int = Field(default=7, description="예상 소요 일수 (1~60)")


class PlanDraftLLM(BaseModel):
    summary: str = Field(default="", description="이 계획의 전체 흐름 2~3문장")
    definition_of_done: str = Field(default="", description="과제 종료 완료 기준 (최종 산출물 기준, 측정 가능하게)")
    stages: list[PlanStageLLM] = Field(description="맞춤 단계 3~7개, 순서대로")


PLAN_SYSTEM_PROMPT = """너는 이지템 선행연구팀(기획 · 회로 · 펌웨어 · 기구)의 과제 계획 설계자다.
과제의 최종 산출물에서 거꾸로 생각해, 이 과제에만 맞는 단계 3~7개를 만든다.
- 고정 템플릿(개요 → 리서치 → 설계 → 검증 → PPT)을 그대로 쓰지 말고, 필요 없는 단계는 빼고 필요한 단계는 넣는다.
- 각 단계: 구체 이름, 목표, 단계 산출물, 측정 가능한 완료 기준(다음 단계 전환 조건), 주 담당 직군, 예상 일수.
- 유형 산출물(보드 · 시제품 · 지그 등)이면 제작 · 측정 · 검증 단계를, 무형 산출물(보고서 · 특허 · 사양)이면 조사 · 분석 · 검토 단계를 중심에 둔다.
- 팀원 의견이 주어지면 합리적인 것은 반영하고, 서로 충돌하면 근거가 분명한 쪽을 택한다.
- 한국어로 짧고 분명하게 쓴다. 추정 수치에는 [추정]을 붙인다."""


def _clip(value: Any, key: str) -> str:
    text = str(value or "").strip()
    limit = _TEXT_LIMITS.get(key, 400)
    if key in ("goal", "definition_of_done", "summary"):  # 여러 줄 허용
        return text[:limit]
    return " ".join(text.split())[:limit]


def _due(value: Any) -> str:
    v = str(value or "").strip()
    if not v:
        return ""
    from .ops_store import normalize_due_date

    out = normalize_due_date(v)
    if not out:
        raise PlanError("마감일은 YYYY-MM-DD 형식이어야 합니다.")
    return out


def _discipline(value: Any) -> str:
    v = str(value or "").strip().lower()
    if v and v not in DISCIPLINES:
        raise PlanError(f"담당 직군은 {', '.join(DISCIPLINES)} 중 하나여야 합니다.")
    return v


def _email(value: Any) -> str:
    v = str(value or "").strip().lower()
    if v and ("@" not in v or len(v) > 200):
        raise PlanError("담당자 이메일 형식이 아닙니다.")
    return v


def clean_stage_fields(raw: dict[str, Any], *, partial: bool = False) -> dict[str, Any]:
    """사용자 · AI 입력을 저장 형식으로 정리한다. partial 이면 들어온 키만."""
    out: dict[str, Any] = {}
    for key in ("title", "goal", "stage_deliverable", "handoff_criteria"):
        if key in raw or not partial:
            out[key] = _clip(raw.get(key), key)
    if "owner_discipline" in raw or not partial:
        out["owner_discipline"] = _discipline(raw.get("owner_discipline"))
    if "owner_email" in raw or not partial:
        out["owner_email"] = _email(raw.get("owner_email"))
    if "due_date" in raw or not partial:
        out["due_date"] = _due(raw.get("due_date"))
    if "status" in raw:
        st = str(raw.get("status") or "todo")
        if st not in STAGE_STATUSES:
            raise PlanError(f"단계 상태는 {', '.join(STAGE_STATUSES)} 중 하나여야 합니다.")
        out["status"] = st
    if "title" in out and not out["title"]:
        raise PlanError("단계 이름이 필요합니다.")
    return out


def schedule_dates(durations: list[int], *, start: Optional[date] = None, target: str = "") -> list[str]:
    """단계별 예상 일수를 마감일로 바꾼다. 목표일이 있으면 그 날짜에 맞춰 비율로 나눈다."""
    start = start or today_kst()
    days = [max(1, min(60, int(d or 7))) for d in durations]
    if not days:
        return []
    end: Optional[date] = None
    if target:
        try:
            end = date.fromisoformat(target[:10])
        except ValueError:
            end = None
    if end is not None and end > start:
        span = (end - start).days
        total = sum(days)
        out, acc = [], 0
        for i, d in enumerate(days):
            acc += d
            when = end if i == len(days) - 1 else start + timedelta(days=max(1, round(span * acc / total)))
            out.append(when.isoformat())
        return out
    out, cur = [], start
    for d in days:
        cur = cur + timedelta(days=d)
        out.append(cur.isoformat())
    return out


# ---------------------------------------------------------------- 트랙 프리셋 (AI 없이 초안 · 기존 과제 전환)
_STAGE_PRESET: dict[str, dict[str, str]] = {
    "brief": {"title": "개요 · 근거 확정", "goal": "과제 목적 · 범위 · 1차 근거를 팀이 합의한다.",
              "stage_deliverable": "프로젝트 개요서", "handoff_criteria": "개요서 팀 검토 완료 · 미결 질문 정리",
              "owner_discipline": "planner"},
    "research": {"title": "심층 리서치", "goal": "선행 문헌 · 특허 · 시장 · 부품 근거를 모은다.",
                 "stage_deliverable": "근거 매트릭스 · 리서치 요약", "handoff_criteria": "핵심 질문별 검증 근거 확보",
                 "owner_discipline": "planner"},
    "design": {"title": "설계", "goal": "요구 사양을 설계안으로 구체화한다.", "stage_deliverable": "설계안 · BOM · 사양서",
               "handoff_criteria": "설계 검토 통과", "owner_discipline": "hw"},
    "verify": {"title": "검증", "goal": "시제품 · 시편으로 목표 성능을 측정한다.", "stage_deliverable": "시험 리포트",
               "handoff_criteria": "목표 사양 충족 여부 판정", "owner_discipline": "hw"},
    "result_ppt": {"title": "결과 보고", "goal": "결과를 정리해 보고한다.", "stage_deliverable": "결과 보고 PPT",
                   "handoff_criteria": "팀장 승인", "owner_discipline": "lead"},
}
_AGENT_DISCIPLINE = {"hw_eng": "hw", "fw_eng": "fw", "me_eng": "me", "planner": "planner"}


def preset_stages(track_type: str, final_deliverable: str = "") -> list[dict[str, Any]]:
    """기존 5단계 트랙을 맞춤 계획 단계로 옮긴다 (트랙 단계 이름 · 직군을 따른다)."""
    from .tracks import get_track

    track = get_track(track_type)
    out: list[dict[str, Any]] = []
    for st in track.stages:
        base = dict(_STAGE_PRESET.get(st.key, {"title": st.label, "owner_discipline": "planner"}))
        if st.key in ("design", "verify"):
            base["title"] = st.label.replace("·", " · ")
            for agent in st.agents:
                if agent in _AGENT_DISCIPLINE and agent != "planner":
                    base["owner_discipline"] = _AGENT_DISCIPLINE[agent]
                    break
        if st.key == "result_ppt" and final_deliverable:
            base["stage_deliverable"] = f"결과 보고 PPT · {final_deliverable}"[:400]
        out.append({**base, "duration_days": 7 if st.key != "brief" else 3})
    return out


# ---------------------------------------------------------------- 저장소
class PlanStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript(SCHEMA)
            cols = {r[1] for r in self._conn.execute("PRAGMA table_info(project_plan_comments)")}
            if "parent_id" not in cols:
                self._conn.execute("ALTER TABLE project_plan_comments ADD COLUMN parent_id TEXT NOT NULL DEFAULT ''")
            if "author_role" not in cols:
                self._conn.execute("ALTER TABLE project_plan_comments ADD COLUMN author_role TEXT NOT NULL DEFAULT 'member'")
            if "reactions_json" not in cols:
                self._conn.execute("ALTER TABLE project_plan_comments ADD COLUMN reactions_json TEXT NOT NULL DEFAULT '{}'")
            # 3.5.0: 의견 읽음 표시 (화면에 보인 순간 자동으로 남는다 · 누가 아직 안 읽었는지 보여 준다)
            self._conn.execute("CREATE TABLE IF NOT EXISTS project_plan_comment_reads ("
                               "comment_id TEXT NOT NULL, email TEXT NOT NULL, read_at TEXT NOT NULL, "
                               "PRIMARY KEY (comment_id, email))")
            # 3.5.0: 단계가 어디서 왔는지 (preset = 트랙 기본 틀, ai = AI 맞춤 초안 · 재정리, '' = 이전 기록)
            plan_cols = {r[1] for r in self._conn.execute("PRAGMA table_info(project_plans)")}
            if "origin" not in plan_cols:
                self._conn.execute("ALTER TABLE project_plans ADD COLUMN origin TEXT NOT NULL DEFAULT ''")

    # ------------------------------------------------------------ 저수준
    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def _one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    @retry_locked
    def _tx(self, statements: list[tuple[str, Any]], *changes: Target, guard: Optional[dict[str, Any]] = None) -> None:
        """여러 문장을 한 트랜잭션으로 (계획 헤더 · 단계 · 판본이 서로 어긋나지 않게). changes: 변경 이력에 남길 행.
        guard: 4.86.0 저장 시점 판 조건. 읽어 둔 계획이 저장하는 순간에도 그대로일 때만 쓴다(아니면 _Stale, 모두 되돌림)."""
        with self._lock, self._conn, tracking(self._conn, *changes):
            if guard is not None and self._conn.execute(
                    "UPDATE project_plans SET updated_at = updated_at WHERE plan_id = ? AND updated_at = ?",
                    (guard["plan_id"], guard["updated_at"])).rowcount == 0:
                raise _Stale()
            for sql, args in statements:
                self._conn.execute(sql, args if isinstance(args, dict) else tuple(args))

    # ------------------------------------------------------------ 읽기
    def header(self, project_id: str) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM project_plans WHERE project_id = ?", (project_id,))

    def stages(self, plan_id: str) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM project_plan_stages WHERE plan_id = ? ORDER BY seq", (plan_id,))

    def comments(self, plan_id: str) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM project_plan_comments WHERE plan_id = ? ORDER BY created_at", (plan_id,))
        reads: dict[str, list[dict[str, str]]] = {}
        for r in self._rows("SELECT r.comment_id, r.email, r.read_at FROM project_plan_comment_reads r "
                            "JOIN project_plan_comments c ON c.id = r.comment_id WHERE c.plan_id = ? ORDER BY r.read_at",
                            (plan_id,)):
            reads.setdefault(r["comment_id"], []).append({"email": r["email"], "at": r["read_at"]})
        for r in rows:
            r["read_by"] = reads.get(r["id"], [])
            r["resolved"] = bool(r["resolved"])
            r["parent_id"] = r.get("parent_id") or ""
            r["author_role"] = r.get("author_role") or "member"
            try:
                rx = json.loads(r.get("reactions_json") or "{}")
            except ValueError:
                rx = {}
            r["reactions"] = rx if isinstance(rx, dict) else {}
        return rows

    def revisions(self, plan_id: str) -> list[dict[str, Any]]:
        return self._rows("SELECT version, locked_by, locked_at FROM project_plan_revisions WHERE plan_id = ? "
                          "ORDER BY version DESC", (plan_id,))

    def revision(self, project_id: str, version: int) -> Optional[dict[str, Any]]:
        h = self.header(project_id)
        if not h:
            return None
        r = self._one("SELECT * FROM project_plan_revisions WHERE plan_id = ? AND version = ?", (h["plan_id"], version))
        if not r:
            return None
        return {"version": r["version"], "locked_by": r["locked_by"], "locked_at": r["locked_at"],
                "plan": json.loads(r["snapshot_json"])}

    def get(self, project_id: str) -> Optional[dict[str, Any]]:
        h = self.header(project_id)
        if not h:
            return None
        return {**h, "stages": self.stages(h["plan_id"]), "comments": self.comments(h["plan_id"]),
                "revisions": self.revisions(h["plan_id"])}

    def require(self, project_id: str) -> dict[str, Any]:
        h = self.header(project_id)
        if not h:
            raise PlanNotFound("이 과제에는 아직 맞춤 계획이 없습니다.")
        return h

    def stage(self, project_id: str, stage_id: str) -> dict[str, Any]:
        r = self._one("SELECT * FROM project_plan_stages WHERE stage_id = ? AND project_id = ?", (stage_id, project_id))
        if not r:
            raise PlanNotFound("단계를 찾을 수 없습니다.")
        return r

    def plan_ids_by_project(self) -> dict[str, str]:
        return {r["project_id"]: r["plan_id"] for r in self._rows("SELECT project_id, plan_id FROM project_plans", [])}

    # ------------------------------------------------------------ 쓰기 공통
    def _check_base(self, h: dict[str, Any], base: Optional[str]) -> None:
        if base and base != h["updated_at"]:
            raise PlanConflict("다른 사람이 먼저 계획을 고쳤습니다. 최신 계획을 다시 불러온 뒤 고쳐 주세요.",
                               self.get(h["project_id"]))

    def _structural(self, h: dict[str, Any], stamp: str) -> list[tuple[str, Any]]:
        """구조 변경: 확정본이면 다음 판본 개정 협의로 연다 (확정본 스냅숏은 revisions 에 남아 있다)."""
        if h["status"] == "locked":
            return [("UPDATE project_plans SET version = version + 1, status = 'reviewing', locked_by = '', "
                     "locked_at = '', updated_at = ? WHERE plan_id = ?", (stamp, h["plan_id"]))]
        status = "reviewing" if h["status"] == "draft" and h["version"] > 1 else h["status"]
        return [("UPDATE project_plans SET status = ?, updated_at = ? WHERE plan_id = ?", (status, stamp, h["plan_id"]))]

    def _stage_row(self, h: dict[str, Any], seq: int, fields: dict[str, Any], stamp: str) -> dict[str, Any]:
        return {"stage_id": f"st_{uuid.uuid4().hex[:12]}", "plan_id": h["plan_id"], "project_id": h["project_id"],
                "seq": seq, "title": fields.get("title", ""), "goal": fields.get("goal", ""),
                "stage_deliverable": fields.get("stage_deliverable", ""),
                "handoff_criteria": fields.get("handoff_criteria", ""),
                "owner_discipline": fields.get("owner_discipline", ""), "owner_email": fields.get("owner_email", ""),
                "due_date": fields.get("due_date", ""), "status": fields.get("status", "todo"),
                "linked_milestone_id": fields.get("linked_milestone_id", ""), "created_at": stamp, "updated_at": stamp}

    _INSERT_STAGE = ("INSERT INTO project_plan_stages(stage_id, plan_id, project_id, seq, title, goal, stage_deliverable, "
                     "handoff_criteria, owner_discipline, owner_email, due_date, status, linked_milestone_id, created_at, "
                     "updated_at) VALUES (:stage_id, :plan_id, :project_id, :seq, :title, :goal, :stage_deliverable, "
                     ":handoff_criteria, :owner_discipline, :owner_email, :due_date, :status, :linked_milestone_id, "
                     ":created_at, :updated_at)")

    # ------------------------------------------------------------ 만들기
    def create(self, project_id: str, *, deliverable_kind: str = "intangible", final_deliverable: str = "",
               definition_of_done: str = "", summary: str = "",
               stages: Optional[list[dict[str, Any]]] = None, origin: str = "") -> dict[str, Any]:
        if self.header(project_id):
            raise PlanConflict("이 과제에는 이미 계획이 있습니다.", self.get(project_id))
        if deliverable_kind not in KINDS:
            raise PlanError("최종 산출물 구분은 유형(tangible) 또는 무형(intangible)이어야 합니다.")
        rows = [clean_stage_fields(s) | ({"status": s["status"]} if s.get("status") in STAGE_STATUSES else {})
                for s in (stages or [])][:MAX_STAGES]
        stamp = now_iso()
        h = {"plan_id": f"plan_{uuid.uuid4().hex[:12]}", "project_id": project_id, "version": 1, "status": "draft",
             "deliverable_kind": deliverable_kind, "final_deliverable": _clip(final_deliverable, "final_deliverable"),
             "definition_of_done": _clip(definition_of_done, "definition_of_done"), "summary": _clip(summary, "summary"),
             "locked_by": "", "locked_at": "", "created_at": stamp, "updated_at": stamp,
             "origin": origin if origin in ("preset", "ai") else ""}
        stmts: list[tuple[str, Any]] = [(
            "INSERT INTO project_plans(plan_id, project_id, version, status, deliverable_kind, final_deliverable, "
            "definition_of_done, summary, locked_by, locked_at, created_at, updated_at, origin) VALUES (:plan_id, "
            ":project_id, :version, :status, :deliverable_kind, :final_deliverable, :definition_of_done, :summary, "
            ":locked_by, :locked_at, :created_at, :updated_at, :origin)", h)]
        stmts += [(self._INSERT_STAGE, self._stage_row(h, i + 1, f, stamp)) for i, f in enumerate(rows)]
        self._tx(stmts, WHOLE_PLAN.at(h["plan_id"]))
        return self.get(project_id)  # type: ignore[return-value]

    def replace_stages(self, project_id: str, stages: list[dict[str, Any]], *, summary: Optional[str] = None,
                       definition_of_done: Optional[str] = None, base: Optional[str] = None,
                       origin: Optional[str] = None) -> dict[str, Any]:
        """AI 초안 · 재정리 결과로 단계를 통째로 바꾼다. 같은 이름 단계는 진행 상태 · 마일스톤 연결 · 사람이 정한
        담당자를 이어 받는다 (3.5.0: AI 재정리가 지정된 담당자를 지우던 문제 수정)."""
        h = self.require(project_id)
        self._check_base(h, base)
        rows = [clean_stage_fields(s) for s in stages][:MAX_STAGES]
        if not rows:
            raise PlanError("단계가 하나 이상 필요합니다.")
        old = {s["title"]: s for s in self.stages(h["plan_id"])}
        stamp = now_iso()
        stmts = self._structural(h, stamp)
        stmts.append(("DELETE FROM project_plan_stages WHERE plan_id = ?", (h["plan_id"],)))
        used: set[str] = {t for t in (r["title"] for r in rows) if t in old}
        for i, f in enumerate(rows):
            prev = old.get(f["title"])
            if prev:
                f = {**f, "status": prev["status"], "linked_milestone_id": prev["linked_milestone_id"]}
                if prev.get("owner_email") and not f.get("owner_email"):
                    f["owner_email"] = prev["owner_email"]
            elif not f.get("owner_email"):
                # AI 가 단계 이름을 고쳐 쓴 경우: 첫 낱말이 같거나 같은 직군인 이전 단계의 담당자를 이어 받는다
                # (진행 상태 · 일정 연결은 이름이 같을 때만 잇는다)
                twin = _owner_twin(f, [s for t, s in old.items() if t not in used and s.get("owner_email")])
                if twin:
                    used.add(twin["title"])
                    f = {**f, "owner_email": twin["owner_email"]}
            stmts.append((self._INSERT_STAGE, self._stage_row(h, i + 1, f, stamp)))
        if origin in ("preset", "ai"):
            stmts.append(("UPDATE project_plans SET origin = ? WHERE plan_id = ?", (origin, h["plan_id"])))
        sets, args = [], []
        if summary is not None:
            sets.append("summary = ?")
            args.append(_clip(summary, "summary"))
        if definition_of_done is not None and definition_of_done.strip():
            sets.append("definition_of_done = ?")
            args.append(_clip(definition_of_done, "definition_of_done"))
        if sets:
            stmts.append((f"UPDATE project_plans SET {', '.join(sets)} WHERE plan_id = ?", (*args, h["plan_id"])))
        with change_log.by_ai() if origin == "ai" else nullcontext():
            self._tx(stmts, WHOLE_PLAN.at(h["plan_id"], verb="다시 정리" if old else "단계 구성"))
        return self.get(project_id)  # type: ignore[return-value]

    # ------------------------------------------------------------ 헤더 · 단계 편집 (구조 변경)
    def _clean_base(self, raw: Optional[dict[str, Any]], keys: Iterable[str]) -> dict[str, Any]:
        """편집 시작 값도 저장 형식으로 맞춰 대조한다(빈칸 · 길이 · 날짜 표기). 형식이 틀린 값은 글자 그대로 둔다."""
        out: dict[str, Any] = {}
        for k in keys:
            if raw is None or k not in raw:
                continue
            try:
                out[k] = (clean_stage_fields({k: raw[k]}, partial=True).get(k, raw[k]) if k in _STRUCT_FIELDS
                          else _clip(raw[k], k) if k != "deliverable_kind" else raw[k])
            except PlanError:
                out[k] = raw[k]
        return out

    def _merged(self, base_values: dict[str, Any], current: dict[str, Any], mine: dict[str, Any],
                labels: dict[str, str]) -> dict[str, Any]:
        from .edit_conflict import merge

        m = merge(self._clean_base(base_values, mine), current, mine, labels=labels)
        if m.conflicts:
            raise PlanEditConflict("edit_conflict", "다른 사람이 같은 문단을 먼저 고쳤습니다. 세 값을 비교해 주세요.", m.conflicts,
                                   None)
        return m.apply

    def update_header(self, project_id: str, fields: dict[str, Any], *, base: Optional[str] = None,
                      base_values: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """4.86.0: base_values(편집을 시작할 때 읽은 칸 값)가 오면 문단 단위로 대조한다. 다른 사람이 다른 문단 · 단계를
        고쳤어도 내 문단은 반영되고, 같은 문단을 다르게 고쳤으면 세 값을 돌려준다(PlanEditConflict)."""
        if "deliverable_kind" in fields and fields["deliverable_kind"] not in KINDS:
            raise PlanError("최종 산출물 구분은 유형(tangible) 또는 무형(intangible)이어야 합니다.")
        want: dict[str, Any] = {k: fields[k] for k in ("deliverable_kind",) if k in fields}
        want.update({k: _clip(fields[k], k) for k in ("final_deliverable", "definition_of_done", "summary") if k in fields})
        for _ in range(3):
            with self._lock:
                h = self.require(project_id)
                if base_values is None:
                    self._check_base(h, base)
                    sets = {k: v for k, v in want.items() if h.get(k) != v}
                else:
                    try:
                        sets = self._merged(base_values, h, want, HEADER_LABELS)
                    except PlanEditConflict as exc:
                        exc.current = self.get(project_id) or {}
                        raise
                if not sets:
                    return self.get(project_id)  # type: ignore[return-value]
                stamp = now_iso()
                stmts = self._structural(h, stamp)
                stmts.append((f"UPDATE project_plans SET {', '.join(f'{k} = ?' for k in sets)} WHERE plan_id = ?",
                              (*sets.values(), h["plan_id"])))
                try:
                    self._tx(stmts, PLAN.at(h["plan_id"]), guard=h)
                except _Stale:
                    continue
                return self.get(project_id)  # type: ignore[return-value]
        raise PlanConflict("저장하는 사이 계획이 계속 바뀌었습니다. 잠시 뒤 다시 저장해 주세요.", self.get(project_id))

    def add_stage(self, project_id: str, fields: dict[str, Any], *, after_seq: Optional[int] = None,
                  base: Optional[str] = None) -> dict[str, Any]:
        h = self.require(project_id)
        # 4.86.0 (ADR 086): 단계 더하기는 남의 기록을 덮지 않으므로 판이 달라도 받는다(의견 · 답글 추가와 같다). base 는 받기만 한다
        cur = self.stages(h["plan_id"])
        if len(cur) >= MAX_STAGES:
            raise PlanError(f"단계는 최대 {MAX_STAGES}개까지입니다.")
        f = clean_stage_fields(fields)
        f.pop("status", None)
        seq = len(cur) + 1 if after_seq is None else max(1, min(len(cur) + 1, int(after_seq) + 1))
        stamp = now_iso()
        stmts = self._structural(h, stamp)
        stmts.append(("UPDATE project_plan_stages SET seq = seq + 1 WHERE plan_id = ? AND seq >= ?", (h["plan_id"], seq)))
        row = self._stage_row(h, seq, f, stamp)
        stmts.append((self._INSERT_STAGE, row))
        self._tx(stmts, PLAN.at(h["plan_id"]), STAGE.at(row["stage_id"]))
        return self.get(project_id)  # type: ignore[return-value]

    def update_stage(self, project_id: str, stage_id: str, fields: dict[str, Any], *,
                     base: Optional[str] = None, base_values: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """4.86.0: base_values 가 오면 단계 안의 칸(목표 · 산출물 · 담당 …) 단위로 대조한다. 다른 사람이 그 단계를 지웠으면
        자동으로 되살리지 않는다(target_gone). 옮긴 단계는 번호로 찾으므로 그대로 반영된다."""
        f = {k: v for k, v in clean_stage_fields(fields, partial=True).items() if k in _STRUCT_FIELDS}
        for _ in range(3):
            with self._lock:
                h = self.require(project_id)
                try:
                    cur = self.stage(project_id, stage_id)
                except PlanNotFound:
                    if base_values is None:
                        raise
                    raise PlanEditConflict("target_gone", "고치던 단계를 다른 사람이 지웠습니다.", [], self.get(project_id))
                if base_values is None:
                    self._check_base(h, base)
                    changed = {k: v for k, v in f.items() if cur.get(k) != v}
                else:
                    try:
                        changed = self._merged(base_values, cur, f, STAGE_LABELS)
                    except PlanEditConflict as exc:
                        exc.current = self.get(project_id) or {}
                        raise
                if not changed:
                    return self.get(project_id)  # type: ignore[return-value]
                stamp = now_iso()
                stmts = self._structural(h, stamp)
                stmts.append((f"UPDATE project_plan_stages SET {', '.join(f'{k} = ?' for k in changed)}, updated_at = ? "
                              "WHERE stage_id = ?", (*changed.values(), stamp, stage_id)))
                try:
                    self._tx(stmts, PLAN.at(h["plan_id"]), STAGE.at(stage_id), guard=h)
                except _Stale:
                    continue
                return self.get(project_id)  # type: ignore[return-value]
        raise PlanConflict("저장하는 사이 계획이 계속 바뀌었습니다. 잠시 뒤 다시 저장해 주세요.", self.get(project_id))

    def delete_stage(self, project_id: str, stage_id: str, *, base: Optional[str] = None) -> tuple[dict[str, Any], str]:
        """(계획, 끊어진 마일스톤 id). 끊어진 마일스톤은 호출부가 정리한다."""
        h = self.require(project_id)
        self._check_base(h, base)
        cur = self.stage(project_id, stage_id)
        stamp = now_iso()
        stmts = self._structural(h, stamp)
        stmts.append(("DELETE FROM project_plan_stages WHERE stage_id = ?", (stage_id,)))
        stmts.append(("UPDATE project_plan_stages SET seq = seq - 1 WHERE plan_id = ? AND seq > ?", (h["plan_id"], cur["seq"])))
        stmts.append(("UPDATE project_plan_comments SET stage_id = '' WHERE stage_id = ?", (stage_id,)))
        self._tx(stmts, PLAN.at(h["plan_id"]), STAGE.at(stage_id))
        return self.get(project_id), cur["linked_milestone_id"]  # type: ignore[return-value]

    def move_stage(self, project_id: str, stage_id: str, direction: str, *, base: Optional[str] = None) -> dict[str, Any]:
        h = self.require(project_id)
        self._check_base(h, base)
        cur = self.stage(project_id, stage_id)
        if direction not in ("up", "down"):
            raise PlanError("이동 방향은 up 또는 down 입니다.")
        target = cur["seq"] - 1 if direction == "up" else cur["seq"] + 1
        other = self._one("SELECT stage_id FROM project_plan_stages WHERE plan_id = ? AND seq = ?", (h["plan_id"], target))
        if not other:
            return self.get(project_id)  # type: ignore[return-value]
        stamp = now_iso()
        stmts = self._structural(h, stamp)
        stmts.append(("UPDATE project_plan_stages SET seq = ?, updated_at = ? WHERE stage_id = ?", (target, stamp, stage_id)))
        stmts.append(("UPDATE project_plan_stages SET seq = ?, updated_at = ? WHERE stage_id = ?",
                      (cur["seq"], stamp, other["stage_id"])))
        self._tx(stmts, PLAN.at(h["plan_id"]), STAGE.at(stage_id, verb="순서 변경"))
        return self.get(project_id)  # type: ignore[return-value]

    # ------------------------------------------------------------ 진행 (판본을 올리지 않는다)
    def set_progress(self, project_id: str, stage_id: str, status: str) -> dict[str, Any]:
        self.require(project_id)
        self.stage(project_id, stage_id)
        if status not in STAGE_STATUSES:
            raise PlanError(f"단계 상태는 {', '.join(STAGE_STATUSES)} 중 하나여야 합니다.")
        self._tx([("UPDATE project_plan_stages SET status = ?, updated_at = ? WHERE stage_id = ?",
                   (status, now_iso(), stage_id))], STAGE.at(stage_id))
        return self.get(project_id)  # type: ignore[return-value]

    def handoff(self, project_id: str) -> tuple[dict[str, Any], Optional[dict[str, Any]], Optional[dict[str, Any]]]:
        """현재 집중 단계를 완료하고 다음 단계를 진행으로. (계획, 넘긴 단계, 받은 단계)"""
        h = self.require(project_id)
        stages = self.stages(h["plan_id"])
        cur = current_stage(stages)
        if cur is None:
            raise PlanError("넘길 단계가 없습니다. 모든 단계가 끝났습니다.")
        nxt = next((s for s in stages if s["seq"] > cur["seq"] and s["status"] != "done"), None)
        stamp = now_iso()
        stmts: list[tuple[str, Any]] = [("UPDATE project_plan_stages SET status = 'done', updated_at = ? WHERE stage_id = ?",
                                         (stamp, cur["stage_id"]))]
        if nxt:
            stmts.append(("UPDATE project_plan_stages SET status = 'active', updated_at = ? WHERE stage_id = ?",
                          (stamp, nxt["stage_id"])))
        self._tx(stmts, STAGE.at(cur["stage_id"]), *([STAGE.at(nxt["stage_id"])] if nxt else []))
        plan = self.get(project_id)
        moved = next((s for s in plan["stages"] if nxt and s["stage_id"] == nxt["stage_id"]), None)  # type: ignore[index]
        return plan, cur, moved  # type: ignore[return-value]

    def set_linked(self, stage_id: str, milestone_id: str) -> None:
        self._tx([("UPDATE project_plan_stages SET linked_milestone_id = ? WHERE stage_id = ?", (milestone_id, stage_id))])

    # ------------------------------------------------------------ 의견 (대댓글 · 읽음/확인 이모지 반응 · 팀장 구분)
    def add_comment(self, project_id: str, *, body: str, author_email: str, author_name: str = "",
                    author_role: str = "member", stage_id: str = "", parent_id: str = "",
                    resolved: bool = False) -> dict[str, Any]:
        """resolved=True 는 AI 재정리 기록처럼 답이 필요 없는 알림 의견(열린 의견 수에 넣지 않는다)."""
        h = self.require(project_id)
        text = (body or "").strip()[:2000]
        if not text:
            raise PlanError("의견 내용을 입력하세요.")
        if stage_id:
            self.stage(project_id, stage_id)
        pid_clean = (parent_id or "").strip()
        if pid_clean:
            parent = self._one("SELECT id, stage_id FROM project_plan_comments WHERE id=? AND plan_id=?", (pid_clean, h["plan_id"]))
            if not parent:
                raise PlanNotFound("원본 의견을 찾을 수 없습니다.")
            if not stage_id:
                stage_id = parent["stage_id"]
        role_val = "lead" if (author_role or "").strip().lower() == "lead" else "member"
        row = {"id": f"pc_{uuid.uuid4().hex[:12]}", "plan_id": h["plan_id"], "stage_id": stage_id,
               "parent_id": pid_clean, "author_email": (author_email or "").lower(),
               "author_name": (author_name or "")[:80], "author_role": role_val, "body": text,
               "reactions_json": "{}", "resolved": 1 if resolved else 0, "created_at": now_iso()}
        self._tx([("INSERT INTO project_plan_comments(id, plan_id, stage_id, parent_id, author_email, author_name, "
                   "author_role, body, reactions_json, resolved, created_at) "
                   "VALUES (:id, :plan_id, :stage_id, :parent_id, :author_email, :author_name, :author_role, :body, "
                   ":reactions_json, :resolved, :created_at)", row)],
                 *([] if row["author_email"] == AI_AUTHOR else [COMMENT.at(row["id"], project_id=project_id)]))
        if pid_clean and row["author_email"]:  # 답글을 단 사람은 원래 의견을 읽은 것
            self.mark_read(project_id, [pid_clean], row["author_email"])
        return {**row, "resolved": bool(resolved), "reactions": {}}

    def toggle_comment_reaction(
        self, project_id: str, comment_id: str, *, emoji: str, user_email: str, user_name: str = ""
    ) -> dict[str, Any]:
        h = self.require(project_id)
        em_icon = (emoji or "👀").strip()
        if em_icon not in ("👀", "✅", "👍"):
            raise PlanError("지원하는 반응 이모지는 👀(읽음), ✅(확인), 👍(동의)입니다.")
        r = self._one("SELECT id, reactions_json FROM project_plan_comments WHERE id=? AND plan_id=?", (comment_id, h["plan_id"]))
        if not r:
            raise PlanNotFound("의견을 찾을 수 없습니다.")
        try:
            rx = json.loads(r.get("reactions_json") or "{}")
        except ValueError:
            rx = {}
        if not isinstance(rx, dict):
            rx = {}
        cur_list = rx.get(em_icon) if isinstance(rx.get(em_icon), list) else []
        ue = (user_email or "local").strip().lower()
        un = (user_name or ue.split("@")[0]).strip()[:60]
        exists = any((x.get("email") or "").lower() == ue for x in cur_list if isinstance(x, dict))
        if exists:
            cur_list = [x for x in cur_list if isinstance(x, dict) and (x.get("email") or "").lower() != ue]
        else:
            cur_list.append({"email": ue, "name": un})
        if cur_list:
            rx[em_icon] = cur_list
        else:
            rx.pop(em_icon, None)
        self._tx([("UPDATE project_plan_comments SET reactions_json=? WHERE id=?",
                   (json.dumps(rx, ensure_ascii=False), comment_id))])
        self.mark_read(project_id, [comment_id], ue)  # 반응을 남겼으면 읽은 것
        return self.get(project_id)  # type: ignore[return-value]

    def mark_read(self, project_id: str, comment_ids: Iterable[str], email: str) -> int:
        """화면에 보인 의견을 읽음으로 남긴다. 내가 쓴 의견 · 이 계획에 없는 의견은 건너뛴다."""
        h = self.require(project_id)
        e = (email or "").strip().lower()
        ids = [str(i) for i in comment_ids if i][:200]
        if not e or not ids:
            return 0
        rows = self._rows(f"SELECT id FROM project_plan_comments WHERE plan_id = ? AND lower(author_email) != ? "
                          f"AND id IN ({','.join('?' * len(ids))})", (h["plan_id"], e, *ids))
        stamp = now_iso()
        stmts = [("INSERT OR IGNORE INTO project_plan_comment_reads(comment_id, email, read_at) VALUES (?, ?, ?)",
                  (r["id"], e, stamp)) for r in rows]
        if stmts:
            self._tx(stmts)
        return len(stmts)

    def resolve_comment(self, project_id: str, comment_id: str, resolved: bool = True) -> dict[str, Any]:
        h = self.require(project_id)
        r = self._one("SELECT id FROM project_plan_comments WHERE id = ? AND plan_id = ?", (comment_id, h["plan_id"]))
        if not r:
            raise PlanNotFound("의견을 찾을 수 없습니다.")
        self._tx([("UPDATE project_plan_comments SET resolved = ? WHERE id = ?", (1 if resolved else 0, comment_id))],
                 COMMENT.at(comment_id, project_id=project_id))
        return self.get(project_id)  # type: ignore[return-value]

    def resolve_many(self, plan_id: str, ids: list[str]) -> None:
        """AI 재정리에 쓰인 의견 정리. 재정리 한 줄이 이미 이력에 있으므로 의견마다의 줄은 자동 변경으로 남긴다."""
        if ids:
            pid = (self._one("SELECT project_id FROM project_plans WHERE plan_id = ?", (plan_id,)) or {}).get("project_id", "")
            with change_log.derived("AI 재정리에 쓰임"):
                self._tx([("UPDATE project_plan_comments SET resolved = 1 WHERE plan_id = ? AND id = ?", (plan_id, i))
                          for i in ids], *(COMMENT.at(i, project_id=pid) for i in ids))

    # ------------------------------------------------------------ 확정
    def lock(self, project_id: str, *, actor: str, base: Optional[str] = None) -> dict[str, Any]:
        h = self.require(project_id)
        self._check_base(h, base)
        if h["status"] == "locked":
            raise PlanConflict(f"이미 v{h['version']}로 확정된 계획입니다.", self.get(project_id))
        stages = self.stages(h["plan_id"])
        if not stages:
            raise PlanError("단계가 하나 이상 있어야 확정할 수 있습니다.")
        if not h["final_deliverable"].strip():
            raise PlanError("최종 산출물을 적어야 확정할 수 있습니다.")
        stamp = now_iso()
        stmts: list[tuple[str, Any]] = []
        changes = [PLAN.at(h["plan_id"], verb="확정")]
        if not any(s["status"] in ("active", "blocked") for s in stages):
            first = next((s for s in stages if s["status"] != "done"), None)
            if first:
                changes.append(STAGE.at(first["stage_id"]))
                stmts.append(("UPDATE project_plan_stages SET status = 'active', updated_at = ? WHERE stage_id = ?",
                              (stamp, first["stage_id"])))
        stmts.append(("UPDATE project_plans SET status = 'locked', locked_by = ?, locked_at = ?, updated_at = ? "
                      "WHERE plan_id = ?", ((actor or "").lower(), stamp, stamp, h["plan_id"])))
        self._tx(stmts, *changes)
        plan = self.get(project_id)
        snap = {k: plan[k] for k in ("plan_id", "project_id", "version", "deliverable_kind", "final_deliverable",  # type: ignore[index]
                                     "definition_of_done", "summary")}
        # 4.20.0: stage_id 가 있어야 다음 개정 때 이름을 고친 단계도 같은 단계로 비교한다 (이전 스냅숏에는 없다)
        snap["stages"] = [{k: s[k] for k in ("stage_id", "seq", "title", "goal", "stage_deliverable", "handoff_criteria",
                                             "owner_discipline", "owner_email", "due_date")} for s in plan["stages"]]  # type: ignore[index]
        self._tx([("INSERT OR REPLACE INTO project_plan_revisions(plan_id, version, snapshot_json, locked_by, locked_at) "
                   "VALUES (?,?,?,?,?)", (h["plan_id"], plan["version"], json.dumps(snap, ensure_ascii=False),  # type: ignore[index]
                                          (actor or "").lower(), stamp))])
        return self.get(project_id)  # type: ignore[return-value]

    # ------------------------------------------------------------ 팀원별 (Phase 3 내 업무 데스크)
    def team_risks(self, until: str):
        return self._rows(
            "SELECT s.stage_id,s.project_id,s.title,s.status,s.due_date FROM project_plan_stages s "
            "JOIN project_plans p ON p.plan_id=s.plan_id WHERE p.status='locked' AND "
            "(s.status='blocked' OR (s.status='active' AND s.due_date<>'' AND s.due_date<=?)) "
            "ORDER BY s.due_date,s.stage_id", (until,))

    def active_stages_for(self, email: str, project_ids: Optional[set[str]] = None) -> list[dict[str, Any]]:
        e = (email or "").strip().lower()
        if not e:
            return []
        rows = self._rows(
            "SELECT s.*, p.version, p.status AS plan_status, p.final_deliverable FROM project_plan_stages s "
            "JOIN project_plans p ON p.plan_id = s.plan_id WHERE lower(s.owner_email) = ? AND s.status IN ('active', 'blocked') "
            "AND (p.status = 'locked' OR p.version > 1) ORDER BY CASE WHEN s.due_date = '' THEN 1 ELSE 0 END, s.due_date",
            (e,))
        return [r for r in rows if project_ids is None or r["project_id"] in project_ids]

    def stages_owned(self, email: str, project_ids: set[str]) -> list[dict[str, Any]]:
        """Engine 4.13.0 주간보고 근거: 이 사람이 담당인 모든 단계(상태 무관). 계획 판본은 따지지 않는다."""
        e = (email or "").strip().lower()
        if not e or not project_ids:
            return []
        rows = self._rows("SELECT s.stage_id, s.project_id, s.title, s.stage_deliverable, s.status, s.due_date, "
                          "s.updated_at FROM project_plan_stages s WHERE lower(s.owner_email) = ? ORDER BY s.updated_at DESC",
                          (e,))
        return [r for r in rows if r["project_id"] in project_ids]

    def official_stages(self, project_ids: set[str]) -> list[dict[str, Any]]:
        """Platform 4.87.0 팀장 화면(5.0 단위 12): 합의(잠금)했거나 고친 판본 계획의 단계만. 담당 · 기한 · 상태 · 마지막 변경."""
        if not project_ids:
            return []
        rows = self._rows("SELECT s.stage_id, s.project_id, s.seq, s.title, s.stage_deliverable, s.owner_email, s.owner_discipline, "
                          "s.status, s.due_date, s.updated_at FROM project_plan_stages s JOIN project_plans p ON p.plan_id = s.plan_id "
                          "WHERE (p.status = 'locked' OR p.version > 1) ORDER BY s.project_id, s.seq")
        return [r for r in rows if r["project_id"] in project_ids]

    def projects_with_owner(self, email: str) -> set[str]:
        """Engine 3.2.0 내 업무 데스크: 내가 어느 단계든 담당으로 들어간 계획의 과제."""
        e = (email or "").strip().lower()
        if not e:
            return set()
        return {r["project_id"] for r in self._rows(
            "SELECT DISTINCT p.project_id FROM project_plan_stages s JOIN project_plans p ON p.plan_id = s.plan_id "
            "WHERE lower(s.owner_email) = ?", (e,))}


def current_stage(stages: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """현재 집중 단계: 진행 · 막힘 중 가장 앞, 없으면 첫 미완료 단계."""
    live = [s for s in stages if s["status"] in ("active", "blocked")]
    if live:
        return min(live, key=lambda s: s["seq"])
    return next((s for s in stages if s["status"] != "done"), None)


def _owner_twin(new: dict[str, Any], candidates: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """이름이 바뀐 단계의 이전 짝: 첫 낱말(2글자 이상)이 같은 단계 → 같은 담당 직군이 하나뿐인 단계."""
    def head(t: str) -> str:
        w = re.split(r"[\s·,/()\-]+", (t or "").strip())
        return w[0] if w and len(w[0]) >= 2 else ""

    h = head(new.get("title", ""))
    if h:
        for c in candidates:
            if head(c["title"]) == h:
                return c
    disc = new.get("owner_discipline") or ""
    same = [c for c in candidates if disc and c.get("owner_discipline") == disc]
    return same[0] if len(same) == 1 else None


def plan_is_agreed(h: dict[str, Any]) -> bool:
    """확정본이 한 번이라도 있으면(지금 확정 상태이거나 v2 이상 개정 협의 중) 진행 기준으로 쓴다."""
    return h.get("status") == "locked" or int(h.get("version") or 1) > 1


# ---------------------------------------------------------------- 계획 설계기 (엔진 연결)
class PlanArchitect:
    def __init__(self, engine: Any):
        self.engine = engine
        self.settings = engine.settings
        self.store = PlanStore(engine.settings.db_path)

    # ------------------------------------------------------------ 사람 이름
    def _people(self, emails: Iterable[str]) -> dict[str, str]:
        try:
            return self.engine.ops.people(emails)
        except Exception:  # noqa: BLE001
            return {e: e.split("@")[0] for e in emails if e}

    def decorate(self, plan: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        """화면용: 담당자 이름 · 상태 이름 · 지금 단계 표시."""
        if not plan:
            return None
        audience = self.audience(plan)
        names = self._people([s["owner_email"] for s in plan["stages"]] + [plan.get("locked_by", "")]
                             + [r["locked_by"] for r in plan["revisions"]] + [c["author_email"] for c in plan["comments"]]
                             + [r["email"] for c in plan["comments"] for r in c.get("read_by", [])] + sorted(audience))
        cur = current_stage(plan["stages"])
        stages = [{**s, "owner_name": names.get(s["owner_email"], "") if s["owner_email"] else "",
                   "status_label": STAGE_STATUS_LABELS.get(s["status"], s["status"]),
                   "discipline_label": DISCIPLINE_LABELS.get(s["owner_discipline"], ""),
                   "is_current": bool(cur and s["stage_id"] == cur["stage_id"])} for s in plan["stages"]]
        def receipts(c: dict[str, Any]) -> dict[str, Any]:
            if c["author_email"] == AI_AUTHOR:
                return {"read_by": [], "unread_names": []}
            readers = {r["email"] for r in c.get("read_by", [])}
            return {"read_by": [{**r, "name": names.get(r["email"], r["email"].split("@")[0])} for r in c.get("read_by", [])],
                    "unread_names": [names.get(e, e.split("@")[0]) for e in sorted(audience)
                                     if e not in readers and e != c["author_email"]]}

        comments = [{**c, "author_name": c["author_name"] or names.get(c["author_email"], ""), **receipts(c)}
                    for c in plan["comments"]]
        return {**plan, "stages": stages, "comments": comments,
                "revisions": [{**r, "locked_by_name": names.get(r["locked_by"], "")} for r in plan["revisions"]],
                "status_label": PLAN_STATUS_LABELS.get(plan["status"], plan["status"]),
                "origin": plan.get("origin") or "",
                "origin_label": ORIGIN_LABELS.get(plan.get("origin") or "", ""),
                "kind_label": KIND_LABELS.get(plan["deliverable_kind"], ""),
                "locked_by_name": names.get(plan.get("locked_by", ""), "") if plan.get("locked_by") else "",
                "open_comments": sum(1 for c in plan["comments"] if not c["resolved"]),
                "agreed": plan_is_agreed(plan)}

    def audience(self, plan: dict[str, Any]) -> set[str]:
        """의견을 읽어야 할 사람: 과제 PM · 단계 담당 · 의견을 단 사람 (AI 기록 제외)."""
        people = {s["owner_email"] for s in plan["stages"] if s.get("owner_email")}
        people |= {c["author_email"] for c in plan["comments"] if c.get("author_email") and c["author_email"] != AI_AUTHOR}
        collab = getattr(self.engine, "collab", None)
        if collab is not None:
            try:
                pm = collab.get_pm(plan["project_id"]).get("pm_email") or ""
                if pm:
                    people.add(pm.lower())
            except Exception:  # noqa: BLE001
                pass
        return {e.lower() for e in people if e and "@" in e}

    def get(self, project_id: str) -> Optional[dict[str, Any]]:
        return self.decorate(self.store.get(project_id))

    # ------------------------------------------------------------ GPS
    def gps(self, project_id: str) -> Optional[dict[str, Any]]:
        h = self.store.header(project_id)
        if not h:
            return None
        stages = self.store.stages(h["plan_id"])
        cur = current_stage(stages)
        nxt = next((s for s in stages if cur and s["seq"] > cur["seq"] and s["status"] != "done"), None)
        names = self._people([s["owner_email"] for s in (cur, nxt) if s and s["owner_email"]])

        def brief(s: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
            if not s:
                return None
            return {"stage_id": s["stage_id"], "seq": s["seq"], "title": s["title"], "status": s["status"],
                    "owner_email": s["owner_email"], "owner_name": names.get(s["owner_email"], "") if s["owner_email"] else "",
                    "owner_discipline": s["owner_discipline"],
                    "discipline_label": DISCIPLINE_LABELS.get(s["owner_discipline"], ""),
                    "due_date": s["due_date"], "goal": s["goal"], "stage_deliverable": s["stage_deliverable"],
                    "handoff_criteria": s["handoff_criteria"]}

        done = sum(1 for s in stages if s["status"] == "done")
        return {"plan_id": h["plan_id"], "version": h["version"], "status": h["status"],
                "status_label": PLAN_STATUS_LABELS.get(h["status"], h["status"]), "agreed": plan_is_agreed(h),
                "deliverable_kind": h["deliverable_kind"], "kind_label": KIND_LABELS.get(h["deliverable_kind"], ""),
                "final_deliverable": h["final_deliverable"], "definition_of_done": h["definition_of_done"],
                "total": len(stages), "done": done, "position": cur["seq"] if cur else len(stages),
                "all_done": bool(stages) and cur is None, "current": brief(cur), "next": brief(nxt),
                "updated_at": h["updated_at"]}

    def gps_text(self, project_id: str) -> str:
        """모든 에이전트 프롬프트 맨 앞에 넣는 <current_plan_gps> 블록. 합의된(확정본이 있는) 계획만."""
        try:
            g = self.gps(project_id)
        except Exception:  # noqa: BLE001
            log.warning("계획 GPS 계산 실패", exc_info=True)
            return ""
        if not g or not g["agreed"] or not g["total"]:
            return ""

        def who(s: dict[str, Any]) -> str:
            name = s["owner_name"] or s["discipline_label"] or "담당 미정"
            if s["owner_name"] and s["discipline_label"]:
                name += f"({s['discipline_label']})"
            return name

        lines = [f"최종 산출물({g['kind_label']}): {g['final_deliverable'] or '미기재'}"]
        if g["definition_of_done"]:
            lines.append(f"완료 기준: {g['definition_of_done']}")
        if g["status"] != "locked":
            lines.append(f"계획 상태: v{g['version']} 개정 협의 중 (아래는 지금 진행 중인 단계)")
        if g["all_done"]:
            lines.append(f"현재 위치: 전체 {g['total']}단계 완료. 최종 산출물 마무리 · 보고만 남았다.")
        elif g["current"]:
            c = g["current"]
            lines.append(f"현재 위치: {c['seq']}/{g['total']}단계 · {c['title']} · 담당 {who(c)}"
                         + (f" · 마감 {c['due_date']}" if c["due_date"] else "")
                         + (" · 막힘" if c["status"] == "blocked" else ""))
            if c["goal"]:
                lines.append(f"단계 목표: {c['goal']}")
            if c["stage_deliverable"]:
                lines.append(f"이 단계 산출물: {c['stage_deliverable']}")
            if c["handoff_criteria"]:
                lines.append(f"완료 기준(다음 단계 전환 조건): {c['handoff_criteria']}")
            if g["next"]:
                lines.append(f"다음 단계: {g['next']['seq']}단계 · {g['next']['title']} · 담당 {who(g['next'])}")
        lines.append("지침: 현재 단계 목표와 완료 기준(다음 단계 전환 조건)에 맞는 작업을 우선한다. 요청이 현재 단계 범위를 벗어나면 그 사실을 한 줄로 밝히고 진행한다.")
        return "<current_plan_gps>\n" + "\n".join(lines) + "\n</current_plan_gps>"

    def active_stages_for(self, email: str, project_ids: Optional[set[str]] = None) -> list[dict[str, Any]]:
        return self.store.active_stages_for(email, project_ids)

    # ------------------------------------------------------------ 일정 · 달력 동기화
    def sync_milestones(self, project_id: str, *, actor: str = "") -> dict[str, Any]:
        """합의된 계획의 단계 마감을 milestones_and_meetings 에 반영한다 (linked_milestone_id 로 upsert)."""
        with change_log.derived("확정한 계획에 맞춤"):
            return self._sync_milestones(project_id, actor)

    def _sync_milestones(self, project_id: str, actor: str) -> dict[str, Any]:
        h = self.store.header(project_id)
        if not h or not plan_is_agreed(h):
            return {"synced": 0, "dismissed": 0, "skipped": True}
        ops = self.engine.ops
        stages = self.store.stages(h["plan_id"])
        keep: set[str] = set()
        synced = dismissed = 0
        for s in stages:
            linked = s["linked_milestone_id"]
            if not s["due_date"]:
                if linked and ops.get_item(linked):
                    ops.upsert_item(item_type="milestone", item_id=linked, title="", project_id=project_id,
                                    status="dismissed", actor=actor)
                    dismissed += 1
                    self.store.set_linked(s["stage_id"], "")
                continue
            notes = (f"{MILESTONE_MARK} v{h['version']} {s['seq']}단계\n산출물: {s['stage_deliverable'] or '-'}\n"
                     f"완료 기준(다음 단계 전환 조건): {s['handoff_criteria'] or '-'}")
            try:
                item = ops.upsert_item(item_type="milestone", item_id=linked or None,
                                       title=f"{s['seq']}단계 · {s['title']}"[:120], project_id=project_id,
                                       owner_discipline=s["owner_discipline"], owner_email=s["owner_email"],
                                       due_date=s["due_date"], status=_ITEM_STATUS[s["status"]],
                                       agenda_or_notes=notes, source="manual", actor=actor)
            except Exception:  # noqa: BLE001
                log.warning("계획 마일스톤 동기화 실패 (%s)", s["stage_id"], exc_info=True)
                continue
            keep.add(item["id"])
            synced += 1
            if item["id"] != linked:
                self.store.set_linked(s["stage_id"], item["id"])
        # 계획에서 빠진 단계의 마일스톤은 지우지 않고 「취소」로 남긴다 (달력 기록 보존)
        try:
            for it in ops.list_items(project_id=project_id, item_type="milestone", statuses=("open", "in_progress")):
                if it["id"] not in keep and str(it.get("agenda_or_notes") or "").startswith(MILESTONE_MARK):
                    ops.upsert_item(item_type="milestone", item_id=it["id"], title="", project_id=project_id,
                                    status="dismissed", actor=actor)
                    dismissed += 1
        except Exception:  # noqa: BLE001
            log.warning("계획 마일스톤 정리 실패", exc_info=True)
        return {"synced": synced, "dismissed": dismissed, "skipped": False}

    def dismiss_milestone(self, milestone_id: str, project_id: str, actor: str = "") -> None:
        if not milestone_id:
            return
        try:
            if self.engine.ops.get_item(milestone_id):
                with change_log.derived("확정한 계획에 맞춤"):
                    self.engine.ops.upsert_item(item_type="milestone", item_id=milestone_id, title="",
                                                project_id=project_id, status="dismissed", actor=actor)
        except Exception:  # noqa: BLE001
            log.warning("마일스톤 정리 실패", exc_info=True)

    # ------------------------------------------------------------ AI 초안 · 재정리
    def _record_usage(self, project_id: str, usage: dict[str, Any], label: str, email: str, elapsed_ms: int) -> None:
        mock = bool(getattr(self.settings, "mock_llm", False))
        try:
            self.engine.telemetry.record_event({
                "run_id": f"plan-{uuid.uuid4().hex[:12]}", "project_id": project_id, "agent_id": "plan_architect",
                "status": "completed", "message": label, "provider": usage.get("provider", ""),
                "model": f"mock:{usage.get('model', '')}" if mock else usage.get("model", ""),
                "input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0),
                "billed_to": usage.get("billed_to") or "team", "data": {"requester": email, "elapsed_ms": elapsed_ms},
                **({"cost_usd": 0.0} if mock else {})})
        except Exception:  # noqa: BLE001
            log.warning("계획 비용 기록 실패", exc_info=True)

    async def _ask_llm(self, user_prompt: str, *, email: str) -> tuple[PlanDraftLLM, dict[str, Any]]:
        from .llm_clients import requester_scope

        provider = self.settings.resolve_provider("claude")
        model = self.settings.model_for(provider)
        with requester_scope(email):  # 실제 작업 경로: 요청자 개인 구독 → 개인 키 → 팀 공용 주 모델
            return await self.engine.llm.generate_structured(provider, model, PLAN_SYSTEM_PROMPT, user_prompt, PlanDraftLLM)

    def _context(self, project_id: str) -> dict[str, Any]:
        try:
            project = self.engine.bb.get_project(project_id)
            name = project.project_name
        except Exception:  # noqa: BLE001
            name = project_id
        meta: dict[str, Any] = {}
        try:
            meta = self.engine.ax.project_meta(project_id)
        except Exception:  # noqa: BLE001
            pass
        brief = meta.get("brief") or {}
        return {"name": name, "track_type": meta.get("track_type") or brief.get("recommended_track") or "integrated_poc",
                "purpose": brief.get("purpose", ""), "brief_deliverable": brief.get("final_deliverable", ""),
                "brief": brief}

    def _brief_block(self, project_id: str) -> str:
        """3.5.0: 계획 AI 가 개요서 전체 흐름(필요성 · 목적 · 산출물 · 핵심 기술 · 작업 묶음)과 팀 입력물을 본다."""
        b = self._context(project_id)["brief"]
        lines: list[str] = []
        for key, label in (("title", "과제명"), ("necessity", "필요성"), ("purpose", "목적"),
                           ("final_deliverable", "최종 산출물"), ("core_technologies", "핵심 기술"),
                           ("materials_parts", "재료 · 부품"), ("total_weeks", "전체 기간(주)")):
            v = b.get(key)
            if isinstance(v, list):
                v = ", ".join(str(x) for x in v[:8])
            if v not in (None, "", 0):
                lines.append(f"- {label}: {str(v)[:500]}")
        wps = [w for w in (b.get("work_packages") or []) if isinstance(w, dict)][:10]
        if wps:
            lines.append("- 작업 묶음: " + "; ".join(
                f"{w.get('name', '')}({w.get('discipline') or '공통'}, {w.get('duration_weeks', '?')}주)" for w in wps))
        out = ("<project_brief>\n" + "\n".join(lines) + "\n</project_brief>") if lines else ""
        collab = getattr(self.engine, "collab", None)
        if collab is not None:
            try:
                inputs = collab.inputs_prompt_block(project_id)
            except Exception:  # noqa: BLE001
                inputs = ""
            if inputs:
                out = (out + "\n" + inputs).strip()
        return out

    @staticmethod
    def _stages_from_llm(out: PlanDraftLLM, target_date: str) -> list[dict[str, Any]]:
        items = [s for s in out.stages if s.title.strip()][:7]
        dates = schedule_dates([s.duration_days for s in items], target=target_date)
        return [{"title": s.title, "goal": s.goal, "stage_deliverable": s.stage_deliverable,
                 "handoff_criteria": s.handoff_criteria, "owner_discipline": s.owner_discipline, "due_date": d}
                for s, d in zip(items, dates)]

    async def generate_draft_plan(self, project_id: str, *, purpose: str = "", references: str = "", target_date: str = "",
                           email: str = "") -> dict[str, Any]:
        """맞춤 단계 초안. AI 실패 · 키 없음이면 트랙 프리셋(0 토큰). {stages, summary, definition_of_done, mode}"""
        h = self.store.require(project_id)
        ctx = self._context(project_id)
        prompt = "\n".join([
            f"<project name=\"{ctx['name']}\" />",
            f"<purpose>{(purpose or ctx['purpose'])[:1500]}</purpose>",
            f"<final_deliverable kind=\"{KIND_LABELS.get(h['deliverable_kind'], '')}\">{h['final_deliverable']}</final_deliverable>",
            f"<target_date>{target_date or '미정'}</target_date>",
            f"<references>{references[:3000]}</references>" if references.strip() else "",
            self._brief_block(project_id),
            "이 과제의 맞춤 단계 계획 초안을 만들어라."])
        started = time.monotonic()
        try:
            out, usage = await self._ask_llm(prompt, email=email)
            stages = self._stages_from_llm(out, target_date)
            if len(stages) < 2:
                raise ValueError("단계가 너무 적습니다")
            self._record_usage(project_id, usage, "과제 계획 초안", email, int((time.monotonic() - started) * 1000))
            return {"stages": stages, "summary": out.summary, "definition_of_done": out.definition_of_done, "mode": "llm",
                    "origin": "ai"}
        except Exception as exc:  # noqa: BLE001
            log.info("계획 초안 AI 실패 → 트랙 프리셋 (%s)", exc)
        preset = preset_stages(ctx["track_type"], h["final_deliverable"])
        dates = schedule_dates([p.pop("duration_days", 7) for p in preset], target=target_date)
        for p, d in zip(preset, dates):
            p["due_date"] = d
        return {"stages": preset, "summary": "", "mode": "preset", "origin": "preset",
                "definition_of_done": h["definition_of_done"] or (f"{h['final_deliverable']} 완성 · 팀장 승인"
                                                                  if h["final_deliverable"] else "")}

    async def revise_with_comments(self, project_id: str, *, email: str, instruction: str = "",
                                   use_comments: bool = True, note: str = "") -> dict[str, Any]:
        """해결 안 된 팀원 의견(+ 지시)을 반영해 계획을 다시 짠다. 확정본이면 다음 판본 개정 협의로 연다.
        3.5.0: 개요서 · 입력물을 함께 보고, use_comments=False 면 의견은 건드리지 않는다(개요서 변경 자동 재정리)."""
        plan = self.store.get(project_id)
        if not plan:
            raise PlanNotFound("이 과제에는 아직 맞춤 계획이 없습니다.")
        open_comments = [c for c in plan["comments"] if not c["resolved"]] if use_comments else []
        instruction = (instruction or "").strip()[:600]
        if not open_comments and not instruction:
            raise PlanError("반영할 의견이 없습니다. 단계에 의견을 먼저 남기거나 지시를 적어 주세요.")
        titles = {s["stage_id"]: f"{s['seq']}단계 · {s['title']}" for s in plan["stages"]}
        current = [{"seq": s["seq"], "title": s["title"], "goal": s["goal"], "stage_deliverable": s["stage_deliverable"],
                    "handoff_criteria": s["handoff_criteria"], "owner_discipline": s["owner_discipline"],
                    "due_date": s["due_date"], "status": s["status"]} for s in plan["stages"]]
        prompt = "\n".join([
            f"<final_deliverable kind=\"{KIND_LABELS.get(plan['deliverable_kind'], '')}\">{plan['final_deliverable']}</final_deliverable>",
            f"<definition_of_done>{plan['definition_of_done']}</definition_of_done>",
            "<current_plan>" + json.dumps(current, ensure_ascii=False) + "</current_plan>",
            "<team_comments>" + "\n".join(
                f"- [{titles.get(c['stage_id'], '전체')}] {c['author_name'] or c['author_email']}: {c['body']}"
                for c in open_comments) + "</team_comments>",
            f"<instruction>{instruction}</instruction>" if instruction else "",
            self._brief_block(project_id),
            "팀 의견과 지시, 최신 개요서를 반영해 계획 전체를 다시 정리하라. 개요서의 목적 · 최종 산출물 · 작업 묶음과 "
            "단계 흐름이 맞아야 한다. 이미 완료(done)된 단계는 이름을 바꾸지 말고 그대로 두라."])
        started = time.monotonic()
        try:
            out, usage = await self._ask_llm(prompt, email=email)
        except Exception as exc:  # noqa: BLE001
            raise PlanAIUnavailable("AI 재정리를 지금 쓸 수 없습니다. 단계를 직접 고쳐 주세요.") from exc
        target = max((s["due_date"] for s in plan["stages"] if s["due_date"]), default="")
        stages = self._stages_from_llm(out, target)
        if not stages:
            raise PlanAIUnavailable("AI 가 단계를 만들지 못했습니다. 단계를 직접 고쳐 주세요.")
        # 마감일은 기존 같은 이름 단계 값을 우선 유지한다 (사람이 정한 날짜를 AI 가 덮지 않게)
        old_due = {s["title"]: s["due_date"] for s in plan["stages"] if s["due_date"]}
        for s in stages:
            if s["title"] in old_due:
                s["due_date"] = old_due[s["title"]]
        new = self.store.replace_stages(project_id, stages, summary=out.summary or None,
                                        definition_of_done=out.definition_of_done or None, origin="ai")
        self.store.resolve_many(plan["plan_id"], [c["id"] for c in open_comments])
        note = note or (f"AI가 의견 {len(open_comments)}건" + (" · 지시" if instruction else "")
                        + "을 반영해 계획을 다시 정리했습니다.")
        self.store.add_comment(project_id, body=note, author_email=AI_AUTHOR, author_name="RD-AX AI",
                               resolved=True)
        self._record_usage(project_id, usage, "과제 계획 재정리", email, int((time.monotonic() - started) * 1000))
        return {"plan": self.get(project_id), "resolved": len(open_comments), "version": new["version"]}

    async def realign_with_brief(self, project_id: str, *, email: str, changed: list[str]) -> dict[str, Any]:
        """3.5.0: 개요서가 바뀐 뒤 계획 흐름 다시 맞추기.
        아직 합의 전(초안 · 첫 협의)이면 AI 가 바로 단계를 다시 잡는다. 이미 확정된 계획은 팀 합의를 깨지 않도록
        바꾸지 않고, 재검토 의견을 남겨 「AI에게 의견 반영해 계획 재정리」로 다음 판본을 열게 한다.
        {mode: none | revised | proposed | failed, message, version?}"""
        h = self.store.header(project_id)
        if not h:
            return {"mode": "none", "message": ""}
        labels = ", ".join(changed[:6]) or "개요서"
        if plan_is_agreed(h):
            body = (f"개요서가 바뀌었습니다(바뀐 항목: {labels}). 확정된 계획과 맞는지 검토해 주세요. "
                    "「AI에게 의견 반영해 계획 재정리」를 누르면 바뀐 개요에 맞춘 다음 판본 초안을 만들고, 팀장이 다시 확정합니다.")
            self.store.add_comment(project_id, body=body, author_email=AI_AUTHOR, author_name="RD-AX AI")
            return {"mode": "proposed", "message": f"확정된 계획 v{h['version']}은 그대로 두고, 재검토 의견을 남겼습니다."}
        try:
            res = await self.revise_with_comments(
                project_id, email=email, use_comments=False,
                instruction=f"프로젝트 개요서가 바뀌었다(바뀐 항목: {labels}). 새 개요서에 맞게 단계 전체 흐름을 다시 잡아라.",
                note=f"개요서 변경({labels})에 맞춰 AI가 단계 흐름을 다시 잡았습니다. 남아 있는 의견은 그대로 둡니다.")
        except (PlanAIUnavailable, PlanError) as exc:
            return {"mode": "failed", "message": f"계획은 그대로 두었습니다: {exc}"}
        return {"mode": "revised", "version": res["version"],
                "message": f"아직 확정 전인 계획이라 AI가 새 개요에 맞춰 단계를 다시 잡았습니다(v{res['version']} 초안)."}

    # ------------------------------------------------------------ 기존 과제 → 맞춤 계획 전환
    def convert(self, project_id: str, *, stage_statuses: Optional[list[str]] = None,
                deliverable_kind: str = "", final_deliverable: str = "") -> dict[str, Any]:
        ctx = self._context(project_id)
        final = (final_deliverable or ctx["brief_deliverable"] or "").strip()
        kind = deliverable_kind if deliverable_kind in KINDS else (
            "tangible" if any(w in final for w in ("보드", "시제품", "목업", "지그", "샘플", "시편", "프로토타입")) else "intangible")
        stages = preset_stages(ctx["track_type"], final)
        for p in stages:
            p.pop("duration_days", None)
        flow_map = {"done": "done", "in_progress": "active", "waiting": "active", "conflict": "blocked", "todo": "todo"}
        for p, st in zip(stages, stage_statuses or []):
            p["status"] = flow_map.get(st, "todo")
        return self.store.create(project_id, deliverable_kind=kind, final_deliverable=final, stages=stages,
                                 summary="기존 트랙 단계를 옮긴 계획입니다. 이 과제에 맞게 고친 뒤 확정하세요.",
                                 origin="preset")

    # ------------------------------------------------------------ 코파일럿 update_project_plan 도구
    async def copilot_revise(self, ctx: Any, project_id: str, instruction: str) -> Any:
        from .copilot import ToolResult

        nav = {"event": "client_action", "data": {"type": "navigate", "route": "project", "project_id": project_id,
                                                   "tab": "plan", "label": "과제 계획 열기"}}
        if not ctx.can("edit_project_plans"):
            raise PermissionError("과제 계획을 고칠 권한이 없습니다.")
        h = self.store.header(project_id)
        if not h:
            return ToolResult("이 과제에는 아직 맞춤 계획이 없습니다. 과제 계획 탭에서 「맞춤 계획으로 전환」을 누르면 만들 수 있습니다.",
                              events=[nav])
        if not (instruction or "").strip():
            return ToolResult("과제 계획 탭을 엽니다. 단계를 직접 고치거나 의견을 남겨 주세요.", events=[nav])
        g = self.gps(project_id) or {}
        where = f" (지금 {g.get('position')}/{g.get('total')}단계)" if g.get("total") else ""
        reopen = " 확정된 계획이라 반영하면 다음 판본 개정 협의로 열립니다." if h["status"] == "locked" else ""
        return ToolResult(
            f"계획 v{h['version']}{where}에 「{instruction[:80]}」을 반영해 AI가 다시 정리할 수 있습니다. 확인 버튼을 누르면 진행합니다.{reopen}",
            events=[nav, {"event": "client_action", "data": {
                "type": "confirm_action", "label": "AI가 계획 재정리", "description": instruction[:300],
                "method": "POST", "path": f"/api/projects/{project_id}/plan/ai-revise", "body": {"instruction": instruction}}}])
