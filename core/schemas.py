"""Core 데이터 규격 (명세서 4장).

상단: 5대 핵심 계약 모델 (명세서 그대로, utcnow → timezone-aware now 로만 변경)
하단: LLM Structured Output 전용 모델.
  Claude/OpenAI 의 Structured Output 은 `dict[str, Any]` 같은 열린 객체를
  허용하지 않으므로, LLM 이 채우는 스키마는 이름/값 쌍 리스트로 받고
  코드에서 Core 모델로 변환한다.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from .versions import Release


def _now() -> datetime:
    return datetime.now(timezone.utc)


AgentId = Literal[
    "researcher", "strategist", "planner",
    "hw_eng", "fw_eng", "me_eng",
    "pmo_wbs", "ppt_builder",
]
# v0.6: detail = 큐레이터가 등록한 세부 산출물(테스트 리포트·회로도·지그 설계 등, 에이전트 컨텍스트에는 넣지 않음)
ArtifactType = Literal["research", "business", "prd", "hw", "fw", "me", "wbs", "ppt", "detail"]
PlaybookId = Literal["pb_poc_proposal", "pb_proto_plan", "pb_tech_dive", "pb_spec_tradeoff", "pb_deep_research"]
Tier = Literal["tier0_direct", "tier_clarify", "tier1_targeted", "tier2_playbook"]


class Actor(BaseModel):
    id: str  # 예: "lead_01", "slack_U12345", "agent_hw_eng"
    name: str
    role: Literal["lead", "planner", "hw", "fw", "me", "ai_agent"]
    is_human: bool = True


class IncomingEvent(BaseModel):
    event_id: str
    project_id: str  # Slack channel_id와 1:1 매핑
    thread_id: str   # Slack thread_ts와 1:1 매핑
    source: Literal["cli", "slack", "web"]
    actor: Actor
    message: str
    attachments: list[str] = Field(default_factory=list)  # 로컬 다운로드된 파일 경로
    timestamp: datetime = Field(default_factory=_now)


class PoCCharter(BaseModel):
    """선행연구 프로토타입 과제 헌장 (모든 에이전트가 공통 참조하는 100토큰 기준표)"""
    core_hypothesis: str = ""
    success_kpis: dict[str, Any] = Field(default_factory=dict)
    proto_budget_krw: Optional[int] = None
    target_demo_weeks: Optional[int] = None
    regulatory_boundary: str = "일반 미용기기 범위 유지"


class SubTask(BaseModel):
    task_id: str
    agent_id: AgentId
    instruction: str
    input_artifact_ids: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)  # 비어있으면 병렬 실행
    require_llm_review: bool = False


class TaskPlan(BaseModel):
    tier: Tier
    playbook_id: Optional[PlaybookId] = None
    intent_summary: str
    direct_answer: Optional[str] = None
    clarification_questions: list[str] = Field(default_factory=list)
    charter_updates: Optional[dict[str, Any]] = None
    subtasks: list[SubTask] = Field(default_factory=list)


class SummaryCard(BaseModel):
    """Pass-by-Reference용 경량 요약 카드 (~300토큰 제한)"""
    headline: str
    key_findings: list[str] = Field(max_length=5)
    key_metrics: dict[str, Any] = Field(default_factory=dict)
    open_risks: list[str] = Field(default_factory=list)


class Artifact(BaseModel):
    release: Release | None = None
    artifact_id: str
    project_id: str
    artifact_type: ArtifactType
    version: int = 1
    author: Actor
    author_model: str  # "provider:model" 형식 (예: "claude:claude-sonnet-5-5")
    status: Literal["draft", "verified", "approved", "rejected"] = "draft"
    summary: SummaryCard
    content_path: str
    created_at: datetime = Field(default_factory=_now)

    @property
    def author_provider(self) -> str:
        return self.author_model.split(":", 1)[0]


class ReviewIssue(BaseModel):
    severity: Literal["critical", "major", "minor"]
    category: Literal["grounding", "hypothesis_fit", "safety_physics", "over_engineering", "schema"]
    description: str
    fix_instruction: str


class ReviewResult(BaseModel):
    target_artifact_id: str
    reviewer_model: str
    decision: Literal["PASS", "REJECT", "ESCALATE"]
    issues: list[ReviewIssue] = Field(default_factory=list)
    advisory_notes: list[str] = Field(default_factory=list)
    retry_count: int = 0


class ProjectBlackboard(BaseModel):
    release: Release | None = None
    project_id: str
    project_name: str
    phase: Literal["ideation", "poc_proposal", "proto_plan", "execution"] = "ideation"
    charter: PoCCharter = Field(default_factory=PoCCharter)
    latest_artifacts: dict[str, str] = Field(default_factory=dict)  # {artifact_type: artifact_id}
    pending_human_gate: Optional[dict[str, Any]] = None


# ---------------------------------------------------------------------------
# LLM Structured Output 전용 스키마
# ---------------------------------------------------------------------------

class NamedValue(BaseModel):
    name: str
    value: str


def named_values_to_dict(items: list[NamedValue]) -> dict[str, Any]:
    """[{name, value}] → {name: value}. 숫자로 보이는 값은 숫자로 변환."""
    out: dict[str, Any] = {}
    for item in items:
        out[item.name] = _coerce_number(item.value)
    return out


def _coerce_number(value: str) -> Any:
    text = value.replace(",", "").replace("원", "").strip()
    try:
        if text and text.lstrip("-").isdigit():
            return int(text)
        return float(text) if text else value
    except ValueError:
        return value


class RuleCandidateLLM(BaseModel):
    """v0.62 학습 루프: 리뷰 반려 · 사람 교정 피드백에서 뽑은 '다른 과제에도 쓸 수 있는' 일반화 규칙 1문장."""
    reusable: bool = Field(description="다른 과제에도 재사용할 수 있는 일반 규칙이면 true, 이 과제에만 해당하면 false")
    domain: Literal["general", "hw", "fw", "me", "regulatory"] = "general"
    rule_text: str = Field(default="", description="명령형 한 문장 (예: 'RF 전극 표면 온도는 43°C 이하로 FW 인터락을 건다')")


class CharterUpdateLLM(BaseModel):
    """대화에서 추출한 PoCCharter 변경분. 언급되지 않은 항목은 null."""
    core_hypothesis: Optional[str] = None
    success_kpis: list[NamedValue] = Field(default_factory=list)
    proto_budget_krw: Optional[int] = None
    target_demo_weeks: Optional[int] = None
    regulatory_boundary: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {}
        if self.core_hypothesis:
            d["core_hypothesis"] = self.core_hypothesis
        if self.success_kpis:
            d["success_kpis"] = named_values_to_dict(self.success_kpis)
        if self.proto_budget_krw is not None:
            d["proto_budget_krw"] = self.proto_budget_krw
        if self.target_demo_weeks is not None:
            d["target_demo_weeks"] = self.target_demo_weeks
        if self.regulatory_boundary:
            d["regulatory_boundary"] = self.regulatory_boundary
        return d


class TargetedTaskLLM(BaseModel):
    agent_id: AgentId
    instruction: str
    require_llm_review: bool = False


class RouterDecisionLLM(BaseModel):
    """라우터 LLM 출력. tier2 의 subtasks 는 코드의 Playbook 에서 로드한다."""
    tier: Tier
    playbook_id: Optional[PlaybookId] = None
    intent_summary: str
    direct_answer: Optional[str] = None
    clarification_questions: list[str] = Field(
        default_factory=list,
        description="tier_clarify 일 때만 채움: 실행 전 반드시 확정해야 할 날카로운 공학 역질문 2~3개",
    )
    charter_updates: Optional[CharterUpdateLLM] = None
    targeted_tasks: list[TargetedTaskLLM] = Field(default_factory=list)


class SummaryCardLLM(BaseModel):
    headline: str
    key_findings: list[str]
    key_metrics: list[NamedValue] = Field(default_factory=list)
    open_risks: list[str] = Field(default_factory=list)

    def to_card(self) -> SummaryCard:
        return SummaryCard(
            headline=self.headline.strip(),
            key_findings=[f for f in self.key_findings if f.strip()][:5],
            key_metrics=named_values_to_dict(self.key_metrics),
            open_risks=self.open_risks[:5],
        )


class AgentOutputLLM(BaseModel):
    """에이전트 출력: [Markdown 상세 보고서] + [SummaryCard] (+ Python 검산할 계산식 + 예상도 프롬프트)"""
    report_markdown: str
    summary: SummaryCardLLM
    calculations: list["CalcRequestLLM"] = Field(default_factory=list)
    visual_concept_prompt: str = Field(
        default="",
        description="v1.0: 기구/제품 컨셉 예상도나 내부 단면 개념도 생성이 도움될 때만 채우는 상세 이미지 프롬프트",
    )


class ReviewLLM(BaseModel):
    decision: Literal["PASS", "REJECT"]
    issues: list[ReviewIssue] = Field(default_factory=list)
    advisory_notes: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# v0.2: PPT 빌더 표준 입력 스키마 (SlideDeckSpec)
# ---------------------------------------------------------------------------

LayoutType = Literal[
    "cover",             # 0: 표지 (제목, 부제, 날짜/작성자)
    "exec_summary",      # 1: 핵심 요약 (Action Title + 3단 핵심 카드)
    "spec_comparison",   # 2: 경쟁사/기술 스펙 비교표
    "chart_insight",     # 3: 좌측 데이터 차트(PNG) + 우측 핵심 인사이트
    "system_overview",   # 4: 프로토타입 구성 (HW/FW/ME 3단 요약)
    "roadmap_wbs",       # 5: Benchtop → Working Mockup → 검증 마일스톤
    "risk_mitigation",   # 6: 레드팀 리스크 & 대응방안 표
    "visual_figure",     # 7: 좌측 컨셉 예상도/논문·실험 도면 이미지 + 우측 공학 해설
]


class ChartSpec(BaseModel):
    chart_type: Literal["bar", "line", "pie", "horizontal_bar"]
    title: str
    labels: list[str]
    datasets: list[dict[str, Any]]  # [{"name": "자사안", "values": [10, 20, 30]}]
    unit: str = ""


class TableData(BaseModel):
    headers: list[str]
    rows: list[list[str]]


class SlideItem(BaseModel):
    slide_no: int
    layout_type: LayoutType
    action_title: str        # 결론형 제목 (30자 이내 권장)
    subtitle: str = ""
    bullets: list[str] = Field(default_factory=list)  # 최대 4개, 각 45자 이내
    table_data: Optional[TableData] = None
    chart_spec: Optional[ChartSpec] = None
    image_path: str = ""     # visual_figure 등 슬라이드에 삽입할 예상도·논문 도면 이미지 경로 (<available_visual_assets>)
    image_caption: str = ""  # 이미지 하단 출처·캡션
    speaker_notes: str = ""  # 경영진 예상 질문(Q&A) 및 발표 스크립트


class SlideDeckSpec(BaseModel):
    deck_title: str
    subtitle: str
    slides: list[SlideItem]


# ---- LLM Structured Output 용 (datasets 를 닫힌 객체로) ----

class ChartDatasetLLM(BaseModel):
    name: str
    values: list[float]


class ChartSpecLLM(BaseModel):
    chart_type: Literal["bar", "line", "pie", "horizontal_bar"]
    title: str
    labels: list[str]
    datasets: list[ChartDatasetLLM]
    unit: str = ""


class SlideItemLLM(BaseModel):
    slide_no: int
    layout_type: LayoutType
    action_title: str
    subtitle: str = ""
    bullets: list[str] = Field(default_factory=list)
    table_data: Optional[TableData] = None
    chart_spec: Optional[ChartSpecLLM] = None
    image_path: str = ""
    image_caption: str = ""
    speaker_notes: str = ""


class SlideDeckSpecLLM(BaseModel):
    deck_title: str
    subtitle: str
    slides: list[SlideItemLLM]

    def to_spec(self) -> SlideDeckSpec:
        return SlideDeckSpec.model_validate(self.model_dump())


class PPTAgentOutputLLM(BaseModel):
    """ppt_builder 에이전트 출력: 스토리보드 보고서 + 요약 카드 + SlideDeckSpec"""
    report_markdown: str
    summary: SummaryCardLLM
    deck: SlideDeckSpecLLM


# ---------------------------------------------------------------------------
# v0.3: 프로토타입 WBS / 엔지니어링 계산 / 외부 검색
# ---------------------------------------------------------------------------

class WBSTask(BaseModel):
    task_id: str                                # 예: "T1.1"
    phase: Literal["Benchtop_PoC", "Working_Mockup", "Validation_Demo"]
    discipline: Literal["Planner", "HW", "FW", "ME", "Common"]
    task_name: str
    deliverable: str                            # 산출물 (예: "Eval-Kit 구동 파형 측정 데이터")
    start_week: int                             # 시작 주차 (1부터 시작)
    duration_weeks: int                         # 소요 기간 (주)
    est_cost_krw: int = 0                       # 예상 시제품 제작/부품/외주 비용
    dependency: str = ""                        # 선행 Task ID


class PrototypeWBS(BaseModel):
    project_name: str
    total_weeks: int
    total_budget_krw: int
    tasks: list[WBSTask]


class NamedNumber(BaseModel):
    name: str
    value: float


class CalcRequestLLM(BaseModel):
    """에이전트가 암산 대신 Python 으로 검산받을 계산식."""
    name: str                       # 결과 이름 (예: est_proto_cost_krw, battery_hours)
    expression: str                 # 예: "sum([pcb, mcu, rf_amp]) * 1.1" 또는 여러 줄 스크립트(result = ...)
    variables: list[NamedNumber] = Field(default_factory=list)
    unit: str = ""


class SearchQueriesLLM(BaseModel):
    market_query: str               # 웹/경쟁사 검색어
    pubmed_query: str               # PubMed 영어 검색어 (예: radiofrequency skin tightening collagen)
    patent_query: str               # 특허 검색어 (영어 권장)


class PMOAgentOutputLLM(BaseModel):
    """pmo_wbs 에이전트 출력: 보고서 + 요약 + 프로토타입 WBS"""
    report_markdown: str
    summary: SummaryCardLLM
    wbs: PrototypeWBS


AgentOutputLLM.model_rebuild()


class BottleneckParseLLM(BaseModel):
    """v0.85: Slack 병목·지연 보고 문장 → 구조화."""
    title: str
    category: str = "cross_team"
    counterparty: str = ""
    impact_summary: str = ""
    expected_resolve_date: str = ""
