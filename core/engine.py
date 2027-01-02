"""DAG 실행기: 병렬/직렬 실행 + 리뷰 루프 + HumanGate (명세서 5.6).

- depends_on 이 모두 끝난 태스크들을 asyncio.gather 로 병렬 실행
- 각 단계마다 on_progress(status_msg) 콜백 호출 (Slack 스레드 실시간 보고용)
- 리뷰 REJECT 시 fix_instruction 을 주입해 재실행 (최대 2회), 이후 ESCALATE
- ESCALATE 또는 pb_poc_proposal 최종 단계에서 pending_human_gate 설정 후 일시 정지
- resume(project_id, "approve" | "revise" | "view") 로 게이트를 이어서 처리
- v0.3: PPT 완료 후 start_stage2(경영진 피드백 → 헌장 갱신 → pb_proto_plan → WBS 엑셀)
        와 start_tradeoff(사양 변경 영향도 분석 → 통합 보고서) 로 다음 단계 진행
"""
from __future__ import annotations

import asyncio
import os
import re
import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal, Optional

from agents.registry import AGENT_SPECS, AgentRunner, deck_path_for, wbs_path_for

from .blackboard import CHARTER_LABELS, Blackboard, artifact_label, safe_name
from .change_log import ChangeLog, Who, by_ai, change, derived, now_iso, set_who
from .config import Settings
from .event_bus import EventBus
from .gates import GATES
from .context_packer import TwoStrikeBreaker, signature_from_review
from .llm_clients import (LLMClient, LLMClientProtocol, MockLLMClient, Requester, current_requester, set_requester,
                          system_api_scope, system_scope)
from .mcp_client import MCPGateway
from .reviewer import Reviewer
from .router import PLAYBOOK_PHASE, Router, load_playbook
from .run_recovery import PlanPreviews, damage_message, run_request, stored_plan
from .telemetry import Telemetry, domains_for_agent
from .text_integrity import plan_damage
from .schemas import (
    Actor, Artifact, CharterUpdateLLM, IncomingEvent, PrototypeWBS, ReviewResult, SlideDeckSpec, SubTask, TaskPlan,
)

log = logging.getLogger("rdax.engine")

STAGE2 = "start_stage2"
TRADEOFF = "start_tradeoff"
PROMOTE = "promote_project"  # v0.7 → v1.0: 아이디어방 → 정식 프로젝트 등록
STAGE_LABELS = {
    STAGE2: "🚀 결과 PPT 승인 완료 → Stage 2 상세 개발계획(WBS) 수립",
    TRADEOFF: "🔄 스펙/조건 변경 영향도 분석",
    PROMOTE: "✅ 정식 프로젝트 등록",
}
# v0.7: 아이디어방(IDEA)에서는 무거운 풀코스 Playbook 대신 개요서만 갱신한다
HEAVY_PLAYBOOKS = ("pb_poc_proposal", "pb_proto_plan", "pb_spec_tradeoff")
# Engine 3.0.0 Review-on-Gate: 단발 작업이어도 교차 리뷰를 유지하는 최종 산출물 에이전트
GATE_REVIEW_AGENTS = ("ppt_builder", "pmo_wbs")
CHARTER_PROMPT = """\
너는 선행연구 과제 헌장(PoC Charter) 관리자다. 경영진 피드백에서 헌장 변경분만 뽑는다.
- 예산은 원 단위 정수 (예: '500만 원' → 5000000, '2천만원' → 20000000)
- 시연 목표는 주 단위 정수 (예: '6주 내 시연' → 6, '두 달' → 8)
- 핵심 가설·KPI·규제 경계는 피드백에 새로 언급될 때만 채운다. 언급이 없는 항목은 비운다."""

ProgressFn = Optional[Callable[[str], Awaitable[None]]]
ResultKind = Literal["direct", "clarify", "completed", "gate", "view", "info", "error", "cancelled", "blocked"]
AlertFn = Optional[Callable[[str, str, str], Awaitable[None]]]  # (project_id, thread_id, text) → 팀장 DM 등

# v0.61: 재시도 버튼을 띄울 실행 상태
RETRYABLE_RUN_STATUSES = ("error", "cancelled", "blocked", "interrupted", "failed")


def qa_remaining_lines(res: dict[str, Any]) -> list[str]:
    """build_presentation 결과의 remaining_issues → '• 5번 슬라이드: ...' 줄 목록 (슬라이드 번호순)."""
    rem = res.get("remaining_issues") or {}
    out: list[str] = []
    for no in sorted(rem, key=lambda k: int(k) if str(k).isdigit() else 999):
        for issue in rem[no] or []:
            out.append(f"• {no}번 슬라이드: {issue}")
    return out


# 코어 PR 4: 7단계 독립 검수 상태 라벨
QA_STATUS_LABELS = {"passed": "QA 통과", "failed": "QA 미통과", "unverified": "QA 미검수"}
QA_STAGE_LABELS = {"storyboard": "스토리보드 · 그림 근거", "pptx_built": "PPTX 생성", "ooxml_geometry": "OOXML 겹침 · 넘침",
                   "numeric_grounded": "수치 근거", "png_rendered": "PNG 렌더", "vision_qa": "Vision 검수",
                   "external_sanitized": "대외본 정화"}
QA_STATE_LABELS = {"pass": "통과", "fail": "미통과", "not_run": "미실행", "error": "오류", "not_applicable": "해당 없음"}


def qa_label(res: dict[str, Any]) -> str:
    """qa_status(코어 PR 4) 우선, 이전 결과는 qa_passed 로 표시."""
    status = res.get("qa_status")
    if status in QA_STATUS_LABELS:
        return QA_STATUS_LABELS[status]
    return "QA 통과" if res.get("qa_passed") else "QA 일부 미해결"


def write_qa_report(pptx_path: Path, res: dict[str, Any]) -> str:
    """PPT 옆에 {이름}_qa_report.md 저장: 결과 요약, 단계별 검수 상태, 미해결 항목, 자동 수정 이력, 미리보기 이미지 위치."""
    path = pptx_path.with_name(pptx_path.stem + "_qa_report.md")
    status = res.get("qa_status")
    result = {"passed": "✅ 통과", "failed": "❌ 미통과", "unverified": "⚠️ 미검수"}.get(
        status, "✅ 통과" if res.get("qa_passed") else "⚠️ 일부 미해결")
    lines = [f"# PPT Visual QA 보고서 — {pptx_path.name}", "",
             f"- 슬라이드: {res.get('slide_count')}장",
             f"- 결과: {result}",
             f"- 렌더 방식: {res.get('render_method', '')}"]
    if res.get("text_metric"):
        lines.append(f"- 글자 폭 측정: {res['text_metric']}")
    lines.append("")
    if res.get("qa_states"):
        lines += ["## 단계별 검수 상태", "", "| 단계 | 상태 |", "|---|---|"]
        for key, label in QA_STAGE_LABELS.items():
            st = res["qa_states"].get(key, "not_run")
            lines.append(f"| {label} | {QA_STATE_LABELS.get(st, st)} |")
        lines.append("")
    rem = qa_remaining_lines(res)
    lines += ["## 미해결 항목 (슬라이드별)", ""] + (rem or ["- 없음"]) + [""]
    lines += ["## 자동 수정 이력", "", "| 회차 | 슬라이드 | 문제 | 조치 |", "|---|---|---|---|"]
    for f in res.get("qa_fix_log") or []:
        issues = "; ".join(f.get("issues") or []).replace("|", "/")
        lines.append(f"| {f.get('attempt')} | {f.get('slide_no')} | {issues} | {f.get('action', '')} |")
    if res.get("qa_dir"):
        lines += ["", f"검수에 쓴 슬라이드 이미지: {res['qa_dir']}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


# v0.62 → v1.0: EngineResult.kind → projects.latest_run_status
LATEST_STATUS = {"gate": "waiting_approval", "completed": "completed", "error": "failed", "blocked": "failed",
                 "cancelled": "cancelled", "direct": "completed", "clarify": "completed", "info": "completed",
                 "view": "completed"}

# v1.0: 부분 수정(Surgical Revision) 대상 직군 추론 키워드
_REVISION_TARGET_CUES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("hw_eng", ("hw", "하드웨어", "회로", "전력", "배터리", "토폴로지", "발진", "증폭", "bom", "pcb", "매칭")),
    ("me_eng", ("me", "기구", "소재", "재질", "실리콘", "플렉서블", "fpcb", "목업", "방열", "지그", "예상도", "외형")),
    ("fw_eng", ("fw", "펌웨어", "mcu", "제어", "인터락", "알고리즘", "로깅", "ble", "pwm", "샘플링")),
    ("researcher", ("리서치", "논문", "특허", "근거", "문헌", "경쟁사")),
    ("strategist", ("규제", "식약처", "fda", "레드팀", "시장")),
    ("planner", ("기획", "가설", "kpi", "go/no-go")),
)


def _detect_revision_targets(feedback: str, plan: TaskPlan, completed: dict[str, str]) -> list[SubTask]:
    """v1.0: 팀장 수정 피드백이 특정 1~2개 직군 산출물에만 해당하는지 판별한다.
    전체 방향 전환(3개 이상 또는 불명확)이면 빈 리스트를 돌려주어 라우터 판단에 맡긴다."""
    low = (feedback or "").lower()
    if not low.strip():
        return []
    matched_agents: list[str] = []
    for agent_id, cues in _REVISION_TARGET_CUES:
        if any(c in low for c in cues):
            matched_agents.append(agent_id)
    if not matched_agents or len(matched_agents) > 2:
        return []
    return [t for t in plan.subtasks if t.agent_id in matched_agents and t.task_id in completed]


PERSONAL_PC_ERRORS = (
    # 3.5.0: 내 PC(Connect) AI 실패는 「예상하지 못한 오류」가 아니라 원인과 다음 행동이 보이게 묶는다.
    ("제한 시간 안에", "내 PC AI 응답 시간 초과"),
    ("너무 길어", "내 PC AI 답변 길이 초과"),
    ("확인할 수 있는 답변을 받지 못했", "내 PC AI 답변 없음"),
    ("과제 형식으로 읽지 못했", "내 PC AI 답변 형식 오류"),
    ("한글이 깨져 저장하지 않았", "AI 답변 한글 깨짐"),
    ("형식을 읽지 못했", "내 PC AI 답변 형식 오류"),
    ("chatgpt 구독 로그인", "내 PC AI 로그인 필요"),
    ("공식 ai 프로그램을 시작하지 못했", "내 PC AI 프로그램 시작 실패"),
    ("ai 프로그램이 실행을 완료하지 못했", "내 PC AI 실행 실패"),
    ("pc 요청이 취소되거나 만료", "내 PC AI 요청 만료"),
    ("이전 pc 요청을 먼저", "내 PC가 다른 요청 처리 중"),
    ("켜진 내 기기가 없어", "켜진 내 PC 없음"),
    ("등록 및 온라인 상태", "내 PC 연결 확인 필요"),
    ("입력 길이(", "내 PC AI 입력 길이 초과"),
    ("개인 구독 권한이 해제", "내 AI 구독 사용 해제됨"),
    ("pc에서 확인을 거절", "내 PC에서 실행 거절"),
)


def is_personal_pc_error(error: str) -> bool:
    e = (error or "").lower()
    return any(k in e for k, _ in PERSONAL_PC_ERRORS) or "connect" in e and "pc" in e


def friendly_error(error: str) -> str:
    """에이전트 실패 원인을 팀원이 이해할 수 있는 한 줄로 바꾼다. (예: 'Gemini API 일시 지연')"""
    e = (error or "").lower()
    for key, label in PERSONAL_PC_ERRORS:
        if key in e:
            return label
    who = ("Gemini" if any(k in e for k in ("gemini", "google", "genai")) else
           "Claude" if any(k in e for k in ("claude", "anthropic")) else
           "OpenAI" if any(k in e for k in ("openai", "gpt")) else "AI")
    if "timeout" in e or "timed out" in e or "deadline" in e or "시간" in e and "초과" in e:
        return f"{who} API 응답 지연(시간 초과)"
    if any(k in e for k in ("insufficient_quota", "credit", "billing", "크레딧")):
        return f"{who} API 크레딧 부족"
    if any(k in e for k in ("api key", "api_key", "unauthorized", "authentication", "permission_denied", "401", "403")):
        return f"{who} API 키 오류"
    if any(k in e for k in ("429", "rate limit", "resource_exhausted", "quota")):
        return f"{who} API 호출 한도 초과(429, 잠시 후 재시도 권장)"
    if any(k in e for k in ("503", "529", "overloaded", "unavailable", "high demand", "500", "502", "504")):
        return f"{who} API 일시 지연(서버 과부하)"
    if "모든 제공사" in error:
        return "모든 AI 제공사 호출 실패 (네트워크 또는 API 상태 확인)"
    if "mcp" in e or "호출 실패" in error:
        return "도구 서버(MCP) 연결 실패"
    if "connection" in e or "network" in e or "getaddrinfo" in e:
        return "네트워크 연결 오류"
    return "예상하지 못한 오류"


class PptTargetMismatch(Exception):
    """Platform 1.22.0: PPT 부분 수정 대상(판본 · 장 · 참조 자료) 불일치 → AI 호출 전 중단."""

    def __init__(self, message: str, *, reason: str, suggested_slide_no: Optional[int] = None,
                 slide_count: int = 0, current_artifact_id: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.reason = reason
        self.suggested_slide_no = suggested_slide_no
        self.slide_count = slide_count
        self.current_artifact_id = current_artifact_id

    def to_dict(self) -> dict[str, Any]:
        return {"message": self.message, "reason": self.reason, "suggested_slide_no": self.suggested_slide_no,
                "slide_count": self.slide_count, "current_artifact_id": self.current_artifact_id}


def load_deck(artifact: Optional[Artifact]) -> Optional[SlideDeckSpec]:
    if artifact is None:
        return None
    path = deck_path_for(artifact)
    if not path.is_file():
        return None
    try:
        return SlideDeckSpec.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def changed_slide_numbers(before: Optional[SlideDeckSpec], after: Optional[SlideDeckSpec]) -> list[int]:
    """수정 전후 덱 비교: 내용이 바뀌었거나 새로 생긴 장 번호(오름차순)."""
    if after is None:
        return []
    old = {s.slide_no: s.model_dump(mode="json") for s in (before.slides if before else [])}
    return sorted(s.slide_no for s in after.slides if old.get(s.slide_no) != s.model_dump(mode="json"))


def check_ppt_target(artifact: Optional[Artifact], *, slide_no: Optional[int], base_artifact_id: str = "",
                     slide_title: str = "") -> None:
    """판본 · 실제 장 수 · 대상 장 식별 정보를 대조. 불일치면 PptTargetMismatch (AI 호출 전)."""
    if artifact is None:
        raise PptTargetMismatch("수정할 PPT가 없습니다. 먼저 PPT를 생성하세요.", reason="no_ppt")
    deck = load_deck(artifact)
    slides = deck.slides if deck else []
    count = len(slides)
    by_no = {s.slide_no: s for s in slides}
    title = (slide_title or "").strip()
    cur_id = artifact.artifact_id
    if slide_no is not None and slides and slide_no not in by_no:
        suggest = next((s.slide_no for s in slides if title and s.action_title.strip() == title), None)
        raise PptTargetMismatch(f"대상 슬라이드 #{slide_no}이(가) 현재 판본(v{artifact.version}, {count}장)에 없습니다.",
                                reason="slide_missing", suggested_slide_no=suggest, slide_count=count, current_artifact_id=cur_id)
    stale = bool(base_artifact_id) and base_artifact_id != cur_id
    if slide_no is not None and slides and (stale or title):
        here = by_no[slide_no].action_title.strip()
        if title and here != title:
            suggest = next((s.slide_no for s in slides if s.action_title.strip() == title), None)
            where = f" 해당 장은 현재 #{suggest}입니다." if suggest else " 현재 판본에서 해당 장을 찾지 못했습니다."
            raise PptTargetMismatch(f"판본이 바뀌어 #{slide_no}의 내용이 요청 당시와 다릅니다.{where} 메모는 원래 판본 기준으로 보존했습니다.",
                                    reason="slide_moved", suggested_slide_no=suggest, slide_count=count, current_artifact_id=cur_id)
        if stale and not title:
            raise PptTargetMismatch("요청 기준 판본이 현재 판본과 다르고 대상 장을 확인할 정보가 없습니다. 현재 판본에서 다시 선택하세요.",
                                    reason="version_changed", slide_count=count, current_artifact_id=cur_id)


class CharterConflict(Exception):
    """Platform 1.21: 같은 헌장 항목을 다른 사람이 먼저 저장했다 (현재 값 / 내 입력을 함께 보여 준다)."""

    def __init__(self, conflicts: list[dict[str, Any]], current: dict[str, Any]):
        super().__init__("다른 사람이 같은 항목을 먼저 저장했습니다.")
        self.conflicts = conflicts
        self.current = current


@dataclass
class EngineResult:
    kind: ResultKind
    message: str
    project_id: str
    thread_id: str = ""
    plan: Optional[TaskPlan] = None
    artifacts: list[Artifact] = field(default_factory=list)
    reviews: list[ReviewResult] = field(default_factory=list)
    gate: Optional[dict[str, Any]] = None
    usage: list[dict[str, Any]] = field(default_factory=list)
    files: list[str] = field(default_factory=list)       # Slack 에 업로드할 파일 (.pptx 등)
    notes: list[str] = field(default_factory=list)       # 부가 안내 (PPT QA 결과 등)
    next_actions: list[str] = field(default_factory=list)  # v0.3: "start_stage2" | "start_tradeoff" 버튼
    run_id: str = ""                                       # v0.61: [🔄 이 단계부터 재시도] 대상 실행
    failed_step: str = ""                                  # v0.61: 실패한 에이전트 이름

    def usage_totals(self) -> dict[str, dict[str, int]]:
        totals: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        for u in self.usage:
            if not u:
                continue
            t = totals[u.get("provider", "?")]
            t["calls"] += 1
            t["input_tokens"] += u.get("input_tokens", 0)
            t["output_tokens"] += u.get("output_tokens", 0)
        return dict(totals)


@dataclass
class _TaskOutcome:
    task: SubTask
    status: Literal["ok", "escalated", "error"]
    artifact: Optional[Artifact] = None
    review: Optional[ReviewResult] = None
    error: str = ""
    usage: list[dict[str, Any]] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class ProjectLock(asyncio.Lock):
    """과제마다 한 번에 한 작업. 잠근 동안 누가 시킨 일인지 함께 들고 있어 화면에 「○○○ 님이 시킨 작업」 을 보여 준다."""

    def __init__(self, requester: Callable[[], Who]):
        super().__init__()
        self._requester = requester
        self.by: Optional[Who] = None
        self.since = ""

    async def acquire(self) -> Literal[True]:
        who = self._requester()
        await super().acquire()
        self.by, self.since = who, now_iso()
        return True

    def release(self) -> None:
        self.by = None
        super().release()


def build_llm(settings: Settings) -> LLMClientProtocol:
    return MockLLMClient() if settings.mock_llm else LLMClient(settings)


class Engine:
    def __init__(self, settings: Settings, llm: Optional[LLMClientProtocol] = None, blackboard: Optional[Blackboard] = None,
                 mcp: Optional[MCPGateway] = None):
        settings.ensure_dirs()
        self.settings = settings
        self.llm = llm or build_llm(settings)
        self.bb = blackboard or Blackboard(settings.db_path, settings.workspace_dir)
        if mcp is None and settings.mcp_enabled:
            mcp = MCPGateway(settings, llm=self.llm)
        self.mcp = mcp
        self.router = Router(settings, self.llm, self.bb)
        self.reviewer = Reviewer(settings, self.llm, self.bb)
        if mcp is not None and settings.web_research:
            self.reviewer.search_fn = lambda q: mcp.search_web_market(q, 3)
            self.reviewer.names_fn = self._project_names
        self.runner = AgentRunner(settings, self.llm, self.bb, knowledge=self._search_knowledge if mcp else None,
                                  tools=mcp)
        self._locks: dict[str, asyncio.Lock] = defaultdict(lambda: ProjectLock(self.changes.requester))
        # 코어 PR 4: revise_ppt_slide → _build_pptx 부분 갱신 지시 (과제별 1회용)
        self._ppt_partial: dict[str, dict[str, Any]] = {}
        # v0.4: 실행 텔레메트리 + 이벤트 버스 (웹 지휘통제실 실시간 연동)
        self.telemetry = Telemetry(settings.db_path)
        self.events = EventBus(self.telemetry)
        # v0.6: 팀원 활동 · 미팅/마일스톤 · RAG 카탈로그 · 권한 (같은 blackboard.db)
        from .ops_store import OpsStore

        self.ops = OpsStore(settings.db_path)
        self.changes = ChangeLog(settings.db_path)  # Platform 4.29.0: 변경 이력 (누가 · 언제 · 무엇을)
        self.runner.rules_fn = lambda agent_id: self.telemetry.rules_prompt(domains_for_agent(agent_id))
        # v0.62: 리뷰어도 산출물 작성 에이전트의 직군 규칙 + general 규칙 (근거 많은 순 최대 12건)
        self.reviewer.rules_fn = lambda agent_id="": self.telemetry.rules_prompt(
            domains_for_agent(agent_id) if agent_id else None)
        # v0.62: 학습 루프 (리뷰 반려 · 사람 교정 → 경험 규칙 자동 제안)
        from .rule_learning import RuleLearner

        self.rules = RuleLearner(settings, self.llm, self.telemetry)
        # v0.7: 과제 생명주기·트랙·개요서 · 근거 매트릭스 · 파이프라인 개선 · 모범 과제
        from .ax_store import AXStore
        from .intake_brief import IntakeBriefEngine
        from .pipeline_improver import PipelineImprover, load_synonyms, load_tuning

        self.ax = AXStore(settings.db_path)
        self.bb.incubate_new_slack = settings.incubation_mode
        self.improver = PipelineImprover(settings, self.llm, self.ax, self.telemetry)
        self.intake = IntakeBriefEngine(settings, self.llm, self.bb, self.ax, ops=self.ops,
                                        tuning_fn=lambda: load_tuning(settings))
        self.runner.meta_fn = self.ax.project_meta
        self.runner.tuning_fn = lambda: load_tuning(settings)
        self.runner.evidence_sink = lambda pid, rows, aid: self.ax.add_evidences(pid, rows, artifact_id=aid)
        self.runner.shared_evidence_fn = self._shared_evidences
        self.runner.citation_sink = lambda pid, aid, ids: self.ax.record_citations(pid, aid, ids)
        self._synonyms_fn = lambda: load_synonyms(settings)
        # Engine 2.3: 공학 온톨로지 그래프 + Slack 프로젝트 통합 기억(원본/.md 축약, 팀원 개인 구독 토큰 우선)
        from .engineering_graph import EngineeringGraphStore
        from .project_memory import ProjectMemory

        self.graph = EngineeringGraphStore(settings.db_path)
        self.memory = ProjectMemory(settings, self.llm, self.bb, self.ax, self.graph)
        # Engine 4.14.0: 과제 기준판. 승인한 값만 모든 직군 실행의 맥락 맨 앞에 잠금값으로 넣는다 (승인한 기준이 없으면 아무것도 넣지 않음)
        from .baselines import BaselineStore

        self.baselines = BaselineStore(settings.db_path, self.graph)
        self.runner.baseline_fn = self.baseline_text
        # Platform 4.86.0: 동시 수정 때 내 입력을 남기는 개인 초안 (5.0 단위 09, ADR 086)
        from .edit_conflict import EditDrafts

        self.drafts = EditDrafts(settings.db_path)
        # Engine 4.16.0: 시험 결과 대조(LAB-01, ADR 068). 측정 설계 · 계측 원본 · 판정 결과
        from .lab_compare import LabStore

        self.lab = LabStore(settings.db_path, settings.workspace_dir)
        # Engine 4.17.0: AI 요청 관측(AI-01, ADR 069). 의도 · 근거 범위 · 호출 · 토큰 · 시간. 원문은 비교 실행에만 남는다
        from .ai_observe import ObserveStore

        self.observe = ObserveStore(settings.db_path)
        # Engine 4.19.0: 개인 비서 일정(PA-01, ADR 072). 가용 시간 · 개인 카드 · 제안 숨김 · 일정 저장과 취소. 장비 예약은 범위 밖
        from .assistant_schedule import AssistantStore

        self.assistant = AssistantStore(settings.db_path)
        # Engine 4.26.0: 코파일럿에게 가르친 작업 방식(ADR 085). 계정 번호마다 본인 것만
        from .copilot_memory import CopilotMemory

        self.copilot_memory = CopilotMemory(settings.db_path)
        # Engine 2.5: 실시간 의도 반영 + 개인별 '오늘 할 일 / 일정 비서'
        from .daily_assistant import DailyAssistant
        # Engine 2.6: 계정·접속 관제 + 로컬 DB/멀티모달 파이프라인 모니터링 + 저활용 영역 자동 진단
        from .system_monitor import SystemMonitor
        # Engine 2.7: #긴급업무 경량 루틴 + Slack 공유 자료 → 근거 DB 자동 흡수
        from .slack_ingest import SlackIngestService
        from .urgent_tasks import UrgentTaskStore
        # Engine 2.8: 팀장 PC 로컬 업무 성향 메모리 + AI 다음 작업 제안 + 이카운트 회사 메일 연동
        from .mail_client import MailService
        from .next_actions import NextActionEngine
        from .work_profiles import WorkProfileStore

        self.urgent = UrgentTaskStore(settings.db_path, self.ops, settings.workspace_dir)
        from .notify_outbox import NotifyOutbox

        self.outbox = NotifyOutbox(settings.db_path)  # Platform 1.21: Slack 알림 전달 결과
        self._init_slack_rhythm(settings)  # Platform 4.40.0: 정시 발송 스케줄러 + 개인 DM 정책
        self.slack_ingest = SlackIngestService(self)
        self.work_profiles = WorkProfileStore(self)
        self.next_actions = NextActionEngine(self)
        from .proactive_engine import ProactiveEngine
        from .proactive_store import ProactiveStore

        self.proactive_store = ProactiveStore(self)  # Platform 4.2.0: 능동형 코파일럿 행동·지시·추론 캐시
        self.proactive_engine = ProactiveEngine(self)  # Platform 4.2.0: 4:3:2 결정론 랭커 + L3 유휴 추론 워커
        from .commitments import CommitmentService

        self.commitments = CommitmentService(self)  # Platform 4.3.0: 고객 약속 원장 · 결정 정책 · 중복 방지
        from .quick_ask import QuickAsk

        self.quick = QuickAsk(self)  # Engine 2.12.0: 팀 공용 키 즉답 (조회·요약·위치)
        try:
            self.mail: Any = MailService(self)
        except Exception:  # noqa: BLE001
            log.warning("메일 서비스 초기화 실패", exc_info=True)
            self.mail = None
        self.daily = DailyAssistant(self)
        self.monitor = SystemMonitor(self)
        self.router.memory_fn = self.memory.build_context_block
        # Engine 3.0.0: 라우터 의도 분류는 팀 공용 즉답 한도 안에서 Fast 티어로 (넘으면 종전 경로)
        self.router.fast_gate = lambda: not self.quick.budget_reason()
        # Engine 3.1.0: 합의형 과제 계획 · GPS (RD-AX 3.0 Phase 2). 실패해도 본체는 돈다 (계획 기능만 꺼짐)
        from .plan_architect import PlanArchitect

        try:
            self.plans: Any = PlanArchitect(self)
            self.plan_gps_text: Optional[Callable[[str], str]] = self.plans.gps_text
        except Exception:  # noqa: BLE001
            log.warning("과제 계획 저장소를 열지 못했습니다. 계획 기능 없이 동작합니다.", exc_info=True)
            self.plans = None
            self.plan_gps_text = None
        self.router.plan_gps_fn = self.plan_gps_text
        # Engine 3.2.0: 내 백그라운드 AI 작업함 (RD-AX 3.0 Phase 3). 요청자 본인 화면에만 알린다
        from .background_jobs import BackgroundJobs
        from .collab_requests import CollabAndInputsStore

        self.bgjobs = BackgroundJobs(notify=self.events.broadcast, db_path=settings.db_path)  # 4.79.0: 재시작 뒤에도 남김
        # Platform 4.93.0: 운영 전환 스위치 (5.0 단위 14, ADR 095). 「새 AI 작업 맡기기」가 꺼지면 새 작업만 서지 않는다
        from .rollout import RolloutStore

        self.rollout = RolloutStore(settings.db_path)
        self.bgjobs.gate = lambda owner: self.rollout.gate("new_delegation", owner)
        # Engine 4.36.0: 개인 이력 학습 (5.0 단위 24, ADR 102). 시범 명단 + 본인 동의 전에는 아무것도 모으지 않는다
        from .history_learning import HistoryLearning

        self.history_learning = HistoryLearning(self)
        self.previews = PlanPreviews(notify=self.events.broadcast)  # Engine 4.10.0
        self.collab = CollabAndInputsStore(self)
        # Platform 3.5.0: 개요 탭 「과제 대화」 기록 (지시 ↔ AI 답 · 질문 · 실패를 새로 고쳐도 남게)
        from .project_dialog import ProjectDialog

        self.dialog = ProjectDialog(settings.db_path)
        self.runner.memory_fn = self.memory.build_context_block
        self.runner.plan_gps_fn = self.plan_gps_text
        self.runner.ontology_sink = self._sync_schematic_to_ontology
        self.reviewer.memory_fn = self.memory.build_context_block
        self.reviewer.plan_gps_fn = self.plan_gps_text
        # v0.8 BYOK: 팀원 개인 API 키 보관소 → LLM 클라이언트가 요청자 키를 먼저 쓴다
        from .crypto_vault import CredentialStore, build_vault

        try:
            self.credentials: Any = CredentialStore(settings.db_path, build_vault(settings))
        except Exception:  # noqa: BLE001  암호화 모듈/키 문제로 본체가 멈추지 않게 (개인 키 기능만 꺼짐)
            log.warning("개인 API 키 보관소를 열지 못했습니다. 팀 공용 키만 사용합니다.", exc_info=True)
            self.credentials = None
        if hasattr(self.llm, "credentials"):
            self.llm.credentials = self.credentials  # type: ignore[attr-defined]
        # v0.85: 개인 구독 워커 허브 (/ws/worker) + 병목·지연 저장소
        from .bottlenecks import BottleneckStore
        from .worker_hub import WorkerHub, WorkerPrefs

        self.bottlenecks = BottleneckStore(settings.db_path)
        self.workers = WorkerHub(prefs=WorkerPrefs(settings.db_path), broadcast=self.events.broadcast,
                                 enabled=settings.worker_enabled, timeout_s=settings.worker_timeout_s,
                                 mcp_url_fn=lambda: (settings.public_mcp_url if settings.public_mcp_url.endswith("/mcp")
                                                     else (settings.public_mcp_url + "/mcp" if settings.public_mcp_url
                                                           else f"http://127.0.0.1:{settings.dashboard_port}/mcp")))
        if hasattr(self.llm, "workers"):
            self.llm.workers = self.workers  # type: ignore[attr-defined]
        # v0.92: 서버 호스팅 「내 AI 연결」 (팀원별 격리 codex / gemini 프로필, 브라우저 로그인) → 1순위
        from .hosted_cli import build_manager

        self.hosted_cli = build_manager(settings, prefs=self.workers.prefs, broadcast=self.events.broadcast)
        if hasattr(self.llm, "hosted_cli"):
            self.llm.hosted_cli = self.hosted_cli  # type: ignore[attr-defined]
        # v0.61: 실행 중단 토큰 (run_id → Event) · 과제별 실행 중인 DAG · 비용 경고 알림
        self.cancel_flags: dict[str, asyncio.Event] = {}
        self._active: dict[str, dict[str, Any]] = {}
        self.alert_fn: AlertFn = None
        self._cost_alert_day = ""
        self._bg: set[asyncio.Task] = set()
        self._mem_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # Engine 3.0.0: 과제별 기억 갱신 직렬화
        # v0.62: 좀비 런 복구 — 이전 프로세스가 running/reviewing 으로 남긴 실행을 interrupted 로
        try:
            stale = self.bb.recover_stale_runs()
            if stale:
                log.warning("이전 실행 중 중단된 과제 %d건을 interrupted 로 정리했습니다: %s", len(stale), ", ".join(stale))
        except Exception:  # noqa: BLE001
            log.warning("좀비 런 복구 실패", exc_info=True)

    # ================================================================ v0.62: 실행 추적 / 학습 루프
    def _track(self, project_id: str, run_id: str, status: str, intent: Optional[str] = None) -> None:
        """projects.latest_* 원자적 갱신. 기록 실패가 실행을 막지 않는다."""
        try:
            self.bb.update_project_latest_run(project_id, run_id, intent, status)
        except Exception:  # noqa: BLE001
            log.warning("latest_run 갱신 실패 (%s %s %s)", project_id, run_id, status, exc_info=True)

    # ================================================================ v0.8: 요청자(BYOK) 식별
    def email_for_slack(self, slack_user_id: str) -> str:
        """Slack ID → 팀원 이메일 (관리자 화면의 사용자 표 기준). 모르면 ''."""
        if not slack_user_id:
            return ""
        try:
            u = self.ops.get_user_by_slack(slack_user_id)
        except Exception:  # noqa: BLE001
            return ""
        return (u or {}).get("email", "") or ""

    def bind_requester(self, *, slack_user_id: str = "", email: str = "") -> Requester:
        """이 작업(asyncio Task)의 요청자를 정한다 → LLM 호출 시 그 팀원의 개인 키를 먼저 쓴다."""
        email = (email or self.email_for_slack(slack_user_id)).strip().lower()
        set_requester(email, slack_user_id)
        if slack_user_id:
            set_who(email, via="slack", slack_user_id=slack_user_id)
        return Requester(email, slack_user_id)

    def requester_actor(self) -> Actor:
        """지금 지시한 사람 (대시보드 · 승인 버튼). 대화 기록에 「팀장」 이 아니라 실제 이름으로 남는다."""
        who = self.changes.requester()
        return Actor(id=f"web_{who.email or 'local'}", name=who.name or "이름 없음",
                     role="lead" if who.role == "lead" else "planner")

    def has_personal_key(self, email: str = "") -> bool:
        email = email or ((current_requester() or Requester()).email)
        if not email or self.credentials is None:
            return False
        try:
            return bool(self.credentials.active_keys(email))
        except Exception:  # noqa: BLE001
            return False

    def _spawn(self, coro: Any) -> None:
        """백그라운드 작업 (학습 루프 등). 참조를 잡아 두어 GC 로 사라지지 않게 한다."""
        try:
            t = asyncio.get_running_loop().create_task(coro)
        except RuntimeError:
            coro.close()
            return
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    async def drain_background(self, timeout: float = 30.0) -> None:
        """테스트·종료용: 백그라운드 학습 작업이 끝날 때까지 기다린다."""
        pending = [t for t in self._bg if not t.done()]
        if pending:
            await asyncio.wait(pending, timeout=timeout)

    async def ensure_seed_knowledge(self, delay_s: float = 30.0) -> Optional[dict[str, Any]]:
        """v0.62.1: 상위 Tier(company/domain) 공통 시드 문서가 지식창고에 없으면 자동 적재 (실패해도 무시).
        24시간 모드에서는 MCP 서버가 뜰 시간을 주려고 잠깐 기다린다."""
        if not self.settings.seed_on_start or self.settings.mock_llm or self.mcp is None:
            return None
        try:
            from scripts.ingest_company_kb import load_manifest
            from scripts.seed_knowledge import SEEDS, seed

            manifest = load_manifest(self.settings)
            if all(rel in manifest for rel, _t, _d in SEEDS):
                return None
            await asyncio.sleep(delay_s)
            res = await seed(self.settings, gateway=self.mcp, echo=lambda *a: log.info(*a))
            log.info("공통 시드 지식 자동 적재: 적재 %d · 건너뜀 %d · 실패 %d",
                     len(res["ingested"]), len(res["skipped"]), len(res["failed"]))
            return res
        except Exception:  # noqa: BLE001
            log.warning("공통 시드 지식 자동 적재 실패 (python scripts/seed_knowledge.py 로 직접 실행 가능)", exc_info=True)
            return None

    def learn_from_review(self, project_id: str, run_id: str, agent_id: str, issues: list[Any]) -> None:
        self._spawn(self.rules.from_review(issues, project_id=project_id, run_id=run_id, agent_id=agent_id))
        # v0.7: 4대 오류 버킷 분류 → 파이프라인 개선 제안
        self._spawn(self.improver.from_review(issues, project_id=project_id, run_id=run_id, agent_id=agent_id))

    def learn_from_human(self, project_id: str, text: str, *, run_id: str = "", force: bool = False) -> None:
        self._spawn(self.rules.from_human(text, project_id=project_id, run_id=run_id, force=force))
        self._spawn(self.improver.from_human(text, project_id=project_id, run_id=run_id, force=force))

    def _sync_schematic_to_ontology(self, project_id: str, schematic: Any, artifact_id: str) -> None:
        """Engine 2.4: 생성된 회로도 스펙의 토폴로지·부품·교체 관계를 공학 온톨로지 그래프와 ontology.md 에 동기화한다."""
        topo_name = f"{schematic.topology} ({schematic.title[:48]})"
        topo_id = self.graph.upsert_entity(
            project_id, topo_name, kind="topology", discipline="hw",
            specs=list(schematic.design_notes or [])[:3], source_ref=artifact_id,
        )
        if getattr(schematic, "replaced_baseline", "").strip():
            old_id = self.graph.upsert_entity(
                project_id, schematic.replaced_baseline.strip(), kind="topology", discipline="hw", source_ref=artifact_id
            )
            self.graph.upsert_relation(project_id, topo_id, "REPLACES", old_id, note=schematic.title[:120])
        node_ids: dict[str, str] = {}
        for node in getattr(schematic, "nodes", []) or ():
            label = f"{node.part_number.strip()} ({node.label.strip()})" if node.part_number.strip() else node.label.strip()
            if not label:
                continue
            disc = "fw" if node.kind == "mcu" else "hw"
            eid = self.graph.upsert_entity(
                project_id, label, kind="component", discipline=disc,
                specs=list(node.params or [])[:4], source_ref=artifact_id,
            )
            node_ids[node.node_id] = eid
            self.graph.upsert_relation(project_id, topo_id, "REQUIRES", eid, note=node.kind)
        for edge in getattr(schematic, "connections", []) or ():
            s_id = node_ids.get(edge.from_id)
            d_id = node_ids.get(edge.to_id)
            if s_id and d_id and s_id != d_id:
                self.graph.upsert_relation(project_id, s_id, "DRIVES", d_id, note=edge.signal_label)
        self.graph.write_markdown(self.memory.ontology_path(project_id), project_id)

    def _init_slack_rhythm(self, settings: Settings) -> None:
        """Platform 4.40.0 (ADR 052): 정시 발송 스케줄러와 개인 DM 알림 정책.

        Slack 어댑터가 붙으면 `dm_sender` 를 채운다. 없으면 알림은 대기열에 남고 웹 알림만 간다.
        """
        from .personal_notices import PersonalNotices, Policy
        from .scheduler import DAILY, Job, Scheduler, parse_hhmm
        from .slack_blocks import render_notices

        self.notices = PersonalNotices(settings.db_path, Policy(
            quiet_start=parse_hhmm(settings.notify_quiet_start, "19:00"),
            quiet_end=parse_hhmm(settings.notify_quiet_end, "08:00"),
            daily_cap=settings.notify_daily_cap,
            bundle_minutes=settings.notify_bundle_minutes,
            cap_release=parse_hhmm(settings.briefing_time, "09:00"),
        ))
        self.scheduler = Scheduler(settings.db_path, enabled=settings.scheduler_enabled)
        self.dm_sender: Any = None

        async def flush_notices(now: Any) -> str:
            counts = await self.notices.flush(self.dm_sender, render_notices, now)
            return " · ".join(f"{k} {v}" for k, v in counts.items() if v)

        self.scheduler.register(Job("notice_flush", "보류 알림 발송", flush_notices, every_minutes=1, days=DAILY,
                                    skip_holidays=False, mandatory=True))

        # Platform 4.41.0 (ADR 053): 연구소 일정 시트 읽기 전용 동기화 + 아침 브리핑
        from datetime import datetime as _dt, timedelta as _td

        from .morning_briefing import MorningBriefing
        from .sheet_sync import SheetSchedule

        self.sheet = SheetSchedule(settings.db_path, key_file=settings.google_service_account_file,
                                   sheet_id=settings.lab_schedule_sheet_id)
        self.briefing = MorningBriefing(self)
        self.channel_poster: Any = None  # Slack 어댑터가 채운다: (channel, text, blocks) → {"ok", "ts"}
        brief_at = parse_hhmm(settings.briefing_time, "09:00")
        sync_at = (_dt.combine(_dt(2000, 1, 3).date(), brief_at) - _td(minutes=settings.sheet_sync_lead_minutes)).time()

        async def sync_sheet(now: Any) -> str:
            res = await self.sheet.sync(self.briefing.team_names())
            return "건너뜀 · " + res["reason"] if not res["ok"] else " · ".join(f"{k} {v}" for k, v in res["counts"].items())

        self.scheduler.register(Job("sheet_sync", "연구소 일정 시트 읽기", sync_sheet, at=sync_at, catch_up_minutes=60))
        self.scheduler.register(Job("morning_briefing", "아침 브리핑", self.briefing.run, at=brief_at,
                                    catch_up_minutes=90))

        # Platform 4.42.0 (ADR 054): 주간업무보고 입력 요청 · 재알림 · 팀장 현황
        from .weekly_flow import WeeklyFlow
        from .weekly_report import WeeklyReports

        self.weekly = WeeklyReports(settings.db_path)
        self.weekly_flow = WeeklyFlow(self)
        from .weekly_copilot import WeeklyCopilot  # Engine 4.13.0: 개인 AI 예약 작성

        self.weekly_copilot = WeeklyCopilot(self)
        from .weekly_links import WeeklyLinks  # Platform 4.94.0: 제안 · 협조 · 일정 연결, 제출 전 점검, 시범 지표 (5.0 단위 15)

        self.weekly_links = WeeklyLinks(self)
        self.connect_scheduled: Any = None  # Connect 설치가 채운다 (본인 PC · 본인 구독 예약 작성)
        self.file_sender: Any = None  # 4.44.0: Slack 어댑터가 채운다 (slack_user_id, path, filename, note) → {"ok"}
        self.message_updater: Any = None  # 4.45.0: Slack 어댑터가 채운다 (channel, ts, text, blocks) → bool
        # Platform 4.46.0 (ADR 057): @AX 프로세스 도우미 · 회사 절차 문서
        from .procedure_helper import ProcedureHelper
        from .procedures import Procedures

        self.procedures = Procedures(settings.db_path)
        self.procedure_helper = ProcedureHelper(self)
        self.scheduler.register(Job("weekly_prepare", "주간보고 개인 AI 초안 작성 (목)", self.weekly_copilot.run_prepare,
                                    at=parse_hhmm(settings.weekly_prepare_time, "13:00"), days=(3,), catch_up_minutes=90))
        self.scheduler.register(Job("weekly_ask", "주간보고 입력 요청 (목)", self.weekly_flow.run_ask,
                                    at=parse_hhmm(settings.weekly_ask_time, "15:00"), days=(3,), catch_up_minutes=180))
        self.scheduler.register(Job("weekly_nudge", "주간보고 목표 제출 시각 안내 (목)", self.weekly_flow.run_nudge,
                                    at=parse_hhmm(settings.weekly_target_time, "17:00"), days=(3,), catch_up_minutes=60))
        self.scheduler.register(Job("weekly_remind", "주간보고 미제출 재알림 (금)", self.weekly_flow.run_remind,
                                    at=parse_hhmm(settings.weekly_due_time, "09:00"), days=(4,), catch_up_minutes=120))
        self.scheduler.register(Job("weekly_status", "주간보고 제출 현황 → 팀장 (금)", self.weekly_flow.run_status,
                                    at=parse_hhmm(settings.weekly_status_time, "10:00"), days=(4,), catch_up_minutes=180))

    async def close(self) -> None:
        await self.drain_background(timeout=5.0)
        if getattr(self, "scheduler", None) is not None:
            try:
                await self.scheduler.stop()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "weekly", None) is not None:
            try:
                self.weekly.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "observe", None) is not None:
            try:
                self.observe.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "assistant", None) is not None:
            try:
                self.assistant.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "copilot_memory", None) is not None:
            try:
                self.copilot_memory.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "procedures", None) is not None:
            try:
                self.procedures.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "bgjobs", None) is not None:  # 4.79.0: 작업함 보관소
            try:
                self.bgjobs.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "dialog", None) is not None:
            try:
                self.dialog.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "monitor", None) is not None:
            try:
                self.monitor.flush_all()
                self.monitor.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "proactive_engine", None) is not None:
            try:
                await self.proactive_engine.stop()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "commitments", None) is not None:
            try:
                self.commitments.close()
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "proactive_store", None) is not None:
            try:
                self.proactive_store.close()
            except Exception:  # noqa: BLE001
                pass
        if self.mcp is not None:
            await self.mcp.close()

    # ================================================================ v0.4: 이벤트 발행
    def is_busy(self, project_id: str) -> bool:
        return self._locks[project_id].locked()

    def busy_by(self, project_id: str) -> Optional[dict[str, str]]:
        """지금 이 과제에서 AI 에게 일을 시킨 사람과 그 작업. 쉬고 있으면 None."""
        lock = self._locks[project_id]
        if not lock.locked():
            return None
        who = getattr(lock, "by", None) or Who()
        return {"email": who.email, "name": who.name, "role": who.role, "since": getattr(lock, "since", ""),
                "title": (self._active.get(project_id) or {}).get("title", "")}

    # ================================================================ v0.61: 중단 / 재시도 / 비용 차단기
    def active_run(self, project_id: str) -> Optional[str]:
        a = self._active.get(project_id)
        return a["run_id"] if a else None

    def cancel(self, project_id: str) -> dict[str, Any]:
        """[⏹ 작업 중단] 실행 중인 DAG 를 안전하게 멈춘다. 이미 끝난 단계 산출물은 그대로 남는다."""
        a = self._active.get(project_id)
        if not a:
            return {"ok": False, "message": "지금 실행 중인 에이전트 작업이 없습니다."}
        a["cancel"].set()
        a["task"].cancel()
        self.changes.record(entity="run", label="AI 작업", project_id=project_id, entity_id=a["run_id"], title=a["title"],
                            verb="중단")
        log.info("작업 중단 요청: %s %s", project_id, a["run_id"])
        return {"ok": True, "run_id": a["run_id"], "message": "⏹ 작업 중단을 요청했습니다."}

    def budget_block(self, project_id: str, thread_id: str = "") -> Optional[EngineResult]:
        """오늘 누적 비용이 DAILY_COST_LIMIT_USD 를 넘었으면 차단 결과를 돌려준다 (없으면 None).
        v0.8: 개인 키(BYOK)가 없는 팀원은 팀 공용 키 일일 한도(TEAM_FALLBACK_DAILY_LIMIT_USD)도 적용."""
        fb = self.settings.team_fallback_daily_limit_usd
        if fb > 0 and not self.has_personal_key():
            try:
                team_spent = self.telemetry.today_cost_usd()
            except Exception:  # noqa: BLE001
                team_spent = 0.0
            if team_spent >= fb:
                return EngineResult(
                    "blocked",
                    f"⛔ 오늘 팀 공용 키 사용액 ${team_spent:.2f} 가 공용 한도 ${fb:.2f} (TEAM_FALLBACK_DAILY_LIMIT_USD) 를 "
                    "넘었습니다. 대시보드 [내 모델 설정] 에서 개인 API 키를 등록하면 바로 이어서 쓸 수 있습니다.",
                    project_id, thread_id)
        limit = self.settings.daily_cost_limit_usd
        if limit <= 0:
            return None
        try:
            spent = self.telemetry.today_cost_usd()
        except Exception:  # noqa: BLE001  집계 실패가 실행을 막지 않도록
            log.warning("오늘 비용 집계 실패", exc_info=True)
            return None
        if spent < limit:
            return None
        msg = (f"⛔ 오늘 누적 API 비용 ${spent:.2f} 가 일일 한도 ${limit:.2f} (DAILY_COST_LIMIT_USD) 를 넘어 "
               "새 에이전트 실행을 자동으로 멈췄습니다. 내일 0시에 자동으로 풀립니다. "
               "급하면 .env 의 DAILY_COST_LIMIT_USD 를 올리고 프로그램을 다시 시작하세요.")
        self._cost_alert(project_id, thread_id, spent, limit)
        return EngineResult("blocked", msg, project_id, thread_id)

    def _cost_alert(self, project_id: str, thread_id: str, spent: float, limit: float) -> None:
        day = datetime.now().strftime("%Y-%m-%d")
        self.events.broadcast({"type": "cost_limit", "project_id": project_id, "spent_usd": spent, "limit_usd": limit,
                               "message": f"일일 비용 한도 초과 ${spent:.2f} / ${limit:.2f}"})
        if self._cost_alert_day == day or self.alert_fn is None:
            return
        self._cost_alert_day = day  # 하루 한 번만 DM
        text = (f"⛔ *[RD-AX 비용 차단기]* 오늘 누적 API 비용이 ${spent:.2f} 로 일일 한도 ${limit:.2f} 를 넘었습니다.\n"
                f"새 에이전트 실행을 자동 차단했습니다 (요청 과제: {project_id}). "
                "내일 0시에 자동 해제되며, 한도를 바꾸려면 .env 의 DAILY_COST_LIMIT_USD 를 수정 후 재시작하세요.")
        try:
            t = asyncio.get_running_loop().create_task(self.alert_fn(project_id, thread_id, text))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)
        except RuntimeError:
            pass

    async def retry_run(self, project_id: str, run_id: str, on_progress: ProgressFn = None) -> EngineResult:
        """[🔄 이 단계부터 재시도] 실패·중단된 실행에서 이미 통과한 단계는 그대로 쓰고 나머지 단계만 다시 실행한다."""
        on_progress = self._progress(project_id, on_progress)
        run = self.telemetry.get_run(run_id)
        if not run or run["project_id"] != project_id:
            return EngineResult("error", "실행 기록을 찾을 수 없습니다.", project_id)
        damaged = self.plan_block(run)
        if damaged is not None:
            return damaged
        raw_plan, attachments, request = stored_plan(run)
        plan = TaskPlan.model_validate(raw_plan)
        tasks = {t.task_id for t in plan.subtasks}
        completed: dict[str, str] = {}
        for ev in self.telemetry.list_events(project_id, run_id=run_id, limit=5000):
            aid = ev["data"].get("artifact_id")
            if ev["status"] == "passed" and aid and ev["task_id"] in tasks:
                art = self.bb.get_artifact(aid)
                if art and art.status in ("verified", "approved"):
                    completed[ev["task_id"]] = aid
        async with self._locks[project_id]:
            left = len(tasks) - len(completed)
            await _emit(on_progress, f"🔄 실패한 단계부터 다시 실행합니다 (완료된 {len(completed)}단계 재사용, 남은 {left}단계)")
            return await self._run_plan(project_id, run.get("thread_id", ""), plan, completed, attachments, on_progress,
                                        final_gate=True, request=request, verb="이어서 시작", note="")

    # ---------------------------------------------------------------- Engine 4.10.0: 손상된 계획
    def plan_block(self, run: Optional[dict[str, Any]]) -> Optional[EngineResult]:
        """저장된 계획의 한글이 깨졌으면 재시도 · 재실행 · 이어 하기를 모델 호출 전에 멈춘다."""
        if not run:
            return None
        raw, _attachments, request = stored_plan(run)
        if not (raw.get("_unreadable") or self._damaged(raw, request)):
            return None
        return EngineResult("blocked", damage_message(), run["project_id"], run.get("thread_id", ""),
                            run_id=run["run_id"])

    @staticmethod
    def _damaged(plan: dict[str, Any], request: str = "") -> bool:
        d = plan_damage(plan, request)
        return d["damaged"] and not d["request_damaged"]

    async def _unreadable_plan(self, event: IncomingEvent, usage: list[dict[str, Any]]) -> EngineResult:
        """새로 받은 계획이 깨졌으면 그 글은 저장하지 않고, 실패한 실행과 입력 원문만 남긴다."""
        run_id = self.telemetry.start_run(event.project_id, event.thread_id, {
            "tier": "tier0_direct", "intent_summary": "실행 계획을 읽지 못함", "subtasks": [], "_unreadable": True,
            "_attachments": list(event.attachments), "_request": event.message})
        await self._publish(run_id, event.project_id, "router", "failed", "실행 계획의 한글이 깨져 저장하지 않았습니다.",
                            usage=usage[-1] if usage else None)
        self.telemetry.finish_run(run_id, "error")
        self._track(event.project_id, run_id, "failed", "실행 계획을 읽지 못함")
        return EngineResult("blocked", damage_message(), event.project_id, event.thread_id, usage=usage, run_id=run_id)

    def execution_route(self) -> dict[str, str]:
        """새로 호출하기 전에 보여 줄 실행 위치와 비용 경로 (지금 요청한 사람 기준)."""
        req = current_requester()
        email = req.email if req else ""
        if self._personal_pc():
            return {"where": "내 PC", "billing": "내 AI 구독으로 실행합니다. PC 실행이 실패하면 팀 API로 자동 전환하지 않습니다."}
        hosted = getattr(self.llm, "hosted_cli", None)
        if email and hosted is not None and hosted.available(email):
            return {"where": "서버에 연결한 내 구독", "billing": "내 AI 구독으로 실행하고, 실패하면 등록한 키나 팀 공용 API 비용이 생길 수 있습니다."}
        if self.has_personal_key(email):
            return {"where": "서버", "billing": "내가 등록한 API 키로 호출하며 사용량만큼 비용이 생깁니다."}
        return {"where": "서버", "billing": "팀 공용 API로 호출하며 팀 비용이 생깁니다."}

    async def preview_plan(self, project_id: str, run_id: str, preview_id: str, message: str = "") -> None:
        """입력 원문으로 계획만 다시 세운다. 직군 작업은 시작하지 않고, 이전 결과를 완료로 넣지도 않는다."""
        run = self.telemetry.get_run(run_id)
        assert run is not None
        _raw, attachments, _req = stored_plan(run)
        text = message.strip() or run_request(self.bb, run)["text"]
        event = IncomingEvent(event_id=f"preview_{uuid.uuid4().hex[:10]}", project_id=project_id,
                              thread_id=run.get("thread_id", ""), source="web",
                              actor=self.requester_actor(), message=text,
                              attachments=attachments)
        try:
            async with self._locks[project_id]:
                blocked = self.budget_block(project_id, event.thread_id)
                if blocked is not None:
                    return self.previews.fail(preview_id, blocked.message)
                plan, u = await self.router.route(self.bb.get_project(project_id), event)
            if self._damaged(plan.model_dump(mode="json"), text):
                return self.previews.fail(preview_id, "새 계획도 한글이 깨져 돌아왔습니다. 트레이의 RD-AX Connect를 업데이트한 뒤 다시 시도하세요.")
            if self.settings.review_on_gate:
                plan = self.apply_review_on_gate(plan)
            self.previews.ready(preview_id, plan, event, u)
        except Exception as exc:  # noqa: BLE001
            log.exception("새 계획 미리보기 실패")
            self.previews.fail(preview_id, friendly_error(str(exc)))

    async def run_preview(self, project_id: str, preview_id: str, on_progress: ProgressFn = None) -> EngineResult:
        """확인한 새 계획을 처음부터 실행한다 (한 번만). 손상된 계획의 산출물은 「검토 대상」으로 남고 재사용하지 않는다."""
        on_progress = self._progress(project_id, on_progress)
        got = self.previews.take(project_id, preview_id)
        if got is None:
            return EngineResult("error", "새 계획 미리보기가 만료되었습니다. 다시 만들어 주세요.", project_id)
        plan, event, u = got
        async with self._locks[project_id]:
            project = self.bb.get_project(project_id)
            if project.pending_human_gate:
                project.pending_human_gate = None
                self.bb.save_project(project)
            return await self._dispatch_plan(event, project, plan, u, [u], on_progress)

    def _personal_pc(self) -> bool:
        """1.11.0: 지금 요청한 팀원이 개인 구독 PC 를 지정했는지 (진행 표시 문구용)."""
        req = current_requester()
        prefs = getattr(getattr(self, "workers", None), "prefs", None)
        try:
            return bool(req and req.email and not req.system and prefs and prefs.selected_pc(req.email))
        except Exception:  # noqa: BLE001
            return False

    def _progress(self, project_id: str, on_progress: ProgressFn) -> ProgressFn:
        """진행 메시지를 원래 콜백(Slack/CLI)과 대시보드(WebSocket) 양쪽으로 보낸다."""
        if getattr(on_progress, "_rdax_wrapped", False):
            return on_progress
        bus = self.events

        async def wrapped(msg: str) -> None:
            bus.broadcast({"type": "progress", "project_id": project_id, "message": msg,
                           "created_at": datetime.now().astimezone().isoformat()})
            if on_progress is not None:
                await on_progress(msg)

        wrapped._rdax_wrapped = True  # type: ignore[attr-defined]
        return wrapped

    async def _publish(self, run_id: str, project_id: str, agent_id: str, status: str, message: str = "",
                       task_id: str = "", usage: Optional[dict[str, Any]] = None, **data: Any) -> None:
        u = usage or {}
        if run_id and status in ("running", "reviewing") and agent_id not in ("router", "human_gate"):
            self._track(project_id, run_id, status)  # v0.62: latest_run_status
        await self.events.publish({
            "run_id": run_id, "project_id": project_id, "agent_id": agent_id, "task_id": task_id,
            "status": status, "message": message[:500],
            "provider": u.get("provider", ""), "model": u.get("model", ""),
            "input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
            "billed_to": u.get("billed_to") or "team",  # v0.8 BYOK
            # 모의 LLM 은 토큰만 기록하고 비용은 0 (실제 과금 아님)
            **({"cost_usd": 0.0, "model": f"mock:{u.get('model', '')}"} if self.settings.mock_llm and u else {}),
            "data": {k: v for k, v in {**data, **_token_meta(u)}.items() if v not in (None, "", [], {})},
        })

    def _gate_status(self, result: "EngineResult") -> str:
        return {"gate": "gate", "completed": "completed", "error": "error", "cancelled": "cancelled",
                "blocked": "blocked"}.get(result.kind, result.kind)

    # ================================================================ v0.2: RAG / PPT MCP
    def _project_names(self, project_id: str) -> list[str]:
        """검토의 웹 검색어에서 뺄 과제 이름: 개요서 제목 · 과제 코드."""
        meta = self.ax.project_meta(project_id)
        return [str(meta["brief"].get("title") or ""), str(meta["project_code"])]

    async def _search_knowledge(self, query: str, project_id: str) -> list[dict[str, Any]]:
        assert self.mcp is not None
        try:  # v0.7: 팀장이 승인한 동의어·약어로 쿼리 확장 (RETRIEVAL 버킷)
            from .pipeline_improver import expand_query

            query = expand_query(query, self._synonyms_fn())
        except Exception:  # noqa: BLE001
            log.debug("쿼리 확장 실패", exc_info=True)
        return await self.mcp.search_knowledge(query, project_id, top_k=self.settings.rag_top_k)

    async def ingest_attachments(self, project_id: str, paths: list[str], on_progress: ProgressFn = None,
                                 tier: str = "project", domain: str = "general") -> list[dict[str, Any]]:
        """PDF/PPTX 첨부를 지식창고에 등록. 다른 형식은 건너뛴다."""
        docs = [p for p in paths if p.lower().endswith((".pdf", ".pptx"))]
        if not docs:
            return []
        on_progress = self._progress(project_id, on_progress)
        if self.mcp is None:
            await _emit(on_progress, "⚠️ MCP 가 꺼져 있어(MCP_ENABLED=0) 첨부 문서를 지식창고에 등록하지 않았습니다.")
            return []
        results = []
        for path in docs:
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
            await _emit(on_progress, f"📚 [RAG] {name} 멀티모달 분석 중...")
            try:
                res = await self.mcp.ingest_document(path, tier, project_id, domain)
                results.append(res)
                await _emit(on_progress, f"📚 첨부 문서 {res.get('pages', 0)}페이지 멀티모달 분석 및 "
                                         f"{'프로젝트' if tier == 'project' else tier} 지식창고 등록 완료 ({name})")
            except Exception as exc:  # noqa: BLE001
                log.exception("문서 인덱싱 실패: %s", path)
                results.append({"source_file": name, "error": str(exc)})
                await _emit(on_progress, f"❌ [RAG] {name} 등록 실패: {exc}")
        return results

    async def _build_pptx(self, project_id: str, artifact: Artifact, on_progress: ProgressFn) -> tuple[list[str], list[str]]:
        """ppt_builder 산출물의 SlideDeckSpec 으로 .pptx 생성 (PPT MCP). (files, notes)"""
        deck_path = deck_path_for(artifact)
        if not deck_path.exists():
            return [], ["⚠️ 슬라이드 스펙(JSON)이 없어 .pptx 를 만들지 못했습니다."]
        if self.mcp is None:
            return [], [f"ℹ️ MCP 가 꺼져 있어 .pptx 대신 스토리보드만 저장했습니다: {deck_path}"]
        await _emit(on_progress, "🖼️ [PPT MCP] 템플릿 주입 → 차트 생성 → Visual QA 중...")
        project = self.bb.get_project(project_id)
        filename = f"{safe_name(project.project_name)}_exec_pitch_v{artifact.version}.pptx"
        spec_json = deck_path.read_text(encoding="utf-8")
        partial = self._ppt_partial.pop(project_id, None)
        res: Optional[dict[str, Any]] = None
        if partial and partial.get("prev_artifact") is not None:
            try:
                partial["slide_nos"] = changed_slide_numbers(load_deck(partial["prev_artifact"]), load_deck(artifact))
            except Exception:  # noqa: BLE001
                partial["slide_nos"] = []
        if partial and partial.get("slide_nos"):
            # 코어 PR 4: 바뀐 장만 갱신한다. 수동 편집된 장은 보존하고 `Nb (AX 정정안)` 을 덧붙인다.
            await _emit(on_progress, "🖼️ [PPT MCP] 바뀐 장만 부분 갱신 중 (수동 편집 장 보존)...")
            try:
                res = await self.mcp.update_presentation_slides(
                    project_id, spec_json, partial["slide_nos"], base_pptx_path=partial.get("base_pptx_path", ""),
                    enable_visual_qa=self.settings.ppt_visual_qa)
            except Exception as exc:  # noqa: BLE001
                log.warning("PPT 부분 갱신 불가 → 전체 생성으로 전환: %s", exc)
                await _emit(on_progress, f"ℹ️ 부분 갱신 불가({exc}) → 전체 생성으로 전환합니다.")
        if res is None:
            stage = {}
            try:
                gps = self.plans.gps(project_id) if self.plans is not None else None
                stage = (gps or {}).get("current") or {}
            except Exception:  # noqa: BLE001
                log.debug("작업 GPS 조회 실패", exc_info=True)
            try:
                kwargs: dict[str, Any] = {}
                if stage.get("stage_id"):
                    kwargs = {"stage_id": stage["stage_id"], "stage_title": stage.get("title", "")}
                res = await self.mcp.build_presentation(spec_json, project_id, filename,
                                                        self.settings.ppt_visual_qa, **kwargs)
            except Exception as exc:  # noqa: BLE001
                log.exception("PPT 생성 실패")
                return [], [f"❌ .pptx 생성 실패: {exc}"]
        if not res.get("pptx_path"):
            return [], [f"❌ .pptx 생성 실패: {res.get('error', '알 수 없는 오류')}"]
        fixes = len(res.get("qa_fix_log", []))
        method = res.get("render_method", "")
        qa = qa_label(res) + (f", 자동 수정 {fixes}건" if fixes else "")
        if method in ("none", "disabled"):
            qa += ", 이미지 검수 생략(텍스트 넘침 추정만)"
        head = "PPT 부분 갱신 완료" if res.get("parent_deck_id") else "PPT 생성 완료"
        note = f"📎 {head} ({res.get('slide_count')}장, {qa}): {res.get('pptx_path')}"
        if res.get("parent_deck_id"):
            note += ("\n🔁 교체: " + (", ".join(f"#{n}" for n in res.get("replaced") or []) or "없음")
                     + " · 수동 편집 보존 + 정정안: " + (", ".join(res.get("inserted") or []) or "없음"))
        files = [res["pptx_path"]]
        if res.get("diff_report_path"):
            files.append(res["diff_report_path"])
        if res.get("external_pptx_path"):
            files.append(res["external_pptx_path"])
        # v0.62.1: 미해결 QA 항목을 슬라이드별로 Slack·대시보드에 바로 보여주고, 상세 보고서 파일도 남긴다
        remaining = qa_remaining_lines(res)
        if remaining:
            note += "\n🔎 *미해결 QA 항목 (슬라이드별)* — 승인 전에 해당 장을 직접 확인해 주세요\n" + "\n".join(remaining[:8])
            if len(remaining) > 8:
                note += f"\n… 외 {len(remaining) - 8}건 (QA 보고서 파일 참고)"
            try:  # 미해결이 있을 때만 상세 보고서 파일을 함께 올린다
                files.append(write_qa_report(Path(res["pptx_path"]), res))
            except Exception:  # noqa: BLE001
                log.warning("QA 보고서 저장 실패", exc_info=True)
        await _emit(on_progress, note)
        return files, [note]

    # ================================================================ 진입점
    async def _context_sidecar(self, event: IncomingEvent) -> list[dict[str, Any]]:
        """Engine 3.0.0: 요청 처리의 보조 작업 (첨부 Vision 기억 · 과제 기억 갱신 · 일정/할 일 의도 반영).
        hot_path_async 면 백그라운드에서 돌고, 실패해도 본 요청에는 영향이 없다. 과제별로 직렬화한다."""
        usage: list[dict[str, Any]] = []
        async with self._mem_locks[event.project_id]:
            # Engine 2.3: Slack 대화 원본·멀티모달 첨부 → .md 축약 기억 및 온톨로지 동기화 (요청자 개인 구독 토큰 우선)
            for att_path in event.attachments or ():
                try:
                    await self.memory.record_multimodal_file(event.project_id, Path(att_path))
                except Exception:  # noqa: BLE001
                    log.debug("멀티모달 기억 요약 실패(%s)", att_path, exc_info=True)
            try:
                mem_res = await self.memory.refresh_context(event.project_id, latest_request=event.message)
                if mem_res.get("usage"):
                    usage.append(mem_res["usage"])
            except Exception:  # noqa: BLE001
                log.debug("프로젝트 기억 갱신 실패(%s)", event.project_id, exc_info=True)
            # Engine 2.5: 팀원 자연어 대화에서 일정/할 일 의도 실시간 추출 및 반영
            if event.actor.is_human and event.source in ("slack", "web") and (event.message or "").strip():
                try:
                    req = current_requester()
                    await self.daily.extract_and_apply_intent(
                        event.project_id,
                        event.message,
                        slack_user_id=(event.actor.id[len("slack_"):] if event.actor.id.startswith("slack_") else ""),
                        email=(req.email if req else ""),
                    )
                except Exception:  # noqa: BLE001
                    log.debug("실시간 의도 반영 실패(%s)", event.project_id, exc_info=True)
        return usage

    @staticmethod
    def apply_review_on_gate(plan: TaskPlan) -> TaskPlan:
        """Engine 3.0.0 Review-on-Gate: 단일 에이전트 단발 작업(tier1_targeted, 하위 작업 1건)은 교차 모델 리뷰를 생략한다.
        Playbook(tier2) · 다중 에이전트 작업 · 최종 산출물(PPT 등 별도 경로) · 사람 승인 게이트는 그대로 교차 리뷰한다.
        0토큰 규칙 검증(python:rules)은 항상 돈다."""
        if plan.tier == "tier1_targeted" and len(plan.subtasks) == 1:
            for t in plan.subtasks:
                if t.agent_id not in GATE_REVIEW_AGENTS:
                    t.require_llm_review = False
        return plan

    async def handle_event(self, event: IncomingEvent, on_progress: ProgressFn = None,
                           project_name: Optional[str] = None) -> EngineResult:
        """Engine 4.17.0(AI-01): 과제 지시 한 건을 관측한다. 처리는 _handle_event 가 하고 여기서는 결과를 기록만 한다."""
        trace = self._observe_begin(event)
        result: Optional[EngineResult] = None
        try:
            result = await self._handle_event(event, on_progress, project_name)
            return result
        finally:
            self._observe_finish(trace, event, result)

    def _observe_begin(self, event: IncomingEvent) -> Any:
        from .ai_observe import NULL

        store = getattr(self, "observe", None)
        if store is None or not event.actor.is_human:
            return NULL
        req = current_requester()
        return store.begin(surface="command", message=event.message, actor=(req.email if req else "") or event.actor.id,
                           project_id=event.project_id)

    def _observe_finish(self, trace: Any, event: IncomingEvent, result: Optional["EngineResult"]) -> None:
        if not trace.id:
            return
        try:
            scope = self.router.scopes.pop(event.event_id, None)
            if scope:
                trace.scope(scope)
            if result is not None:
                trace.add_calls(result.usage)
                if result.message:
                    trace.first()  # 과제 지시는 결과가 한 번에 나온다. 첫 내용 = 결과 시각
                    trace.text(result.message)
            kind = result.kind if result is not None else "error"
            status = {"clarify": "clarify", "error": "failed", "blocked": "blocked", "cancelled": "failed"}.get(kind, "ok")
            trace.finish(status, mode=kind, error=(result.message if result is not None and status == "failed" else
                                                    ("other" if result is None else "")), run_id=result.run_id if result else "")
        except Exception:  # noqa: BLE001
            log.debug("과제 지시 관측 기록 실패", exc_info=True)

    async def _handle_event(self, event: IncomingEvent, on_progress: ProgressFn = None,
                            project_name: Optional[str] = None) -> EngineResult:
        on_progress = self._progress(event.project_id, on_progress)
        from .worker_hub import set_current_project

        set_current_project(event.project_id)  # v0.85: 워커 스트림을 이 과제의 'AI 분석 작업 현황'에 표시
        if event.actor.id.startswith("slack_"):  # v0.8: Slack 멘션한 팀원의 개인 키 우선
            self.bind_requester(slack_user_id=event.actor.id[len("slack_"):])
        async with self._locks[event.project_id]:
            self.bb.log_event(event)
            project = self.bb.get_project(event.project_id, project_name)

            gate = project.pending_human_gate
            if gate and gate.get("kind") == "stage_input":  # Stage 2 / 트레이드오프 조건 입력 대기
                project.pending_human_gate = None
                self.bb.save_project(project)
                if gate.get("stage") == TRADEOFF:
                    return await self._start_tradeoff_locked(event.project_id, gate.get("thread_id") or event.thread_id,
                                                             event.message, on_progress, event.attachments)
                return await self._start_stage2_locked(event.project_id, gate.get("thread_id") or event.thread_id,
                                                       event.message, on_progress, event.attachments)
            if gate and gate.get("awaiting_feedback"):
                return await self._resume_locked(event.project_id, "revise", event.message, on_progress)

            # v0.62: AI 결과가 있었던 스레드에 사람이 교정·지적을 남기면 경험 규칙 후보로 학습 (백그라운드)
            latest = self.bb.get_latest_run(event.project_id)
            if (event.actor.is_human and latest.get("latest_run_id") and event.thread_id
                    and not event.thread_id.startswith("cli")):
                prev = self.telemetry.get_run(latest["latest_run_id"])
                if prev and prev.get("thread_id") == event.thread_id:
                    self.learn_from_human(event.project_id, event.message, run_id=latest["latest_run_id"])

            blocked = self.budget_block(event.project_id, event.thread_id)  # v0.61: 일일 비용 차단기
            if blocked is not None:
                return blocked
            usage: list[dict[str, Any]] = []
            if self.settings.hot_path_async:
                # Engine 3.0.0: 기억 갱신 · 의도 추출 · 첨부 Vision 요약은 라우팅과 분리해 백그라운드에서 처리한다.
                # 라우터는 직전까지 저장된 기억 스냅샷(build_context_block)을 읽는다.
                self._spawn(self._context_sidecar(event))
            else:
                usage.extend(await self._context_sidecar(event))
            await _emit(on_progress, "🔄 [Router] 요청 분석 중...")
            try:
                plan, u = await self.router.route(project, event)
            except Exception as exc:  # noqa: BLE001
                log.exception("라우팅 실패")
                return EngineResult("error", f"❌ 라우팅 실패: {exc}", event.project_id, event.thread_id)
            usage.append(u)
            if self._damaged(plan.model_dump(mode="json"), event.message):
                return await self._unreadable_plan(event, usage)
            if self.settings.review_on_gate:
                plan = self.apply_review_on_gate(plan)
            return await self._dispatch_plan(event, project, plan, u, usage, on_progress)

    async def _dispatch_plan(self, event: IncomingEvent, project: ProjectState, plan: TaskPlan, u: dict[str, Any],
                             usage: list[dict[str, Any]], on_progress: ProgressFn) -> EngineResult:
        """라우팅된 계획을 갈래에 맞게 실행한다 (과제 잠금 안에서 부른다)."""
        with by_ai():
            project = self.bb.apply_charter_updates(project, plan.charter_updates)
        if plan.tier == "tier_clarify":
            run_id = self.telemetry.start_run(event.project_id, event.thread_id, plan.model_dump(mode="json"))
            self._track(event.project_id, run_id, "running", plan.intent_summary or event.message)
            await self._publish(run_id, event.project_id, "router", "passed",
                                f"역질문 명확화: {plan.intent_summary}", usage=u)
            self.telemetry.finish_run(run_id, "clarify")
            self._track(event.project_id, run_id, "completed")
            msg = plan.direct_answer or (
                "정확한 공학 구현안을 제안하기 위해 아래 사항을 먼저 확인해 주세요:\n"
                + "\n".join(f"{i}. {q}" for i, q in enumerate(plan.clarification_questions, 1))
            )
            return EngineResult("clarify", msg, event.project_id, event.thread_id, plan=plan, usage=usage)

        if plan.tier == "tier0_direct":
            run_id = self.telemetry.start_run(event.project_id, event.thread_id, plan.model_dump(mode="json"))
            self._track(event.project_id, run_id, "running", plan.intent_summary or event.message)
            await self._publish(run_id, event.project_id, "router", "passed", f"직접 답변: {plan.intent_summary}",
                                usage=u)
            self.telemetry.finish_run(run_id, "direct")
            self._track(event.project_id, run_id, "completed")
            return EngineResult("direct", plan.direct_answer or plan.intent_summary,
                                event.project_id, event.thread_id, plan=plan, usage=usage)

        # v0.7: 아이디어방에서는 풀코스 Playbook 대신 개요서 갱신 + [정식 과제 발의] 안내
        meta = self.ax.project_meta(event.project_id)
        if meta["lifecycle_stage"] == "IDEA" and plan.tier == "tier2_playbook" \
                and plan.playbook_id in HEAVY_PLAYBOOKS:
            await _emit(on_progress, "🧪 아이디어방 단계라 정식 파이프라인 대신 프로젝트 개요서를 갱신합니다.")
            res = await self._update_brief_locked(event.project_id, event.thread_id, event.attachments,
                                                  event.message, on_progress)
            res.usage = usage + res.usage
            return res
        self._apply_track(event.project_id, plan)
        if plan.playbook_id in PLAYBOOK_PHASE:
            project.phase = PLAYBOOK_PHASE[plan.playbook_id]  # type: ignore[assignment]
            self.bb.save_project(project)

        label = plan.playbook_id or "단발 업무"
        await _emit(on_progress, f"🧭 [Router] {plan.tier} / {label}: {plan.intent_summary}")
        result = await self._run_plan(event.project_id, event.thread_id, plan, {}, event.attachments,
                                      on_progress, final_gate=True, request=event.message,
                                      pre_usage=[("router", f"{plan.tier} / {label}: {plan.intent_summary}", u)])
        result.usage = usage + result.usage
        return result

    async def resume(self, project_id: str, action: Literal["approve", "revise", "view"],
                     feedback: Optional[str] = None, on_progress: ProgressFn = None,
                     expect_run_id: Optional[str] = None) -> EngineResult:
        """expect_run_id (5.0 단위 16): 누른 사람이 본 게이트의 표식. 잠금을 잡은 뒤 다시 대조해, 그사이 다른 곳에서
        그 게이트를 처리하고 새 게이트가 열렸어도 이전 결정을 새 게이트에 적용하지 않는다."""
        on_progress = self._progress(project_id, on_progress)
        async with self._locks[project_id]:
            if expect_run_id is not None and action != "view":
                from .decision_once import gate_gone_text, gate_token

                gate = self.bb.get_project(project_id).pending_human_gate
                if not gate or gate_token(gate) != expect_run_id:
                    return EngineResult("info", gate_gone_text(self, project_id), project_id)
            return await self._resume_locked(project_id, action, feedback, on_progress)

    async def resume_after_gate(self, project_id: str, on_progress: ProgressFn = None,
                                expect_run_id: Optional[str] = None) -> EngineResult:
        """v0.4: 대시보드 승인 버튼 → HumanGate 승인 후 이어서 실행."""
        return await self.resume(project_id, "approve", on_progress=on_progress, expect_run_id=expect_run_id)

    def set_gate_meta(self, project_id: str, **meta: Any) -> None:
        """대기 중인 게이트에 부가 정보(Slack 메시지 ts 등)를 기록한다."""
        project = self.bb.get_project(project_id)
        if project.pending_human_gate:
            project.pending_human_gate.update(meta)
            self.bb.save_project(project)

    def baseline_text(self, project_id: str) -> str:
        """AI 실행에 넣을 승인된 과제 기준. 결과는 팀 전체가 보므로 팀장 전용 산출물이 연결된 항목은 누가 시켰든 뺀다."""
        secret = {aid for aid, m in self.ops.artifact_meta(project_id).items() if m["visibility"] == "lead_only"}
        return self.baselines.prompt_text(project_id, secret)

    def _shared_evidences(self, project_id: str) -> list[dict[str, Any]]:
        """Platform 1.21: 리서치 보고서가 참고할 팀 공유(Slack) 근거. 정정으로 대체된 이전 값은 뺀다."""
        rev = self.ax.evidence_revision_map(project_id)
        inputs = {i["url_path"] for i in self.collab.list_inputs(project_id) if i.get("material")}
        return [e for e in self.ax.list_evidences(project_id=project_id, limit=60)
                if (e.get("sub_agent") == "slack_shared" or
                    (e.get("sub_agent") == "team_input" and e["source_ref"] in inputs))
                and not rev.get(e["id"], {}).get("superseded_by")]

    async def update_charter(self, project_id: str, updates: dict[str, Any],
                             base: Optional[dict[str, Any]] = None) -> Any:
        _before, charter = await self.update_charter_tracked(project_id, updates, base)
        return charter

    async def update_charter_tracked(self, project_id: str, updates: dict[str, Any],
                                     base: Optional[dict[str, Any]] = None) -> tuple[dict[str, Any], Any]:
        """v0.4: 대시보드에서 PoC 헌장 직접 수정.
        Platform 1.21: base(편집을 시작할 때 읽은 값)가 오면, 같은 항목을 다른 사람이 먼저 바꿨을 때만
        CharterConflict 를 낸다. 서로 다른 항목의 수정은 모두 유지된다."""
        async with self._locks[project_id]:
            project = self.bb.get_project(project_id)
            charter = project.charter.model_dump()
            before = dict(charter)
            if base is not None:
                # 4.86.0 (ADR 086): 세 값 대조를 공통 규칙으로. 숫자 표기 차이는 같은 값, 편집 시작 값이 없는 칸은 현재와 다를 때 충돌
                from .blackboard import CHARTER_LABELS
                from .edit_conflict import merge

                m = merge({k: v for k, v in base.items() if k in charter}, charter,
                          {k: v for k, v in updates.items() if k in charter}, labels=CHARTER_LABELS)
                if m.conflicts:
                    raise CharterConflict(m.conflicts, charter)
                updates = m.apply
            for key, value in updates.items():
                if key in charter:
                    charter[key] = value
            project.charter = project.charter.model_validate(charter)
            self.bb.save_project(project)
            self.events.broadcast({"type": "project", "project_id": project_id, "message": "과제 핵심 목표 수정"})
            return before, project.charter

    async def rerun_task(self, project_id: str, run_id: str, task_id: str, on_progress: ProgressFn = None) -> EngineResult:
        """v0.4: 대시보드의 [이 에이전트 재실행] — 지난 실행의 같은 태스크를 단독 재실행한다."""
        on_progress = self._progress(project_id, on_progress)
        run = self.telemetry.get_run(run_id)
        if not run or run["project_id"] != project_id:
            return EngineResult("error", "실행 기록을 찾을 수 없습니다.", project_id)
        damaged = self.plan_block(run)
        if damaged is not None:
            return damaged
        raw_plan, _attachments, request = stored_plan(run)
        plan = TaskPlan.model_validate(raw_plan)
        task = next((t for t in plan.subtasks if t.task_id == task_id), None)
        if task is None:
            return EngineResult("error", f"태스크 {task_id} 가 실행 계획에 없습니다.", project_id)
        # 선행 태스크가 남긴 산출물을 입력으로 넘긴다
        produced: dict[str, str] = {}
        for ev in self.telemetry.list_events(project_id, limit=2000):
            if ev["run_id"] == run_id and ev["status"] == "passed" and ev["data"].get("artifact_id"):
                produced[ev["task_id"]] = ev["data"]["artifact_id"]
        inputs = list(dict.fromkeys(task.input_artifact_ids + [produced[d] for d in task.depends_on if d in produced]))
        single = task.model_copy(update={"depends_on": [], "input_artifact_ids": inputs})
        sub = TaskPlan(tier="tier1_targeted", intent_summary=f"재실행: {AGENT_SPECS[task.agent_id].display_name}",
                       subtasks=[single])
        async with self._locks[project_id]:
            await _emit(on_progress, f"🔄 [대시보드] {AGENT_SPECS[task.agent_id].display_name} 재실행")
            return await self._run_plan(project_id, run.get("thread_id", ""), sub, {}, [], on_progress, final_gate=False,
                                        request=request, note="")

    # ================================================================ v0.3: Stage 2 / 트레이드오프
    def request_stage_input(self, project_id: str, thread_id: str, stage: str) -> EngineResult:
        """모달을 못 열 때: 다음 스레드 메시지를 Stage 2 피드백 / 변경 조건으로 받도록 대기 상태를 건다."""
        self._set_gate(project_id, {"kind": "stage_input", "stage": stage, "thread_id": thread_id})
        if stage == TRADEOFF:
            msg = ("🔄 분석할 사양/조건 변경을 이 스레드에 입력해 주세요.\n"
                   "예: _배터리를 2000mAh → 1200mAh 로 줄이고 무게 150g 이하_")
        else:
            msg = ("🚀 경영진 피드백(예산·일정·조건)을 이 스레드에 입력해 주세요. 없으면 '없음' 이라고 써 주세요.\n"
                   "예: _예산 500만 원 이내로 줄이고 6주 내 시연_")
        return EngineResult("info", msg, project_id, thread_id)

    def design_basis(self, pid):
        meta = self.ax.project_meta(pid)
        if meta["lifecycle_stage"] != "ACTIVE":
            return None, "정식 진행 과제에서 시작할 수 있습니다."
        if meta["track_type"] not in ("circuit_device", "integrated_poc", "fw_algorithm"):
            return None, "회로·소자, 펌웨어 또는 통합 프로토타입 트랙을 선택하세요."
        if self.bb.get_project(pid).pending_human_gate:
            return None, "먼저 대기 중인 검토 또는 답변을 처리하세요."
        research = next((a for a in reversed(self.bb.list_artifacts(pid)) if a.artifact_type == "research"), None)
        if not research:  # 4.30.0: 한 번도 돌리지 않은 과제에 「실패 단계를 확인하세요」라고 하지 않는다
            return None, "심층리서치를 먼저 마치면 기술을 확정하고 설계를 시작할 수 있습니다."
        if research.status not in ("verified", "approved"):
            return None, "검토를 통과한 심층리서치가 필요합니다. AI 분석 흐름도에서 실패 단계를 확인하세요."
        return research, ""

    async def design_from_research(self, pid, thread, technology, basis_id, on_progress=None):
        from .worker_hub import set_current_project
        set_current_project(pid)
        async with self._locks[pid]:
            research, reason = self.design_basis(pid)
            if not research or research.artifact_id != basis_id:
                return EngineResult("error", reason or "연구 결과가 바뀌었습니다. 다시 확인하세요.", pid, thread)
            request = f"확정 기술: {technology}. 연구 근거: {research.summary.headline}. 미확정 조건과 검증 항목을 구분한다."
            tasks = load_playbook("pb_proto_plan", request)
            for task in tasks:
                task.input_artifact_ids = [basis_id]
                if task.agent_id == "hw_eng":
                    task.instruction += " 구동 회로, 전원·배터리 및 충전·보호 회로, MCU 선정 근거와 핀·통신 인터페이스를 순서대로 명세한다."
                if task.agent_id == "fw_eng":
                    task.instruction += " 선정한 MCU의 주변장치, 충전 상태 처리, 오류 시 안전 정지와 펌웨어 시험 항목을 명세한다."
                if task.agent_id == "pmo_wbs":
                    task.depends_on = ["t1_hw", "t2_me", "t3_fw"]
            plan = TaskPlan(tier="tier2_playbook", playbook_id="pb_proto_plan",
                            intent_summary="기술 확정 → 회로·펌웨어 설계 및 검증 계획", subtasks=tasks)
            self._apply_track(pid, plan)
            blocked = self.budget_block(pid, thread)
            if blocked is not None:
                return blocked
            project = self.bb.get_project(pid)
            project.phase = "proto_plan"
            self.bb.save_project(project)
            return await self._run_plan(pid, thread, plan, {}, [], self._progress(pid, on_progress), final_gate=False,
                                        note=f"확정 기술: {technology}")

    async def start_stage2(self, project_id: str, thread_id: str, feedback: str = "",
                           on_progress: ProgressFn = None, attachments: Optional[list[str]] = None) -> EngineResult:
        on_progress = self._progress(project_id, on_progress)
        async with self._locks[project_id]:
            return await self._start_stage2_locked(project_id, thread_id, feedback, on_progress, attachments or [])

    async def start_tradeoff(self, project_id: str, thread_id: str, change_request: str,
                             on_progress: ProgressFn = None, attachments: Optional[list[str]] = None) -> EngineResult:
        on_progress = self._progress(project_id, on_progress)
        async with self._locks[project_id]:
            return await self._start_tradeoff_locked(project_id, thread_id, change_request, on_progress, attachments or [])

    async def _extract_charter(self, project_id: str, feedback: str) -> tuple[Optional[dict[str, Any]], dict[str, Any]]:
        if not feedback.strip() or feedback.strip() in ("없음", "없어", "없습니다", "-", "no", "none"):
            return None, {}
        project = self.bb.get_project(project_id)
        provider = self.settings.resolve_provider("claude")
        model = self.settings.model_for(provider)
        prompt = ("<current_charter>\n" + project.charter.model_dump_json(indent=1) + "\n</current_charter>\n"
                  f"<request>\n{feedback}\n</request>")
        try:
            upd, usage = await self.llm.generate_structured(provider, model, CHARTER_PROMPT, prompt, CharterUpdateLLM)
        except Exception as exc:  # noqa: BLE001  헌장 추출 실패는 피드백 원문 지시로 대신한다
            log.warning("헌장 변경 추출 실패: %s", exc)
            return None, {}
        return (upd.to_dict() or None), usage

    async def _start_stage2_locked(self, project_id: str, thread_id: str, feedback: str, on_progress: ProgressFn,
                                   attachments: list[str]) -> EngineResult:
        project = self.bb.get_project(project_id)
        project.pending_human_gate = None
        self.bb.save_project(project)
        await _emit(on_progress, "🚀 [Stage 2] 경영진 피드백 반영 → 상세 개발계획(WBS) 수립 시작")
        updates, u = await self._extract_charter(project_id, feedback)
        usage = [u] if u else []
        with by_ai():
            project = self.bb.apply_charter_updates(self.bb.get_project(project_id), updates)
        project.phase = "proto_plan"
        self.bb.save_project(project)
        if updates:
            shown = ", ".join(f"{CHARTER_LABELS.get(k, k)} {v:,}" if isinstance(v, int) else f"{CHARTER_LABELS.get(k, k)} {v}" for k, v in updates.items())
            await _emit(on_progress, f"📝 과제 핵심 목표 업데이트: {shown}")
        fb = feedback.strip()
        request = "경영진 승인된 PoC 의 시제품 상세 설계와 WBS" + (f" (경영진 피드백: {fb})" if fb else "")
        plan = TaskPlan(tier="tier2_playbook", playbook_id="pb_proto_plan",
                        intent_summary="Stage 2 시제품 상세 개발계획(WBS) 수립", charter_updates=updates,
                        subtasks=load_playbook("pb_proto_plan", request))
        self._apply_track(project_id, plan)
        res = await self._run_plan(project_id, thread_id, plan, {}, attachments, on_progress, final_gate=False, note=fb,
                                   pre_usage=[("router", "경영진 피드백 → 헌장 변경 추출", u)] if u else None)
        res.usage = usage + res.usage
        return res

    async def _start_tradeoff_locked(self, project_id: str, thread_id: str, change_request: str, on_progress: ProgressFn,
                                     attachments: list[str]) -> EngineResult:
        project = self.bb.get_project(project_id)
        project.pending_human_gate = None
        self.bb.save_project(project)
        if not change_request.strip():
            return self.request_stage_input(project_id, thread_id, TRADEOFF)
        await _emit(on_progress, "🔄 [Trade-off] HW/FW/ME/사업 영향도 병렬 분석 시작")
        plan = TaskPlan(tier="tier2_playbook", playbook_id="pb_spec_tradeoff",
                        intent_summary=f"사양 변경 영향도 분석: {change_request.strip()[:60]}",
                        subtasks=load_playbook("pb_spec_tradeoff", change_request.strip()))
        self._apply_track(project_id, plan)
        return await self._run_plan(project_id, thread_id, plan, {}, attachments, on_progress, final_gate=False,
                                    note=change_request)

    # ================================================================ v0.7: 트랙 · 아이디어방 · 정식 발의
    def _apply_track(self, project_id: str, plan: TaskPlan) -> list[str]:
        """트랙에서 제외되는 직군 태스크를 뺀다 (예: 회로·소자 검증형 → 기구(ME) 제외)."""
        if not plan.subtasks:
            return []
        from .tracks import apply_track

        track = self.ax.project_meta(project_id)["track_type"]
        plan.subtasks, removed = apply_track(plan.subtasks, track)
        if removed:
            log.info("트랙 %s: %s 단계 제외", track, ", ".join(removed))
        return removed

    async def update_brief(self, project_id: str, thread_id: str = "", attachments: Optional[list[str]] = None,
                           message: str = "", on_progress: ProgressFn = None, instruction: str = "") -> EngineResult:
        """개요서 다시 쓰기. instruction(3.5.0)은 「이렇게 고쳐라」 직접 지시로 대화 · 자료보다 먼저 반영한다."""
        on_progress = self._progress(project_id, on_progress)
        from .worker_hub import set_current_project
        set_current_project(project_id)  # 1.12.0: 내 PC AI 단계 알림에 과제를 붙인다
        async with self._locks[project_id]:
            return await self._update_brief_locked(project_id, thread_id, attachments or [], message, on_progress,
                                                   instruction)

    async def _update_brief_locked(self, project_id: str, thread_id: str, attachments: list[str], message: str,
                                   on_progress: ProgressFn, instruction: str = "") -> EngineResult:
        from .intake_brief import brief_markdown

        await _emit(on_progress, "📝 [AI Intake] 업로드 자료와 대화를 읽는 중...")
        if self._personal_pc():
            await _emit(on_progress, "💻 내 PC의 개인 AI로 개요서 쓰는 중 · PC 알림에서 실행을 승인하세요...")
        else:
            await _emit(on_progress, "🧠 AI가 개요서를 다시 쓰는 중...")
        try:
            brief, u = await self.intake.generate(project_id, attachments=attachments, message=message,
                                                  instruction=instruction)
        except Exception as exc:  # noqa: BLE001
            log.exception("개요서 생성 실패")
            return EngineResult("error", f"❌ 개요서 생성 실패: {friendly_error(str(exc))}", project_id, thread_id)
        await _emit(on_progress, "💾 개요서를 저장하고 화면에 반영하는 중...")
        run_id = self.telemetry.start_run(project_id, thread_id, {"tier": "intake", "playbook_id": "intake_brief",
                                                                  "intent_summary": "AI Intake 개요서 갱신",
                                                                  "subtasks": []})
        await self._publish(run_id, project_id, "router", "passed", f"AI Intake 개요서: {brief.get('title', '')}",
                            usage=u)
        self.telemetry.finish_run(run_id, "direct")
        self.events.broadcast({"type": "project", "project_id": project_id, "message": "개요서 갱신"})
        meta = self.ax.project_meta(project_id)
        incubating = meta["lifecycle_stage"] == "IDEA"
        head = "🧪 *아이디어방 · 프로젝트 개요서 (AI 재구성)*" if incubating else "📝 *프로젝트 개요서 갱신*"
        tail = ("\n\n_자료를 더 올리거나 스레드에서 논의하면 개요서가 계속 갱신됩니다. 준비되면 팀장님이 [정식 과제 발의] 를 눌러 주세요._"
                if incubating else "")
        return EngineResult("info", head + "\n\n" + brief_markdown(brief) + tail, project_id, thread_id, usage=[u],
                            next_actions=[PROMOTE] if incubating else [], run_id=run_id)

    async def promote(self, project_id: str, track_type: str = "", thread_id: str = "", *,
                      run_research: bool = True, on_progress: ProgressFn = None,
                      brief_updates: Optional[dict[str, Any]] = None, project_code: str = "") -> EngineResult:
        """아이디어방 → 정식 과제 (트랙·개요서 확정, 과제 코드 부여). run_research 면 심층리서치(5-Subagent)까지 실행.
        v0.8: 팀장이 발의 모달에서 고친 개요서 항목(brief_updates)과 과제 코드를 먼저 반영한다."""
        on_progress = self._progress(project_id, on_progress)
        from .worker_hub import set_current_project
        set_current_project(project_id)
        async with self._locks[project_id]:
            from .tracks import get_track

            project = self.bb.get_project(project_id)
            meta = self.ax.project_meta(project_id)
            brief = meta.get("brief") or {}
            if not brief:
                brief, _u = await self.intake.generate(project_id)
            if brief_updates:
                brief = {**brief, **{k: v for k, v in brief_updates.items() if v not in (None, "")}}
                self.ax.save_brief(project_id, brief)
            track = track_type or brief.get("recommended_track") or meta["track_type"]
            info = self.ax.promote(project_id, track, project_code.strip())
            t = get_track(info["track_type"])
            project = self.bb.get_project(project_id)
            updates: dict[str, Any] = {}
            if not project.charter.target_demo_weeks and brief.get("total_weeks"):
                updates["target_demo_weeks"] = int(brief["total_weeks"])
            if not project.charter.core_hypothesis and brief.get("necessity"):
                updates["core_hypothesis"] = str(brief["necessity"])[:300]
            with derived("개요서 값으로 채움"):
                if updates:
                    project = self.bb.apply_charter_updates(project, updates)
                if brief.get("title") and project.project_name in ("", project_id):
                    project.project_name = brief["title"][:80]
                    self.bb.save_project(project)
            self.events.broadcast({"type": "project", "project_id": project_id,
                                   "message": f"정식 과제 발의: {info['project_code']}"})
            msg = (f"✅ *정식 과제 발의 완료* · {info['project_code']} · 트랙: {t.name}\n"
                   f"• 단계: {' → '.join(s.label for s in t.stages)}\n• 제외: {t.excluded_label}")
            await _emit(on_progress, msg)
            if not run_research:
                return EngineResult("info", msg, project_id, thread_id)
            request = (brief.get("title") or project.project_name) + (
                f" — 필요성: {brief.get('necessity')}" if brief.get("necessity") else "")
            plan = TaskPlan(tier="tier2_playbook", playbook_id="pb_deep_research",
                            intent_summary="정식 발의 → 심층리서치 (Lead + Sub-Agents, 근거 등급)",
                            subtasks=load_playbook("pb_deep_research", request))
            res = await self._run_plan(project_id, thread_id, plan, {}, [], on_progress, final_gate=False,
                                       auto="정식 과제 등록")
            res.message = msg + "\n\n" + res.message
            return res

    async def report_bottleneck_from_text(self, project_id: str, text: str, *, reporter: str = "",
                                          owner_email: str = "", source: str = "slack") -> dict[str, Any]:
        """v0.85: Slack `@봇 병목 보고: …` → category · counterparty · 해소 예정일 파싱 후 project_bottlenecks 등록.
        규칙 기반 파서를 먼저 돌리고, 실제 LLM 이 있으면 경량 모델로 한 번 다듬는다 (실패해도 규칙 결과로 등록)."""
        from .bottlenecks import CATEGORIES, parse_bottleneck_report
        from .schemas import BottleneckParseLLM

        parsed = parse_bottleneck_report(text)
        if not self.settings.mock_llm:
            provider, model = self.settings.resolve_background()
            system = ("너는 뷰티디바이스 선행연구팀의 일정 관리 비서다. 팀원이 보고한 병목·지연 문장을 구조화한다. "
                      "category 는 cross_team(타 부서 협조) | vendor(외주·업체 회신) | parts(부품·시편 수급) | "
                      "internal(내부 기술 이슈) | approval(의사결정 대기) 중 하나. expected_resolve_date 는 "
                      f"오늘({datetime.now().date().isoformat()}) 기준 YYYY-MM-DD, 모르면 빈 문자열. 없는 사실을 만들지 마라.")
            try:
                with system_scope():
                    out, _u = await asyncio.wait_for(self.llm.generate_structured(
                        provider, model, system, f"<report>{parsed['raw']}</report>", BottleneckParseLLM), 45)
                if out.title.strip():
                    parsed["title"] = out.title.strip()[:80]
                if out.category in CATEGORIES:
                    parsed["category"] = out.category
                parsed["counterparty"] = out.counterparty.strip() or parsed["counterparty"]
                parsed["impact_summary"] = out.impact_summary.strip() or parsed["impact_summary"]
                if re.match(r"^\d{4}-\d{2}-\d{2}$", out.expected_resolve_date or ""):
                    parsed["expected_resolve_date"] = out.expected_resolve_date
            except Exception:  # noqa: BLE001
                log.info("병목 보고 LLM 파싱 실패 → 규칙 기반 결과로 등록", exc_info=True)
        row = self.bottlenecks.create(project_id=project_id, title=parsed["title"], category=parsed["category"],
                                      counterparty=parsed["counterparty"], impact_summary=parsed["impact_summary"],
                                      expected_resolve_date=parsed["expected_resolve_date"], owner_email=owner_email,
                                      reported_by=reporter, source=source)
        self.events.broadcast({"type": "bottleneck", "project_id": project_id, "message": f"병목 보고: {row['title']}",
                               "bottleneck_id": row["id"]})
        return row

    async def summarize_idea_room(self, project_id: str, thread_id: str = "") -> EngineResult:
        """v0.8: 아이디어방 가벼운 요약 (`@봇 요약`). 무거운 DAG 없이 경량 모델 + 팀 공용 키로 한 번만 호출."""
        import json as _json

        lines: list[str] = []
        for e in self.bb.recent_events(project_id, limit=40):
            try:
                who = _json.loads(e.get("actor_json") or "{}").get("name") or "팀원"
            except ValueError:
                who = "팀원"
            if e.get("message"):
                lines.append(f"- {who}: {str(e['message'])[:400]}")
        try:  # Slack 일반 대화(message.channels 구독 시)도 포함
            for a in self.ops.list_activity(project_ids={project_id})[:40]:
                if a.get("project_id") == project_id and a.get("action_type") in ("message", "file_upload") \
                        and a.get("summary"):
                    lines.append(f"- {a.get('user_name') or '팀원'}: {str(a['summary'])[:300]}")
        except Exception:  # noqa: BLE001
            pass
        brief = self.ax.project_meta(project_id).get("brief") or {}
        if not lines and not brief:
            return EngineResult("info", "요약할 대화가 아직 없습니다. 스레드에서 자유롭게 논의하거나 자료를 올려 주세요.",
                                project_id, thread_id)
        provider, model = self.settings.resolve_background()
        prompt = ("<conversation>\n" + "\n".join(lines[-40:]) + "\n</conversation>\n"
                  + (f"<brief_title>{brief.get('title', '')}</brief_title>" if brief else ""))
        system = ("너는 뷰티디바이스 선행연구팀 아이디어방의 서기다. 대화를 5줄 이내 불릿으로 요약하고, "
                  "마지막에 '다음에 정할 것' 2~3개를 적어라. 없는 사실을 만들지 마라. 한국어.")
        with system_scope():
            try:
                text, u = await self.llm.generate_text(provider, model, system, prompt)
            except Exception as exc:  # noqa: BLE001
                return EngineResult("error", f"❌ 요약 실패: {friendly_error(str(exc))}", project_id, thread_id)
        await self._publish("", project_id, "router", "passed", "아이디어방 요약", usage=u)
        return EngineResult("info", "🧾 *아이디어방 요약*\n" + text.strip(), project_id, thread_id, usage=[u],
                            next_actions=[PROMOTE] if self.ax.lifecycle(project_id) == "IDEA" else [])

    def register_golden_case(self, project_id: str, key_lessons: str = "") -> dict[str, Any]:
        """v0.7: 완료 과제를 모범 과제로 등록 (개요서 · 트랙 · 실제 작업/소요일정 · 근거 매트릭스 요약)."""
        from .pipeline_improver import project_duration_days

        project = self.bb.get_project(project_id)
        meta = self.ax.project_meta(project_id)
        brief = dict(meta.get("brief") or {})
        evs = self.ax.list_evidences(project_id=project_id, verified_only=True, limit=40)
        brief["evidence_matrix"] = [{k: e[k] for k in ("rq_topic", "claim_summary", "quantitative_data", "source_ref",
                                                       "evidence_grade")} for e in evs]
        wbs = next((a for a in reversed(self.bb.list_artifacts(project_id)) if a.artifact_type == "wbs"), None)
        if wbs is not None and wbs_path_for(wbs).exists():
            try:
                w = PrototypeWBS.model_validate_json(wbs_path_for(wbs).read_text(encoding="utf-8"))
                brief["work_packages"] = [{"name": x.task_name, "discipline": x.discipline, "start_week": x.start_week,
                                           "duration_weeks": x.duration_weeks, "deliverable": x.deliverable}
                                          for x in w.tasks]
                brief["total_weeks"] = w.total_weeks
            except Exception:  # noqa: BLE001
                log.debug("WBS 읽기 실패", exc_info=True)
        return self.ax.add_golden_case(project_id=project_id, track_type=meta["track_type"],
                                       title=brief.get("title") or project.project_name, brief=brief,
                                       duration_days=project_duration_days(self.telemetry, project_id),
                                       key_lessons=key_lessons)

    def _outputs_dir(self, project_id: str) -> Path:
        path = self.settings.workspace_dir / safe_name(project_id) / "outputs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _combined_report(self, project_id: str, title: str, artifacts: list[Artifact], filename: str) -> str:
        project = self.bb.get_project(project_id)
        parts = [f"# {project.project_name} — {title}", "",
                 "## PoC 헌장", "```json", project.charter.model_dump_json(indent=1), "```", ""]
        for art in artifacts:
            try:
                body = Path(art.content_path).read_text(encoding="utf-8")
            except OSError:
                body = "(원문 파일을 찾을 수 없음)"
            parts += [f"---\n\n<!-- {art.artifact_id} · {art.author.name} · {art.author_model} -->", "", body.strip(), ""]
        out = self._outputs_dir(project_id) / filename
        out.write_text("\n".join(parts), encoding="utf-8")
        return str(out)

    async def _build_wbs_xlsx(self, project_id: str, wbs_art: Artifact, on_progress: ProgressFn) -> tuple[list[str], list[str]]:
        path = wbs_path_for(wbs_art)
        if not path.exists():
            return [], ["⚠️ WBS 데이터(JSON)가 없어 엑셀을 만들지 못했습니다."]
        project = self.bb.get_project(project_id)
        filename = f"{safe_name(project.project_name)}_proto_wbs_v{wbs_art.version}.xlsx"
        wbs_json = path.read_text(encoding="utf-8")
        charter_json = project.charter.model_dump_json()
        await _emit(on_progress, "📊 [Compute MCP] WBS 간트차트 엑셀 생성 중...")
        try:
            if self.mcp is not None:
                res = await self.mcp.generate_wbs_excel(wbs_json, project_id, filename, charter_json)
            else:  # MCP 를 끈 경우 같은 생성기를 직접 호출
                from mcp_servers.compute_excel_server import build_wbs_workbook
                res = await asyncio.to_thread(build_wbs_workbook, PrototypeWBS.model_validate_json(wbs_json),
                                              self._outputs_dir(project_id) / filename, project.charter)
        except Exception as exc:  # noqa: BLE001
            log.exception("WBS 엑셀 생성 실패")
            return [], [f"❌ WBS 엑셀 생성 실패: {exc}"]
        note = (f"📊 WBS 엑셀 생성 완료 (작업 {res.get('task_count')}개, {res.get('weeks')}주, "
                f"합계 {int(res.get('total_cost_krw') or 0):,}원)")
        if res.get("over_budget"):
            note += f" ⚠️ 예산 한도 {int(res.get('budget_krw') or 0):,}원 초과"
        await _emit(on_progress, note)
        return [res["xlsx_path"]], [note]

    async def _finalize_playbook(self, project_id: str, plan: TaskPlan, artifacts: list[Artifact],
                                 on_progress: ProgressFn) -> tuple[list[str], list[str], list[str]]:
        """Playbook 완료 후 산출 파일 정리. (files, notes, next_actions)"""
        files: list[str] = []
        notes: list[str] = []
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        name = safe_name(self.bb.get_project(project_id).project_name)
        if plan.playbook_id == "pb_proto_plan":
            design = [a for a in artifacts if a.artifact_type in ("hw", "me", "fw")]
            if design:
                files.append(self._combined_report(project_id, "Stage 2 시제품 상세 설계서", design,
                                                   f"{name}_proto_design_{stamp}.md"))
            wbs = next((a for a in reversed(artifacts) if a.artifact_type == "wbs"), None)
            if wbs is not None:
                f, n = await self._build_wbs_xlsx(project_id, wbs, on_progress)
                files += f
                notes += n
            return files, notes, [TRADEOFF]
        if plan.playbook_id == "pb_spec_tradeoff":
            files.append(self._combined_report(project_id, f"사양 변경 영향도 분석 ({plan.intent_summary})", artifacts,
                                               f"{name}_tradeoff_{stamp}.md"))
            # Stage 2 전이라면 Stage 2 버튼도 함께 보여준다
            in_stage2 = self.bb.get_project(project_id).phase == "proto_plan"
            return files, notes, [TRADEOFF] if in_stage2 else [STAGE2, TRADEOFF]
        return files, notes, []

    # ================================================================ HumanGate
    async def _resume_locked(self, project_id: str, action: str, feedback: Optional[str],
                             on_progress: ProgressFn) -> EngineResult:
        project = self.bb.get_project(project_id)
        gate = project.pending_human_gate

        if action == "view":
            arts = self.bb.list_artifacts(project_id)
            lines = [f"- `{a.artifact_id}` [{a.status}] {a.content_path}" for a in arts] or ["- (산출물 없음)"]
            return EngineResult("view", "📄 전체 산출물 경로\n" + "\n".join(lines), project_id,
                                gate.get("thread_id", "") if gate else "", artifacts=arts, gate=gate)

        if not gate:
            return EngineResult("info", "대기 중인 승인 요청이 없습니다.", project_id)

        thread_id = gate.get("thread_id", "")
        source_run = self.telemetry.get_run(str(gate.get("run_id") or "")) or {}
        request = stored_plan(source_run)[2] if source_run else ""
        if self._damaged(gate.get("plan") or {}, request):  # Engine 4.10.0: 승인 대기는 그대로 둔다
            return EngineResult("blocked", damage_message(), project_id, thread_id, gate=gate)
        plan = TaskPlan.model_validate(gate["plan"])
        completed: dict[str, str] = dict(gate.get("completed", {}))
        attachments: list[str] = gate.get("attachments", [])

        if action == "revise" and not (feedback and feedback.strip()):
            gate["awaiting_feedback"] = True
            project.pending_human_gate = gate
            self.bb.save_project(project)
            return EngineResult("info", "✏️ 수정 조건이나 피드백을 이 스레드에 입력해 주세요.", project_id, thread_id, gate=gate)

        verb = "승인" if action == "approve" else "수정 요청"
        self.changes.record(entity="gate", label=GATES.get(gate["kind"], {}).get("what", "승인 요청"), project_id=project_id,
                            entity_id=str(gate.get("run_id") or ""), title=plan.intent_summary, verb=verb,
                            summary=feedback or "")
        self._slack_hook("gate_closed", project_id, gate, verb, self.changes.requester().name or "")
        # 게이트 해제
        project.pending_human_gate = None
        self.bb.save_project(project)
        if action == "revise" and feedback and feedback.strip():  # v0.62: 사람 교정 → 경험 규칙 후보
            self.learn_from_human(project_id, feedback, run_id=str(gate.get("run_id") or ""), force=True)

        if gate["kind"] == "escalation":
            escalations = gate.get("escalations", [])
            if action == "approve":
                for esc in escalations:
                    with derived(verb):
                        self.bb.set_artifact_status(esc["artifact_id"], "approved")
                    completed[esc["task_id"]] = esc["artifact_id"]
                await _emit(on_progress, "✅ 팀장 승인으로 에스컬레이션 산출물을 채택하고 계속 진행합니다.")
                return await self._run_plan(project_id, thread_id, plan, completed, attachments, on_progress,
                                            final_gate=gate.get("final_gate", True), request=request, auto=verb)
            # revise: 팀장 피드백을 수정 지시로 주입해 해당 태스크 재실행 (재시도 카운트 초기화)
            tasks = {t.task_id: t for t in plan.subtasks}
            outcomes = await asyncio.gather(*[
                self._run_task(project_id, tasks[e["task_id"]], completed, attachments, on_progress,
                               fix_instructions=[f"[팀장 피드백] {feedback}"])
                for e in escalations if e["task_id"] in tasks
            ])
            usage: list[dict[str, Any]] = []
            stop = self._collect(outcomes, completed, usage)
            if stop is not None:
                return await self._stop_with(stop, project_id, thread_id, plan, completed, attachments, outcomes, usage,
                                             final_gate=gate.get("final_gate", True))
            res = await self._run_plan(project_id, thread_id, plan, completed, attachments, on_progress,
                                       final_gate=gate.get("final_gate", True), request=request, auto=verb)
            res.usage = usage + res.usage
            return res

        if gate["kind"] == "ppt_approval":
            if action == "approve":
                for aid in completed.values():
                    art = self.bb.get_artifact(aid)
                    if art and art.status == "verified":
                        with derived(verb):
                            self.bb.set_artifact_status(aid, "approved")
                await _emit(on_progress, "✅ 승인 완료. ⚡ [PPT Builder] 결과 PPT 슬라이드 설계 중...")
                from .consistency import ppt_budget_instruction

                ppt_task = SubTask(
                    task_id="t_ppt", agent_id="ppt_builder",
                    instruction="지금까지 승인된 PoC 제안 산출물을 경영진 보고용 슬라이드(SlideDeckSpec)와 스토리보드로 정리하라."
                                + ppt_budget_instruction(gate.get("budget_check")),
                    input_artifact_ids=list(completed.values()),
                    require_llm_review=True,  # v0.62.1: PPT 도 교차 모델 검토 (이전에는 python:rules 만)
                )
                ppt_plan = TaskPlan(tier="tier1_targeted", intent_summary="PoC 제안 PPT 스토리보드 생성", subtasks=[ppt_task])
                return await self._run_plan(project_id, thread_id, ppt_plan, {}, attachments, on_progress, final_gate=False,
                                            auto=verb)
            # v1.0 Surgical Revision: 특정 1~2개 직군만 겨냥한 수정이면 전체 재라우팅 대신 해당 산출물만 정밀 패치
            surgical_tasks = _detect_revision_targets(feedback or "", plan, completed)
            if surgical_tasks:
                names = ", ".join(AGENT_SPECS[t.agent_id].display_name for t in surgical_tasks)
                await _emit(on_progress, f"🔧 [부분 수정] 전체 재실행 대신 [{names}] 산출물만 정밀 수정합니다.")
                outcomes = await asyncio.gather(*[
                    self._run_task(
                        project_id, t, completed, attachments, on_progress,
                        fix_instructions=[f"[팀장 부분 수정 지시] {feedback}"],
                        previous_artifact_id=completed.get(t.task_id, ""),
                    )
                    for t in surgical_tasks
                ])
                usage: list[dict[str, Any]] = []
                stop = self._collect(outcomes, completed, usage)
                if stop is not None:
                    return await self._stop_with(stop, project_id, thread_id, plan, completed, attachments, outcomes, usage,
                                                 final_gate=True)
                res = await self._run_plan(project_id, thread_id, plan, completed, attachments, on_progress,
                                           final_gate=True, request=request, auto=verb)
                res.usage = usage + res.usage
                return res
            # revise: 범위가 넓거나 모호한 피드백은 라우터로 재계획 (필요 시 tier_clarify 역질문)
            event = IncomingEvent(
                event_id=f"revise_{uuid.uuid4().hex[:10]}", project_id=project_id, thread_id=thread_id,
                source="slack" if thread_id and not thread_id.startswith("cli") else "cli",
                actor=self.requester_actor(),
                message=f"[제안 수정 요청] {feedback}\n(원 요청 의도: {plan.intent_summary})",
                attachments=attachments,
            )
            self.bb.log_event(event)
            await _emit(on_progress, "✏️ 피드백을 반영해 다시 계획합니다.")
            project = self.bb.get_project(project_id)
            plan2, u = await self.router.route(project, event)
            if self._damaged(plan2.model_dump(mode="json"), event.message):
                return await self._unreadable_plan(event, [u])
            with by_ai():
                self.bb.apply_charter_updates(project, plan2.charter_updates)
            if plan2.tier == "tier_clarify":
                return EngineResult("clarify", plan2.direct_answer or plan2.intent_summary, project_id, thread_id,
                                    plan=plan2, usage=[u])
            if plan2.tier == "tier0_direct":
                return EngineResult("direct", plan2.direct_answer or plan2.intent_summary, project_id, thread_id,
                                    plan=plan2, usage=[u])
            res = await self._run_plan(project_id, thread_id, plan2, {}, attachments, on_progress, final_gate=True,
                                       request=event.message, auto=verb)
            res.usage = [u] + res.usage
            return res

        return EngineResult("error", f"알 수 없는 게이트 종류: {gate.get('kind')}", project_id, thread_id)

    # ================================================================ DAG
    async def _run_plan(self, project_id: str, thread_id: str, plan: TaskPlan, completed: dict[str, str],
                        attachments: list[str], on_progress: ProgressFn, *, final_gate: bool,
                        pre_usage: Optional[list[tuple[str, str, dict[str, Any]]]] = None,
                        request: str = "", verb: str = "시작", note: Optional[str] = None,
                        auto: str = "") -> EngineResult:
        """verb · note · auto: 변경 이력의 「AI 작업 시작」 줄. note 는 사람이 적은 지시(없으면 request),
        auto 는 승인처럼 이미 한 줄로 남은 일에 이어지는 실행일 때 그 이름."""
        blocked = self.budget_block(project_id, thread_id)  # v0.61: 일일 비용 차단기
        if blocked is not None:
            return blocked
        plan_dump = plan.model_dump(mode="json")
        plan_dump["_attachments"] = list(attachments)  # v0.61: [🔄 재시도] 때 첨부까지 복원
        if request:
            plan_dump["_request"] = request  # Engine 4.10.0: 계획이 손상됐을 때 입력 원문으로 다시 세운다
        run_id = self.telemetry.start_run(project_id, thread_id, plan_dump)
        with derived(auto):
            self.changes.record(entity="run", label="AI 작업", project_id=project_id, entity_id=run_id,
                                title=plan.intent_summary, verb=verb, summary=request if note is None else note,
                                changes=[change("첨부", "", [self.ops.original_name(Path(a).name) for a in attachments])]
                                if attachments else ())
        self._track(project_id, run_id, "running", plan.intent_summary)  # v0.62
        final_status = "failed"
        for agent_id, msg, u in pre_usage or []:
            await self._publish(run_id, project_id, agent_id, "passed", msg, usage=u)
        cancel = asyncio.Event()
        self.cancel_flags[run_id] = cancel
        inner = asyncio.ensure_future(self._run_plan_inner(run_id, project_id, thread_id, plan, completed, attachments,
                                                           on_progress, final_gate=final_gate))
        self._active[project_id] = {"run_id": run_id, "task": inner, "cancel": cancel, "thread_id": thread_id,
                                    "title": plan.intent_summary,
                                    "started_at": datetime.now().astimezone().isoformat()}
        try:
            result = await inner
            final_status = LATEST_STATUS.get(result.kind, "completed")
        except asyncio.CancelledError:
            if not cancel.is_set():  # 프로그램 종료 등 외부 취소
                final_status = "interrupted"
                self.telemetry.finish_run(run_id, "interrupted")
                raise
            final_status = "cancelled"
            for t in plan.subtasks:
                if t.task_id not in completed:
                    await self._publish(run_id, project_id, t.agent_id, "cancelled", "사용자가 작업을 중단함",
                                        task_id=t.task_id)
            self.telemetry.finish_run(run_id, "cancelled")
            await _emit(on_progress, "⏹ 작업을 중단했습니다.")
            return EngineResult("cancelled", "⏹ 작업을 중단했습니다. 이미 끝난 단계 결과는 저장되어 있어, "
                                             "[🔄 재시도] 로 남은 단계부터 이어서 실행할 수 있습니다.",
                                project_id, thread_id, plan=plan, run_id=run_id)
        except Exception:
            final_status = "failed"
            self.telemetry.finish_run(run_id, "error")
            raise
        finally:
            # v0.62: 정상 · 취소 · 예외 어느 경로든 latest_run_status 와 시각을 반드시 기록
            self._track(project_id, run_id, final_status)
            self.cancel_flags.pop(run_id, None)
            if self._active.get(project_id, {}).get("run_id") == run_id:
                self._active.pop(project_id, None)
        result.run_id = run_id
        if result.gate is not None and result.kind == "gate":
            self.set_gate_meta(project_id, run_id=run_id)
            await self._publish(run_id, project_id, "human_gate", "waiting", result.message,
                                gate_kind=result.gate.get("kind"))
        elif result.kind == "completed":
            await self._publish(run_id, project_id, "human_gate", "passed", result.message,
                                files=[Path(f).name for f in result.files])
        self.telemetry.finish_run(run_id, self._gate_status(result))
        return result

    async def _run_plan_inner(self, run_id: str, project_id: str, thread_id: str, plan: TaskPlan,
                              completed: dict[str, str], attachments: list[str], on_progress: ProgressFn, *,
                              final_gate: bool) -> EngineResult:
        tasks = {t.task_id: t for t in plan.subtasks}
        for t in tasks.values():  # 존재하지 않는 의존성은 무시
            t.depends_on = [d for d in t.depends_on if d in tasks]
        usage: list[dict[str, Any]] = []
        produced: list[Artifact] = []
        reviews: list[ReviewResult] = []
        files: list[str] = []
        notes: list[str] = []
        for t in tasks.values():
            if t.task_id in completed:
                await self._publish(run_id, project_id, t.agent_id, "passed", "이전 단계에서 완료", task_id=t.task_id,
                                    artifact_id=completed[t.task_id])
            else:
                await self._publish(run_id, project_id, t.agent_id, "queued", "대기", task_id=t.task_id)

        # Engine 4.2.0 · 즉시 실행(eager) DAG 스케줄링 (LLMCompiler, Kim 외 ICML 2024 의 task fetching 방식).
        # 선행 단계가 끝나는 즉시 그 단계에만 의존하는 후속 단계를 띄운다. 예전 방식은 같은 층의 모든 단계가 끝날 때까지
        # 기다렸다(barrier). RDAX_ENGINE_SCHEDULER=layered 면 예전 방식(실행 중인 단계가 모두 끝나야 다음 층 시작)으로 되돌린다.
        cancel = self.cancel_flags.get(run_id)
        layered = os.environ.get("RDAX_ENGINE_SCHEDULER", "").strip().lower() == "layered"
        order = {tid: i for i, tid in enumerate(tasks)}
        in_flight: dict[asyncio.Future, SubTask] = {}
        stop: Optional[str] = None
        stop_outcomes: list[_TaskOutcome] = []
        blocked: Optional[EngineResult] = None
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    raise asyncio.CancelledError()
                running = {t.task_id for t in in_flight.values()}
                pending = [t for t in tasks.values() if t.task_id not in completed and t.task_id not in running]
                if stop is None and blocked is None and pending and not (layered and in_flight):
                    ready = [t for t in pending if all(d in completed for d in t.depends_on)]
                    if ready:
                        blocked = self.budget_block(project_id, thread_id)  # v0.61: 실행 도중에도 한도를 넘으면 멈춤
                        if blocked is None:
                            names = " + ".join(AGENT_SPECS[t.agent_id].display_name for t in ready)
                            await _emit(on_progress, f"⚡ [{names}] {'병렬 ' if len(ready) > 1 else ''}실행 중...")
                            for t in ready:
                                fut = asyncio.ensure_future(
                                    self._run_task(project_id, t, completed, attachments, on_progress, run_id=run_id))
                                in_flight[fut] = t
                    elif not in_flight:
                        return EngineResult("error", "❌ 실행 계획에 순환 의존성이 있습니다.", project_id, thread_id, plan=plan)
                if not in_flight:
                    break
                done, _ = await asyncio.wait(list(in_flight), return_when=asyncio.FIRST_COMPLETED)
                finished = sorted(done, key=lambda f: order[in_flight[f].task_id])
                outcomes = [f.result() for f in finished]  # 예외는 예전처럼 호출자로 올린다
                for f in finished:
                    in_flight.pop(f, None)
                for o in outcomes:
                    if o.artifact:
                        produced.append(o.artifact)
                    if o.review:
                        reviews.append(o.review)
                    files.extend(o.files)
                    notes.extend(o.notes)
                kind = self._collect(outcomes, completed, usage)
                if kind is not None or stop is not None:
                    # 멈출 이유가 생기면 새 단계는 띄우지 않고, 이미 돌고 있는 단계만 끝까지 기다려 결과를 저장한다
                    stop_outcomes.extend(outcomes)
                    if kind == "error" or stop is None:
                        stop = kind or stop
        finally:
            for f in in_flight:
                f.cancel()
            if in_flight:
                await asyncio.gather(*in_flight, return_exceptions=True)

        if stop is not None:
            res = await self._stop_with(stop, project_id, thread_id, plan, completed, attachments, stop_outcomes, usage,
                                        final_gate=final_gate)
            res.artifacts = produced
            res.reviews = reviews
            return res
        if blocked is not None:
            for t in tasks.values():
                if t.task_id not in completed:
                    await self._publish(run_id, project_id, t.agent_id, "blocked", "일일 비용 한도 초과로 중단",
                                        task_id=t.task_id)
            blocked.message += "\n(이미 끝난 단계는 저장됨. 한도가 풀린 뒤 [🔄 재시도] 로 이어서 실행하세요.)"
            blocked.plan = plan
            return blocked

        final_artifacts = [a for a in (self.bb.get_artifact(aid) for aid in completed.values()) if a]

        if final_gate and plan.playbook_id == "pb_poc_proposal":
            # v0.62.1: 승인 전에 산출물 간 예산 정합성(전략가 총액 vs HW·FW·ME 합계)을 보여준다
            from .consistency import budget_reconciliation

            budget = budget_reconciliation(final_artifacts, self.bb.get_project(project_id).charter.proto_budget_krw)
            gate = {
                "kind": "ppt_approval",
                "thread_id": thread_id,
                "plan": plan.model_dump(mode="json"),
                "completed": completed,
                "attachments": attachments,
                "awaiting_feedback": False,
                "final_gate": False,
                "budget_check": budget,
            }
            self._set_gate(project_id, gate)
            msg = "🛑 [승인 대기] 제안 내용 기술 검토가 끝났습니다. 결과 PPT를 만들지 승인해 주세요."
            gate_notes: list[str] = []
            if budget:
                icon = "✅" if budget["consistent"] and not budget["over_budget"] else "⚠️"
                gate_notes.append(f"{icon} *예산 수치 일치 확인*\n{budget['message']}")
                if not budget["consistent"]:
                    msg += " (⚠️ 예산 총액과 항목 합계가 다릅니다. 아래 점검 결과를 확인하세요)"
            return EngineResult(
                "gate", msg, project_id, thread_id, plan=plan, artifacts=final_artifacts, reviews=reviews, gate=gate,
                usage=usage, notes=gate_notes,
            )

        extra_files, extra_notes, next_actions = await self._finalize_playbook(project_id, plan, final_artifacts, on_progress)
        files += extra_files
        notes += extra_notes
        if any(f.lower().endswith(".pptx") for f in files):  # Stage 1 PPT 완료 → 다음 단계 버튼
            next_actions = [STAGE2, TRADEOFF]
        return EngineResult("completed", f"🎉 완료: {plan.intent_summary}", project_id, thread_id,
                            plan=plan, artifacts=final_artifacts, reviews=reviews, usage=usage, files=files, notes=notes,
                            next_actions=next_actions)

    @staticmethod
    def _collect(outcomes: list[_TaskOutcome], completed: dict[str, str], usage: list[dict[str, Any]]) -> Optional[str]:
        """완료 태스크를 반영하고, 멈춰야 하면 'escalated' | 'error' 를 반환."""
        for o in outcomes:
            usage.extend(o.usage)
            if o.status == "ok" and o.artifact:
                completed[o.task.task_id] = o.artifact.artifact_id
        if any(o.status == "error" for o in outcomes):
            return "error"
        if any(o.status == "escalated" for o in outcomes):
            return "escalated"
        return None

    async def _stop_with(self, stop: str, project_id: str, thread_id: str, plan: TaskPlan, completed: dict[str, str],
                         attachments: list[str], outcomes: list[_TaskOutcome], usage: list[dict[str, Any]],
                         *, final_gate: bool) -> EngineResult:
        if stop == "error":
            failed = [o for o in outcomes if o.status == "error"]
            names = ", ".join(AGENT_SPECS[o.task.agent_id].display_name for o in failed)
            reasons = "; ".join(dict.fromkeys(friendly_error(o.error) for o in failed))
            detail = "; ".join(f"{AGENT_SPECS[o.task.agent_id].display_name}: {o.error[:200]}" for o in failed)
            done = len(completed)
            msg = (f"❌ {reasons} 로 [{names}] 단계가 실패했습니다.\n"
                   f"앞서 끝난 {done}개 단계 결과는 저장되어 있으니 [🔄 이 단계부터 재시도] 를 누르면 실패한 단계부터 다시 실행합니다.\n"
                   f"_(원인: {detail})_")
            if any(is_personal_pc_error(o.error) for o in failed):
                msg += ("\n💡 내 PC AI는 한 번에 한 단계씩 처리하고, 단계마다 최대 10분까지 기다립니다. "
                        "트레이의 RD-AX Connect가 최신인지(‘업데이트 확인’) 본 뒤 재시도하세요. "
                        "계속 늦으면 내 AI 연결에서 노력 정도를 낮추거나, 급할 때만 「팀 엔진으로 실행」을 누르세요.")
            return EngineResult("error", msg, project_id, thread_id, plan=plan, usage=usage, failed_step=names)

        escalations = [
            {
                "task_id": o.task.task_id,
                "agent_id": o.task.agent_id,
                "artifact_id": o.artifact.artifact_id if o.artifact else "",
                "issues": [i.model_dump() for i in (o.review.issues if o.review else [])],
                **({"advisory_notes": list(o.review.advisory_notes)} if o.review and o.review.advisory_notes else {}),
            }
            for o in outcomes if o.status == "escalated"
        ]
        gate = {
            "kind": "escalation",
            "thread_id": thread_id,
            "plan": plan.model_dump(mode="json"),
            "completed": completed,
            "attachments": attachments,
            "escalations": escalations,
            "awaiting_feedback": False,
            "final_gate": final_gate,
        }
        self._set_gate(project_id, gate)
        self._register_escalation_meeting(project_id, escalations)
        who = ", ".join(AGENT_SPECS[e["agent_id"]].display_name for e in escalations)
        arts = [a for a in (self.bb.get_artifact(e["artifact_id"]) for e in escalations) if a]
        return EngineResult(
            "gate", f"⚠️ [승인 대기] {who} 산출물: {GATES['escalation']['why']}. 이대로 다음 단계를 진행할지 정해 주세요.",
            project_id, thread_id, plan=plan, artifacts=arts,
            reviews=[o.review for o in outcomes if o.review], gate=gate, usage=usage,
        )

    def _register_escalation_meeting(self, project_id: str, escalations: list[dict[str, Any]]) -> None:
        """v0.6: 리뷰 에스컬레이션(직군 간 충돌 · 판단 필요) → 대시보드 '필요 미팅' 자동 등록."""
        try:
            from mcp_servers.meeting_milestone_server import MeetingMilestoneService

            item = MeetingMilestoneService(self.settings, ops=self.ops).meeting_from_escalation(
                project_id, escalations, {k: v.display_name for k, v in AGENT_SPECS.items()})
            if item:
                self.events.broadcast({"type": "milestones", "project_id": project_id,
                                       "message": f"필요 미팅 등록: {item['title']}"})
        except Exception:  # noqa: BLE001  미팅 등록 실패가 본 흐름을 막지 않도록
            log.warning("필요 미팅 자동 등록 실패", exc_info=True)

    def _set_gate(self, project_id: str, gate: dict[str, Any]) -> None:
        # 5.0 단위 16: 게이트마다 고유 표식. 실행 번호는 알림을 보내기 전에 채운다(예전에는 알림 뒤에 채워 DM 단추에 빠졌다).
        # 같은 실행의 같은 종류 게이트를 다시 저장하면 같은 표식이라 알림도 한 번이다.
        if not gate.get("run_id") and (self._active.get(project_id) or {}).get("run_id"):
            gate["run_id"] = self._active[project_id]["run_id"]
        if not gate.get("gate_id"):
            gate["gate_id"] = (f"{gate['run_id']}:{gate.get('kind') or ''}" if gate.get("run_id")
                               else f"g_{uuid.uuid4().hex[:12]}")
        project = self.bb.get_project(project_id)
        project.pending_human_gate = gate
        self.bb.save_project(project)
        self._slack_hook("notify_gate", project_id, gate)

    def _slack_hook(self, name: str, *args: Any, **kwargs: Any) -> None:
        """Platform 4.45.0 (ADR 056): 승인 대기 DM 보내기 · 거두기. 실패해도 본 흐름은 막지 않는다."""
        if getattr(self, "notices", None) is None:
            return
        try:
            from . import slack_actions

            getattr(slack_actions, name)(self, *args, **kwargs)
        except Exception:  # noqa: BLE001
            log.warning("Slack 처리 알림 실패: %s", name, exc_info=True)

    async def revise_ppt_slide(
        self, project_id: str, thread_id: str, feedback: str,
        attachments: Optional[list[str]] = None, on_progress: ProgressFn = None,
        slide_no: Optional[int] = None, base_artifact_id: str = "", slide_title: str = "",
    ) -> EngineResult:
        """v1.0~Stage2: 기존 PPT 산출물(원문 + SlideDeckSpec JSON)과 추가 첨부 자료를 바탕으로 특정 슬라이드만 정밀 수정한다.
        Platform 1.22.0: 판본 · 실제 장 수 · 대상 장 제목을 먼저 대조하고, 불일치면 AI 호출 없이 PptTargetMismatch."""
        on_progress = self._progress(project_id, on_progress)
        async with self._locks[project_id]:
            existing = [a for a in self.bb.list_artifacts(project_id) if a.artifact_type == "ppt"]
            prev_ppt = existing[-1] if existing else None
            check_ppt_target(prev_ppt, slide_no=slide_no, base_artifact_id=base_artifact_id, slide_title=slide_title)
            self.changes.record(entity="artifact", label="PPT", project_id=project_id,
                                entity_id=prev_ppt.artifact_id if prev_ppt else "", verb="수정 지시", summary=feedback,
                                need="view_artifacts",
                                title=(artifact_label("ppt", prev_ppt.version) if prev_ppt else "PPT")
                                + (f" · {slide_no}번 슬라이드" if slide_no else ""))
            verified_ids = [
                a.artifact_id for a in self.bb.list_artifacts(project_id)
                if a.status in ("verified", "approved") and a.artifact_type != "ppt"
            ]
            target_hint = f"[{slide_no}번 슬라이드 집중 수정] " if slide_no else "[특정 슬라이드 정밀 수정] "
            prev_deck_json = ""
            if prev_ppt is not None and deck_path_for(prev_ppt).is_file():
                try:
                    prev_deck_json = deck_path_for(prev_ppt).read_text(encoding="utf-8")[:6000]
                except OSError:
                    prev_deck_json = ""
            deck_block = f"\n<previous_deck_json>\n{prev_deck_json}\n</previous_deck_json>" if prev_deck_json else ""
            ppt_task = SubTask(
                task_id="t_ppt_revise", agent_id="ppt_builder",
                instruction=(
                    f"{target_hint}{feedback}\n"
                    "기존 스토리보드(<previous_artifact>) 및 <previous_deck_json> 에서 지시된 슬라이드와 관련 수치·표·차트·시각 도면만 "
                    "정밀하게 수정하고, 언급되지 않은 나머지 슬라이드의 번호·제목·핵심 내용은 그대로 유지하라."
                    + deck_block
                ),
                input_artifact_ids=verified_ids,
                require_llm_review=True,
            )
            plan = TaskPlan(tier="tier1_targeted", intent_summary=f"PPT 부분 수정: {feedback[:80]}", subtasks=[ppt_task])
            prev_id = prev_ppt.artifact_id if prev_ppt else ""
            await _emit(on_progress, "🔧 [PPT 부분 수정] 기존 슬라이드와 추가 자료를 반영해 수정합니다.")
            if prev_ppt is not None:
                # 코어 PR 4: 바뀐 장만 갱신. 팀장이 고쳐 올린 .pptx 가 있으면 그 파일을 기준본으로 쓴다.
                edited = [a for a in (attachments or []) if str(a).lower().endswith(".pptx")]
                self._ppt_partial[project_id] = {"prev_artifact": prev_ppt,
                                                 "base_pptx_path": str(edited[-1]) if edited else ""}
            try:
                outcome = await self._run_task(
                    project_id, ppt_task, {}, list(attachments or []), on_progress,
                    fix_instructions=[f"{target_hint}{feedback}"],
                    previous_artifact_id=prev_id,
                )
            finally:
                self._ppt_partial.pop(project_id, None)
            if outcome.status != "ok" or not outcome.artifact:
                return EngineResult("error", f"❌ PPT 부분 수정 실패: {outcome.error or '리뷰 반려'}",
                                    project_id, thread_id, plan=plan, usage=outcome.usage)
            changed = changed_slide_numbers(load_deck(prev_ppt), load_deck(outcome.artifact))
            notes = list(outcome.notes)
            if changed:
                notes.insert(0, "바뀐 장: " + ", ".join(f"#{n}" for n in changed))
            return EngineResult(
                "completed", f"✅ PPT 부분 수정 완료: {outcome.artifact.summary.headline}",
                project_id, thread_id, plan=plan, artifacts=[outcome.artifact],
                reviews=[outcome.review] if outcome.review else [],
                usage=outcome.usage, files=outcome.files, notes=notes,
            )

    async def _run_task(self, project_id: str, task: SubTask, completed: dict[str, str], attachments: list[str],
                        on_progress: ProgressFn, fix_instructions: Optional[list[str]] = None,
                        run_id: str = "", previous_artifact_id: str = "") -> _TaskOutcome:
        name = AGENT_SPECS[task.agent_id].display_name
        input_ids = list(dict.fromkeys(task.input_artifact_ids + [completed[d] for d in task.depends_on if d in completed]))
        retry = 0
        fixes = fix_instructions
        previous_content = ""
        if previous_artifact_id:
            prev_art = self.bb.get_artifact(previous_artifact_id)
            if prev_art is not None:
                try:
                    previous_content = self.bb.read_content(prev_art)
                except Exception:  # noqa: BLE001
                    previous_content = ""
        task_usage: list[dict[str, Any]] = []
        outcome: _TaskOutcome
        from .refine_loop import Refinement
        refine = Refinement(self.reviewer, task, run_id) if self.settings.refine_loop in {"on", "shadow"} else None
        next_output = None
        breaker = TwoStrikeBreaker()  # Core PR 5: 같은 반려 시그니처 연속 2회 → 자동 재작성 중단
        try:
            while True:
                project = self.bb.get_project(project_id)  # 최신 헌장 반영
                inputs = self.bb.get_verified_artifacts(project_id, input_ids)
                await self._publish(run_id, project_id, task.agent_id, "running",
                                    f"{name} 실행 중" + (f" (수정 {retry}회차)" if retry else ""), task_id=task.task_id)
                # v1.0 2-Tier 모델 전략: 최종 PPT 스토리보드는 AX 시스템 고성능 API 사용
                from contextlib import nullcontext
                force_team = task.agent_id == "ppt_builder" and self.settings.system_api_for_final
                with (system_api_scope() if force_team else nullcontext()), derived("AI 초안"):
                    artifact, u = await self.runner.run(
                        task.agent_id, project, task.instruction, inputs, fixes, attachments,
                        previous_content=previous_content,
                        **({"patched_output": next_output} if next_output else {}),
                    )
                if (refine and not refine.shadow and retry == 0 and self.settings.refine_dual_draft == "high_risk"
                        and task.agent_id in {"hw_eng", "me_eng", "fw_eng", "planner", "strategist"}
                        and ("꼼꼼히" in task.instruction or artifact.verification.get("target_prl", 0) >= 3)
                        and refine.remaining() > 0 and self.settings.refine_daily_rounds_per_member > 0):
                    from .refine_loop import draft_score
                    candidates = self.reviewer.candidates(artifact.author_provider, task.agent_id)
                    second = next((p for p in candidates if p != artifact.author_provider), None)
                    if second:
                        with self.reviewer.route(second, artifact.author_provider), derived("AI 초안"):
                            alt, other = await self.runner.run(
                                task.agent_id, project, task.instruction, inputs, fixes, attachments,
                                previous_content=previous_content, independent_family=second)
                        scores = await asyncio.gather(
                            asyncio.to_thread(draft_score, self.bb, artifact, u, inputs, project.charter),
                            asyncio.to_thread(draft_score, self.bb, alt, other, inputs, project.charter))
                        if alt.author_provider != artifact.author_provider and scores[1] < scores[0]:
                            artifact, u, alt, other = alt, other, artifact, u
                        with by_ai(name), derived("AI 검토"):
                            self.bb.set_artifact_status(alt.artifact_id, "rejected")
                        task_usage.append(other)
                        refine.tokens += sum(other.get(k) or other.get("estimated_" + k) or 0
                                             for k in ("input_tokens", "output_tokens"))
                previous_output = artifact._draft
                artifact._draft = None
                next_output = None
                task_usage.append(u)
                await self._publish(run_id, project_id, task.agent_id, "reviewing", artifact.summary.headline,
                                    task_id=task.task_id, usage=u, artifact_id=artifact.artifact_id,
                                    fallback_from=u.get("fallback_from"), knowledge_hits=u.get("knowledge_hits"),
                                    web_hits=u.get("web_hits"), evidence_verified=u.get("evidence_verified"),
                                    evidence_flagged=u.get("evidence_flagged"), sub_agents=u.get("sub_agents"))
                if u.get("fallback_from"):
                    await _emit(on_progress, f"🔁 [{name}] {u['fallback_from']} 사용 불가(과부하·크레딧 부족 등)로 {u['provider']}:{u['model']} 로 대체 실행")
                if refine and not refine.shadow:
                    artifact, u, review, extra = await refine.review(artifact, project.charter, inputs, u, retry)
                    task_usage.extend(extra)
                    u2 = extra[-1] if extra else {}
                else:
                    if refine:
                        try:
                            _, _, _, extra = await refine.review(artifact, project.charter, inputs, u, retry)
                            task_usage.extend(extra)
                        except Exception:
                            log.warning("다듬기 관찰 기록 실패", exc_info=True)
                    review, u2 = await self.reviewer.review(
                        artifact, project.charter, require_llm=task.require_llm_review, retry_count=retry)
                    if artifact.same_family_review:
                        self.bb.save_artifact(artifact)
                    if u2:
                        task_usage.append(u2)
                review_status = {"PASS": "passed", "REJECT": "rejected", "ESCALATE": "escalated"}[review.decision]
                await self._publish(run_id, project_id, "reviewer", review_status,
                                    f"{name} 리뷰: {review.decision} ({review.reviewer_model})", task_id=task.task_id,
                                    usage=u2 or None, reviewer_model=review.reviewer_model,
                                    issues=[i.model_dump() for i in review.issues],
                                    advisory_notes=review.advisory_notes, artifact_id=artifact.artifact_id)
                await self._publish(run_id, project_id, task.agent_id, review_status,
                                    artifact.summary.headline if review.decision == "PASS"
                                    else "; ".join(i.description for i in review.issues[:3]),
                                    task_id=task.task_id, artifact_id=artifact.artifact_id,
                                    summary=artifact.summary.model_dump(),
                                    issues=[i.model_dump() for i in review.issues], retry=retry)

                if review.decision == "PASS":
                    with by_ai(name):
                        self.bb.set_artifact_status(artifact.artifact_id, "verified", verb="작성")
                    artifact.status = "verified"
                    tag = f" (리뷰: {review.reviewer_model})" if task.require_llm_review else ""
                    await _emit(on_progress, f"✅ [{name}] 완료: {artifact.summary.headline}{tag}")
                    outcome = _TaskOutcome(task, "ok", artifact, review)
                    if task.agent_id == "ppt_builder":
                        outcome.files, outcome.notes = await self._build_pptx(project_id, artifact, on_progress)
                    elif u.get("studio_files"):
                        outcome.files = [str(p) for p in u["studio_files"] if Path(str(p)).is_file()]
                        names_str = ", ".join(Path(p).name for p in outcome.files)
                        if names_str:
                            outcome.notes = [f"📐 [{name}] 회로도·시뮬레이터·실험셋팅 생성 완료: {names_str}"]
                    break

                with by_ai(name), derived("AI 검토"):
                    self.bb.set_artifact_status(artifact.artifact_id, "rejected")
                artifact.status = "rejected"
                self.learn_from_review(project_id, run_id, task.agent_id, review.issues)  # v0.62: 학습 루프
                two_strike = ""
                if (review.decision == "REJECT" and self.settings.two_strike_breaker
                        and breaker.record(signature_from_review(task.agent_id, review.issues))):
                    two_strike = TwoStrikeBreaker.describe(breaker.tripped)  # type: ignore[arg-type]
                    review.decision = "ESCALATE"
                    review.advisory_notes.append(
                        f"2-Strike 차단: 같은 반려 사유({two_strike})가 연속 2회 반복되어 자동 재작성을 중단함. 담당자 판단 필요.")
                    await self._publish(run_id, project_id, task.agent_id, "escalated",
                                        f"{name}: 같은 반려 사유 연속 2회 → 자동 재작성 중단", task_id=task.task_id,
                                        artifact_id=artifact.artifact_id, two_strike=two_strike, retry=retry)
                if review.decision == "ESCALATE":
                    if two_strike:
                        await _emit(on_progress, f"⛔ [{name}] 같은 반려 사유가 연속 2회 반복 → 자동 재작성 중단, 팀장 판단 요청")
                    else:
                        await _emit(on_progress, f"⚠️ [{name}] {retry}회 재작성 후에도 반려 → 팀장 판단 요청")
                    outcome = _TaskOutcome(task, "escalated", artifact, review)
                    break

                retry += 1
                fixes = [i.fix_instruction for i in review.issues
                         if not refine or refine.shadow or i.severity != "minor"] or ["리뷰 지적사항을 반영하라."]
                if refine and not refine.shadow:
                    previous_content = self.bb.read_content(artifact)[:24000]
                    fixes.append("직전 결과 중 지적된 범위만 수정하고 나머지 절·속성은 그대로 유지하라.")
                    if previous_output and refine.patches:
                        from .refine_loop import patched
                        try:
                            next_output = (patched(previous_output, refine.patches), artifact.author_model)
                        except (KeyError, IndexError, TypeError, ValueError):
                            fixes.append("부분 수정 경로가 유효하지 않아 적용되지 않았습니다.")
                max_retry = (self.settings.refine_max_rounds - 1 if refine and not refine.shadow
                             else self.settings.max_review_retries)
                await _emit(on_progress, f"↩️ [{name}] 리뷰 반려 → 수정 후 재실행 ({retry}/{max_retry})")
        except Exception as exc:  # noqa: BLE001
            log.exception("%s 실행 실패", task.task_id)
            outcome = _TaskOutcome(task, "error", error=str(exc))
            await self._publish(run_id, project_id, task.agent_id, "failed", str(exc), task_id=task.task_id)
        outcome.usage = task_usage
        return outcome


def _token_meta(u: dict[str, Any]) -> dict[str, Any]:
    """Core PR 5: 토큰 출처(actual/estimated/unavailable) · 추정치 · 캐시 적중 · 컨텍스트 패킹 요약을 이벤트 data 에 남긴다."""
    if not u:
        return {}
    out: dict[str, Any] = {"token_source": u.get("token_source")}
    for k in ("estimated_input_tokens", "estimated_output_tokens", "tokenizer"):
        if u.get(k):
            out[k] = u[k]
    if u.get("cache_hit"):
        out["cache_hit"] = True
    if u.get("context_pack"):
        out["context_pack"] = u["context_pack"]
    return out


async def _emit(on_progress: ProgressFn, msg: str) -> None:
    log.info(msg)
    if on_progress is None:
        return
    try:
        await on_progress(msg)
    except Exception:  # noqa: BLE001  진행 보고 실패가 실행을 멈추면 안 됨
        log.warning("진행 콜백 실패", exc_info=True)


def format_result(result: EngineResult, max_artifacts: int = 8) -> str:
    """CLI/Slack 공용 결과 요약 텍스트 (Markdown)."""
    lines = [result.message]
    # v0.62.1: 예산 점검 · 미해결 QA 같은 부가 안내를 먼저 (Slack 섹션 길이 제한으로 뒤가 잘려도 보이도록)
    for note in result.notes:
        lines.append(f"\n{note}")
    for art in result.artifacts[:max_artifacts]:
        card = art.summary
        lines.append(f"\n*{art.author.name}* · `{art.artifact_id}` [{art.status}]")
        lines.append(f"> {card.headline}")
        for f in card.key_findings[:3]:
            lines.append(f"• {f}")
        if card.open_risks:
            lines.append(f"⚠ 리스크: {card.open_risks[0]}")
    if result.gate and result.gate.get("kind") == "escalation":
        for esc in result.gate.get("escalations", []):
            for issue in esc.get("issues", [])[:3]:
                lines.append(f"❗ [{issue['severity']}/{issue['category']}] {issue['description']}")
    totals = result.usage_totals()
    if totals:
        lines.append("\n_토큰: " + ", ".join(
            f"{p} {t['input_tokens']:,}→{t['output_tokens']:,} ({t['calls']}회)" for p, t in totals.items()) + "_")
    return "\n".join(lines)
