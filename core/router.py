"""3-Tier 라우터 + 4대 표준 Playbook (명세서 5.3).

라우터 LLM(Claude)은 tier/playbook/헌장 업데이트만 판단하고,
tier2 의 SubTask DAG 는 아래 코드의 Playbook 정의에서 결정적으로 로드한다.
(라우팅 토큰을 줄이고 Playbook 구조가 매번 흔들리지 않게 하기 위함)
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Optional

from agents.prompts import ROUTER_PROMPT
from agents.registry import summary_to_text

from .blackboard import Blackboard
from .config import Settings
from .llm_clients import LLMClientProtocol
from .schemas import IncomingEvent, ProjectBlackboard, RouterDecisionLLM, SubTask, TaskPlan

log = logging.getLogger("rdax.router")

# --------------------------------------------------------------------------
# 4대 표준 Playbook
#   (task_id, agent_id, depends_on, require_llm_review, instruction)
#   {request} 는 팀장 요청 원문으로 치환된다.
# --------------------------------------------------------------------------
_PB = list[tuple[str, str, list[str], bool, str]]

PLAYBOOKS: dict[str, _PB] = {
    # researcher + strategist(병렬) → planner → [Review] → hw + fw + me(병렬) → [Review] → HumanGate(PPT 승인)
    "pb_poc_proposal": [
        ("t1_research", "researcher", [], False,
         "다음 아이디어의 피부과학 기전, 경쟁사 스펙, 선행특허 회피 포인트를 조사하라: {request}"),
        ("t2_strategy", "strategist", [], False,
         "다음 아이디어의 시장 기회, 시제품 예산, 의료/미용기기 경계, 레드팀 실패 요인을 분석하라: {request}"),
        ("t3_plan", "planner", ["t1_research", "t2_strategy"], True,
         "리서치/전략 요약을 근거로 PoC 기획서(핵심 가설, 정량 KPI, Go/No-Go 기준)를 작성하라. 요청: {request}"),
        ("t4_hw", "hw_eng", ["t3_plan"], True,
         "PoC 기획서 기준으로 HW 개략 타당성과 시제품 BOM/예산을 검토하라."),
        ("t5_fw", "fw_eng", ["t3_plan"], True,
         "PoC 기획서 기준으로 FW 개략 구조, 파라미터 튜닝/로깅, 안전 인터락 타당성을 검토하라."),
        ("t6_me", "me_eng", ["t3_plan"], True,
         "PoC 기획서 기준으로 목업 구조, 접촉부 소재/방열, 실험 지그의 개략 타당성과 예산을 검토하라."),
    ],
    # hw + me(병렬) → fw → [Review] → pmo
    "pb_proto_plan": [
        ("t1_hw", "hw_eng", [], False, "Benchtop PoC 용 HW 상세 설계(블록도, 계측 포인트, BOM)를 작성하라: {request}"),
        ("t2_me", "me_eng", [], False, "Working Mockup 과 실험 지그 상세 설계를 작성하라: {request}"),
        ("t3_fw", "fw_eng", ["t1_hw", "t2_me"], True,
         "HW/ME 설계 요약을 바탕으로 FW 상세 설계(제어, 튜닝/로깅, 안전 인터락)를 작성하라: {request}"),
        ("t4_wbs", "pmo_wbs", ["t3_fw"], False,
         "HW/ME/FW 설계를 바탕으로 단계별 WBS, 리드타임, 테스트 프로토콜을 작성하라: {request}"),
    ],
    # researcher → hw → [Review]
    "pb_tech_dive": [
        ("t1_research", "researcher", [], False, "다음 기술/기전을 심층 조사하라: {request}"),
        ("t2_hw", "hw_eng", ["t1_research"], True,
         "리서치 요약을 바탕으로 PoC 구현 관점의 HW 적용 가능성과 필요 부품을 정리하라: {request}"),
    ],
    # v0.7: 정식 발의 직후 심층리서치 (Lead Researcher + 트랙별 Sub-Agents + sub_verifier 근거 등급)
    "pb_deep_research": [
        ("t1_research", "researcher", [], True,
         "정식 발의된 과제의 필요성 · 배경 · 문헌적 근거를 심층 조사하고 Evidence Matrix 를 만들어라: {request}"),
    ],
    # hw + fw + me + strategist(병렬 영향도) → [Review]
    "pb_spec_tradeoff": [
        ("t1_hw", "hw_eng", [], True, "다음 사양 변경이 HW(회로/전원/BOM)에 미치는 영향을 분석하라: {request}"),
        ("t2_fw", "fw_eng", [], True, "다음 사양 변경이 FW(제어/인터락/로깅)에 미치는 영향을 분석하라: {request}"),
        ("t3_me", "me_eng", [], True, "다음 사양 변경이 기구(목업/방열/지그)에 미치는 영향을 분석하라: {request}"),
        ("t4_biz", "strategist", [], True, "다음 사양 변경이 예산/규제 경계/시장성에 미치는 영향을 분석하라: {request}"),
    ],
}

PLAYBOOK_PHASE = {
    "pb_poc_proposal": "poc_proposal",
    "pb_proto_plan": "proto_plan",
}


def load_playbook(playbook_id: str, request: str) -> list[SubTask]:
    return [
        SubTask(
            task_id=task_id,
            agent_id=agent_id,  # type: ignore[arg-type]
            instruction=instruction.format(request=request),
            depends_on=list(deps),
            require_llm_review=review,
        )
        for task_id, agent_id, deps, review, instruction in PLAYBOOKS[playbook_id]
    ]


def decision_to_plan(decision: RouterDecisionLLM, request: str) -> TaskPlan:
    charter_updates: Optional[dict[str, Any]] = decision.charter_updates.to_dict() if decision.charter_updates else None
    tier = decision.tier
    subtasks: list[SubTask] = []
    questions = [q.strip() for q in (decision.clarification_questions or []) if q and q.strip()][:5]
    direct_answer = decision.direct_answer

    if tier == "tier_clarify":
        if not questions and not direct_answer:
            tier = "tier0_direct"
        elif not direct_answer and questions:
            direct_answer = (
                "정확한 공학 구현안을 제안하기 위해 아래 사항을 먼저 확인해 주세요:\n"
                + "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
            )
    elif tier == "tier2_playbook":
        if decision.playbook_id is None:
            # Playbook 미지정이면 가장 일반적인 PoC 제안으로 처리
            decision.playbook_id = "pb_poc_proposal"
        subtasks = load_playbook(decision.playbook_id, request)
    elif tier == "tier1_targeted":
        for i, t in enumerate(decision.targeted_tasks, start=1):
            subtasks.append(SubTask(
                task_id=f"t{i}_{t.agent_id}", agent_id=t.agent_id,
                instruction=t.instruction or request, require_llm_review=t.require_llm_review,
            ))
        if not subtasks:  # 대상 에이전트가 비었으면 direct 로 강등
            tier = "tier0_direct"

    return TaskPlan(
        tier=tier,
        playbook_id=decision.playbook_id if tier == "tier2_playbook" else None,
        intent_summary=decision.intent_summary,
        direct_answer=direct_answer if tier in ("tier0_direct", "tier_clarify") else None,
        clarification_questions=questions if tier == "tier_clarify" else [],
        charter_updates=charter_updates or None,
        subtasks=subtasks,
    )


class Router:
    def __init__(self, settings: Settings, llm: LLMClientProtocol, blackboard: Blackboard):
        self.settings = settings
        self.llm = llm
        self.bb = blackboard
        self.memory_fn: Optional[Any] = None  # Engine 2.3: (project_id, query) -> (memory_xml, ontology_xml)
        # Engine 3.0.0: Fast 티어 사용 가능 여부 (팀 공용 즉답 한도 · 키). Engine 이 연결한다. None 이면 항상 시도
        self.fast_gate: Optional[Callable[[], bool]] = None
        self.plan_gps_fn: Optional[Callable[[str], str]] = None  # Engine 3.1.0: <current_plan_gps> 블록 (Phase 2)
        self.scopes: dict[str, Any] = {}  # Engine 4.17.0(AI-01): 요청(event_id)별 근거 범위. 엔진이 꺼내 관측에 남긴다

    def build_prompt(self, project: ProjectBlackboard, event: IncomingEvent) -> str:
        parts = self.build_parts(project, event)
        try:
            from .ai_observe import Scope

            sc = Scope()
            for bucket, label, text, extra in parts:
                sc.add(bucket, label, text, **extra)
            if len(self.scopes) > 200:
                self.scopes.clear()
            self.scopes[event.event_id] = sc.summary()
        except Exception:  # noqa: BLE001
            log.debug("라우팅 근거 범위 기록 실패", exc_info=True)
        return "\n\n".join(text for _b, _l, text, extra in parts if extra.get("kept", True))

    def build_parts(self, project: ProjectBlackboard, event: IncomingEvent) -> list[tuple[str, str, str, dict[str, Any]]]:
        """라우팅 프롬프트의 블록을 근거 묶음(공통 · 필수 · 관련 · 선택)과 함께 돌려준다. 순서는 종전 프롬프트와 같다."""
        summaries = self.bb.get_verified_summaries(project.project_id)
        history = self.bb.recent_events(project.project_id, event.thread_id, limit=6)
        parts: list[tuple[str, str, str, dict[str, Any]]] = []
        if self.plan_gps_fn is not None:
            try:
                gps = self.plan_gps_fn(project.project_id)
                if gps:
                    parts.append(("common", "계획 위치", gps, {}))
            except Exception:  # noqa: BLE001
                pass
        parts += [
            ("common", "과제 · 단계", f"<project name=\"{project.project_name}\" phase=\"{project.phase}\" />", {}),
            ("common", "PoC 헌장", "<poc_charter>\n" + project.charter.model_dump_json(indent=1) + "\n</poc_charter>", {}),
        ]
        if summaries:
            parts.append(("related", f"검증된 요약 {len(summaries)}건", "<verified_summaries>\n" + "\n".join(
                f"- {t}: {summary_to_text(c)}" for t, c in summaries.items()) + "\n</verified_summaries>", {"count": len(summaries)}))
        if self.memory_fn is not None:
            try:
                mem_xml, ont_xml = self.memory_fn(project.project_id, event.message)
                if mem_xml:
                    parts.append(("related", "과제 기억", mem_xml, {}))
                if ont_xml:
                    parts.append(("related", "공학 관계", ont_xml, {}))
            except Exception:  # noqa: BLE001
                pass
        prior = [h for h in history if h["event_id"] != event.event_id]
        if prior:
            parts.append(("optional", f"스레드 이전 대화 {len(prior)}개", "<thread_history>\n" + "\n".join(
                f"- {json.loads(h['actor_json']).get('name', '?')}: {h['message'][:300]}" for h in prior
            ) + "\n</thread_history>", {"count": len(prior), "reason": "cut" if any(len(h["message"]) > 300 for h in prior) else ""}))
        if event.attachments:
            parts.append(("required", f"첨부 {len(event.attachments)}건", "<attachments>\n" + "\n".join(f"- {p}" for p in event.attachments)
                          + "\n</attachments>", {"count": len(event.attachments)}))
        if self.settings.refine_loop == "on":
            from .verifiers.rules import missing
            fields = missing(event.message + " " + project.charter.model_dump_json())
            if fields:
                parts.append(("common", "필수 조건 확인 지시", "필수 조건 중 아직 근거가 없으면 역질문하라. 입력 또는 추정 보류 선택지를 제공: "
                              + ", ".join(fields), {}))
        parts.append(("required", "요청", f"<request>\n{event.message}\n</request>", {}))
        return parts

    def use_fast(self) -> bool:
        if (self.settings.router_tier or "fast") != "fast" or not hasattr(self.llm, "fast_structured"):
            return False
        if self.fast_gate is None:
            return True
        try:
            return bool(self.fast_gate())
        except Exception:  # noqa: BLE001
            return False

    async def route(self, project: ProjectBlackboard, event: IncomingEvent) -> tuple[TaskPlan, dict[str, Any]]:
        """Engine 3.0.0: 의도 분류는 Fast 티어(팀 공용 경량 모델 직통 · 시스템 스코프)로 먼저 한다.
        한도 초과 · 키 없음 · 실패 · 타임아웃이면 종전 경로(개인 구독 → 개인 키 → 팀 공용 주 모델)로 넘긴다."""
        prompt = self.build_prompt(project, event)
        if self.use_fast():
            try:
                decision, usage = await self.llm.fast_structured(ROUTER_PROMPT, prompt, RouterDecisionLLM)  # type: ignore[attr-defined]
                return decision_to_plan(decision, event.message), usage
            except Exception as exc:  # noqa: BLE001
                log.warning("Fast 라우팅 실패 → 종전 라우팅 경로로 넘깁니다: %s", exc)
        provider = self.settings.resolve_provider("claude")
        model = self.settings.model_for(provider)
        decision, usage = await self.llm.generate_structured(
            provider, model, ROUTER_PROMPT, prompt, RouterDecisionLLM
        )
        return decision_to_plan(decision, event.message), usage
