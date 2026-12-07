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


def _now() -> datetime:
    return datetime.now(timezone.utc)


AgentId = Literal[
    "researcher", "strategist", "planner",
    "hw_eng", "fw_eng", "me_eng",
    "pmo_wbs", "ppt_builder",
]
ArtifactType = Literal["research", "business", "prd", "hw", "fw", "me", "wbs", "ppt"]
PlaybookId = Literal["pb_poc_proposal", "pb_proto_plan", "pb_tech_dive", "pb_spec_tradeoff"]
Tier = Literal["tier0_direct", "tier1_targeted", "tier2_playbook"]


class Actor(BaseModel):
    id: str  # 예: "lead_01", "slack_U12345", "agent_hw_eng"
    name: str
    role: Literal["lead", "planner", "hw", "fw", "me", "ai_agent"]
    is_human: bool = True


class IncomingEvent(BaseModel):
    event_id: str
    project_id: str  # Slack channel_id와 1:1 매핑
    thread_id: str   # Slack thread_ts와 1:1 매핑
    source: Literal["cli", "slack"]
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
    charter_updates: Optional[dict[str, Any]] = None
    subtasks: list[SubTask] = Field(default_factory=list)


class SummaryCard(BaseModel):
    """Pass-by-Reference용 경량 요약 카드 (~300토큰 제한)"""
    headline: str
    key_findings: list[str] = Field(max_length=5)
    key_metrics: dict[str, Any] = Field(default_factory=dict)
    open_risks: list[str] = Field(default_factory=list)


class Artifact(BaseModel):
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
    """에이전트 출력: [Markdown 상세 보고서] + [SummaryCard]"""
    report_markdown: str
    summary: SummaryCardLLM


class ReviewLLM(BaseModel):
    decision: Literal["PASS", "REJECT"]
    issues: list[ReviewIssue] = Field(default_factory=list)
    advisory_notes: list[str] = Field(default_factory=list)
