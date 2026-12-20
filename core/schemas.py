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
from .families import family

from pydantic import BaseModel, Field, PrivateAttr

from .versions import Release
from .ecad.model import CircuitIRLLM
from .mech_spec import MechSpecLLM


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


EvidenceKind = Literal["verifier", "anchor", "calc", "standard", "ir", "none"]

class Evidence(BaseModel):
    kind: EvidenceKind
    ref: str = ""          # finding code / anchor_id / calc id / vault clause id / IR 노드.속성
    quote: str = ""        # 원문 인용(앵커일 때)

class CritiqueIssue(BaseModel):
    issue_id: str          # 서버가 다시 매긴다
    severity: Literal["critical", "major", "minor"]
    category: Literal["grounding", "hypothesis_fit", "safety_physics", "over_engineering",
                      "schema", "manufacturability", "requirement_gap"]
    target: str            # IR 경로 또는 보고서 절
    claim: str             # 무엇이 틀렸다고 보는가
    evidence: Evidence
    fix: str               # 구체 수정안 (IR 패치 제안 가능)

class PatchOp(BaseModel):
    op: Literal["replace", "add", "remove"]
    path: str
    value: str | float | bool | None = None


class IssueResponse(BaseModel):
    issue_id: str
    action: Literal["accept", "rebut", "defer"]   # defer = 사람 입력 필요 → 가정 장부로
    patch: list[PatchOp] = Field(default_factory=list)                         # RFC 6902 JSON Patch (IR 수정일 때)
    rebuttal: str = ""
    evidence: Optional[Evidence] = None

class JudgeRuling(BaseModel):
    issue_id: str
    ruling: Literal["uphold", "dismiss", "needs_human"]
    reason: str

class Assumption(BaseModel):
    assumption_id: str
    statement: str
    value: str = ""
    unit: str = ""
    source: Literal["user", "datasheet", "standard", "measurement", "estimate"]
    confidence: Literal["high", "medium", "low"] = "low"
    owner: str = ""        # 확인 담당(이메일 아님, 역할명 또는 표시 이름)

class CritiqueLLM(BaseModel):
    issues: list[CritiqueIssue] = Field(default_factory=list)


class ResponsesLLM(BaseModel):
    responses: list[IssueResponse] = Field(default_factory=list)


class RulingsLLM(BaseModel):
    rulings: list[JudgeRuling] = Field(default_factory=list)


class Artifact(BaseModel):
    _draft: Any = PrivateAttr(default=None)
    verification: dict[str, Any] = Field(default_factory=dict)  # server-side verifier evidence only
    same_family_review: bool = False
    assumptions: list[Assumption] = Field(default_factory=list)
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
        return family(self.author_model)

    @property
    def author_runtime(self) -> str:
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


# ---------------------------------------------------------------------------
# Engine 2.4.0: 그래픽 회로도·블록도 / 대화형 시뮬레이션 웹앱 / 실험환경 셋팅 엑셀 스키마
# ---------------------------------------------------------------------------

SchematicTopology = Literal[
    "gan_half_bridge",
    "class_e_rf",
    "sync_boost_power",
    "closed_loop_control",
    "thermal_rc_network",
    "custom_block",
]
SchematicNodeKind = Literal[
    "source",
    "fet_gan",
    "fet_si",
    "inductor",
    "capacitor",
    "resistor_load",
    "driver",
    "mcu",
    "sensor",
    "block",
]
SimulationKind = Literal[
    "rf_power_amp",
    "battery_power_budget",
    "thermal_transient",
    "pid_closed_loop",
]


class SchematicNodeLLM(BaseModel):
    node_id: str = Field(description="짧은 영문 노드 식별자 (예: v_in, drv, q_gan, l_res, c_match, r_skin)")
    label: str = Field(description="도면에 표시할 단계/부품 이름 (예: 'GaN Half-Bridge Stage', '공진 매칭 네트워크')")
    part_number: str = Field(default="", description="핵심 소자·IC 품번 (예: 'EPC2051', 'LMG1210', 'STM32G474')")
    kind: SchematicNodeKind = "block"
    params: list[str] = Field(default_factory=list, description="핵심 정격/소자값 최대 3개 (예: ['100V / 15mΩ', 'Coss=120pF', 'fsw=1MHz'])")


class SchematicEdgeLLM(BaseModel):
    from_id: str
    to_id: str
    signal_label: str = Field(default="", description="배선/신호 라벨 (예: 'Vbus 24V', 'PWM 1MHz (DT 12ns)', 'RF Out 15W')")
    is_feedback: bool = Field(default=False, description="센서→MCU 피드백 루프 배선이면 true")


class SchematicProbeLLM(BaseModel):
    node_id: str
    channel: str = Field(description="계측 채널/프로브명 (예: 'CH1 Vds', 'CH2 Vgs', 'CH3 I_rf', 'NTC1 T_skin')")
    target_range: str = Field(default="", description="정상 파형/범위 (예: '0~28V ZVS', '≤42.0°C')")


class SchematicSpecLLM(BaseModel):
    """Engine 2.4.0: 벡터 회로도·아키텍처 블록도(SVG+PNG) 생성용 구조화 스펙."""
    topology: SchematicTopology = "gan_half_bridge"
    title: str = Field(description="회로도/블록도 제목 (예: 'EPC2051 GaN Half-Bridge 1MHz RF 증폭 및 ZVS 매칭 회로도')")
    replaced_baseline: str = Field(default="", description="교체 대상 기존 구조가 있으면 기재 (예: '기존 Si MOSFET Class-E 증폭기')")
    design_notes: list[str] = Field(default_factory=list, description="회로도 하단에 표기할 핵심 설계 포인트 2~3줄")
    nodes: list[SchematicNodeLLM] = Field(default_factory=list)
    connections: list[SchematicEdgeLLM] = Field(default_factory=list)
    probe_points: list[SchematicProbeLLM] = Field(default_factory=list)


class SimulationParamLLM(BaseModel):
    key: str = Field(description="시뮬레이터 변수 키 (예: f_mhz, vdd_v, pout_w, rload_ohm, rds_mohm, coss_pf, qg_nc, deadtime_ns, rth_cw)")
    label: str = Field(description="슬라이더 한글 라벨 (예: '스위칭 주파수 f_sw', '드레인 전원 V_dd')")
    unit: str = Field(default="", description="단위 (예: 'MHz', 'V', 'W', 'Ω', 'mΩ', 'pF', 'ns', '°C/W')")
    min_val: float
    max_val: float
    default_val: float
    step: float = 0.1


class SimulationSpecLLM(BaseModel):
    """Engine 2.4.0: 오프라인 대화형 HTML5 시뮬레이션 웹 프로그램 + 비교 그래프(PNG) 스펙."""
    sim_kind: SimulationKind = "rf_power_amp"
    title: str = Field(description="시뮬레이터 제목 (예: 'GaN (EPC2051) vs 기존 Class-E 증폭기 손실·파형·열 시뮬레이터')")
    proposed_label: str = Field(default="제안 GaN 토폴로지", description="제안 구조 이름")
    baseline_label: str = Field(default="기존 Si Class-E", description="비교 기준 구조 이름")
    parameters: list[SimulationParamLLM] = Field(default_factory=list, description="사용자가 웹 슬라이더로 조절할 파라미터 목록 (4~8개)")
    target_efficiency_pct: float = Field(default=88.0, description="목표 효율 (%)")
    max_temp_c: float = Field(default=42.0, description="안전 상한 온도 (°C)")


class LabEquipmentItemLLM(BaseModel):
    channel_or_tool: str = Field(description="장비/채널명 (예: 'OSC CH1 (차동 프로브)', 'DC Power Supply', 'NTC 열전대 #1')")
    measurement_point: str = Field(description="연결 위치/테스트 포인트 (예: 'TP1 Low-side GaN V_ds', '팬텀 표피 중심')")
    setting: str = Field(description="장비 셋팅값 (예: '10V/div, BW 200MHz, 1GS/s', '24.0V / Current Limit 1.5A')")


class LabMetricRowLLM(BaseModel):
    test_id: str = Field(description="시험 항목 ID (예: 'EXP-01')")
    condition: str = Field(description="시험 조건 (예: 'f_sw=1.0MHz, R_load=50Ω, P_out=15W')")
    metric_name: str = Field(description="측정 지표명 (예: '시스템 전력 효율', 'GaN 케이스 온도', '피부 팬텀 표면 온도')")
    unit: str = Field(default="", description="단위 (예: '%', '°C', 'V', 'W', 'ns')")
    min_limit: Optional[float] = Field(default=None, description="합격 하한 (없으면 null)")
    max_limit: Optional[float] = Field(default=None, description="합격 상한 (없으면 null)")


class LabSetupSpecLLM(BaseModel):
    """Engine 2.4.0: 엔지니어가 실측 숫자만 입력하면 평균·편차·PASS/FAIL 자동 판정되는 실험환경 셋팅 엑셀 스펙."""
    title: str = Field(description="실험 셋팅 시트 제목 (예: 'EPC2051 GaN RF 증폭기 벤치탑 검증 실험 셋팅 및 측정 시트')")
    objective: str = Field(description="실험 목적 1문장")
    equipment_setup: list[LabEquipmentItemLLM] = Field(default_factory=list)
    safety_cutoffs: list[str] = Field(default_factory=list, description="실험 중 즉시 차단 기준 2~4개")
    measurements: list[LabMetricRowLLM] = Field(default_factory=list, description="측정값만 입력하면 자동 판정할 항목 목록 (4~10개)")


class ClaimLLM(BaseModel):
    claim_id: str = Field(max_length=100)
    text: str = Field(max_length=600)
    param: str = Field(default="", max_length=100)
    value: str = Field(default="", max_length=50)
    unit: str = Field(default="", max_length=32)
    column: Literal["", "min", "typ", "max"] = ""
    condition: str = Field(default="", max_length=160)
    source_doc: str = Field(default="", max_length=100)
    source_page: int = Field(default=0, ge=0, le=1000000)
    quote: str = Field(default="", max_length=500)


class AgentOutputLLM(BaseModel):
    """에이전트 출력: [Markdown 상세 보고서] + [SummaryCard] (+ Python 검산 계산식 + 예상도 프롬프트 + 회로도/시뮬레이션/실험셋팅)"""
    circuit_ir: CircuitIRLLM | None = None
    claims: list[ClaimLLM] = Field(default_factory=list, max_length=40)
    report_markdown: str
    summary: SummaryCardLLM
    assumptions: list[Assumption] = Field(default_factory=list)
    calculations: list["CalcRequestLLM"] = Field(default_factory=list)
    visual_concept_prompt: str = Field(
        default="",
        description="v1.0: 기구/제품 컨셉 예상도나 내부 단면 개념도 생성이 도움될 때만 채우는 상세 이미지 프롬프트",
    )
    schematic_spec: Optional[SchematicSpecLLM] = Field(
        default=None,
        description="Engine 2.4: 회로·전력 토폴로지·제어 루프·열회로 제안 또는 소자 변경 시 벡터 회로도/블록도(SVG/PNG)를 자동 생성하기 위한 구조화 스펙",
    )
    simulation_spec: Optional[SimulationSpecLLM] = Field(
        default=None,
        description="Engine 2.4: 파형·손실·효율·배터리·열응답·PID 제어를 웹 슬라이더로 즉시 실험할 대화형 HTML5 시뮬레이터 및 비교 그래프(PNG) 스펙",
    )
    mech_spec: Optional[MechSpecLLM] = None
    lab_setup_spec: Optional[LabSetupSpecLLM] = Field(
        default=None,
        description="Engine 2.4: 실험실 장비·프로브 연결표를 세팅하고 연구원이 실측값만 입력하면 PASS/FAIL 이 자동 계산되는 실험환경 엑셀(.xlsx) 스펙",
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
    figure_id: str = ""      # 코어 PR 4: 그림 등록부(figure_assets) ID. 있으면 image_path 보다 우선한다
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
    figure_id: str = ""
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
