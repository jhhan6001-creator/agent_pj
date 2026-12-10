"""2단계 적응형 리뷰어 (명세서 5.4).

1단계 (0토큰): Python 규칙 검증 — 스키마 누락, 원문 길이, 예산 초과
2단계 (교차 모델): require_llm_review=True 일 때만. 작성자와 다른 제공사가 감사
  - 작성자 claude/gemini → OpenAI 리뷰
  - 작성자 openai        → Claude 리뷰
retry_count >= max_review_retries(기본 2) 에서 REJECT 이면 ESCALATE 로 전환.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

from agents.prompts import REVIEWER_PROMPT

from .blackboard import Blackboard
from .config import Provider, Settings
from .llm_clients import LLMClientProtocol
from .schemas import Artifact, PoCCharter, ReviewIssue, ReviewLLM, ReviewResult

MIN_CONTENT_CHARS = 100
BUDGET_OVERRUN_RATIO = 1.3
COST_METRIC_KEYS = ("est_proto_cost_krw", "proto_cost_krw", "예상_시제품_비용", "예상시제품비용", "시제품_비용")
_MAX_REVIEW_CHARS = 30000


def _to_number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.replace(",", "").strip()
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(억|천만|백만|만)?\s*원?", text)
        if not m:
            return None
        num = float(m.group(1))
        mult = {"억": 1e8, "천만": 1e7, "백만": 1e6, "만": 1e4}.get(m.group(2) or "", 1)
        return num * mult
    return None


def rule_check(artifact: Artifact, content: str, charter: PoCCharter) -> list[ReviewIssue]:
    """1단계 0토큰 규칙 검증."""
    issues: list[ReviewIssue] = []
    card = artifact.summary
    if not card.headline.strip():
        issues.append(ReviewIssue(severity="critical", category="schema",
                                  description="SummaryCard.headline 이 비어 있음",
                                  fix_instruction="summary.headline 에 한 문장 결론을 작성하라."))
    if len(card.key_findings) == 0:
        issues.append(ReviewIssue(severity="critical", category="schema",
                                  description="SummaryCard.key_findings 가 0개",
                                  fix_instruction="summary.key_findings 에 핵심 발견을 1~5개 작성하라."))
    if len(content.strip()) < MIN_CONTENT_CHARS:
        issues.append(ReviewIssue(severity="critical", category="schema",
                                  description=f"원문 보고서가 {MIN_CONTENT_CHARS}자 미만",
                                  fix_instruction="report_markdown 에 근거와 상세 내용을 충분히 작성하라."))

    budget = charter.proto_budget_krw
    if budget:
        for key in COST_METRIC_KEYS:
            if key in card.key_metrics:
                cost = _to_number(card.key_metrics[key])
                if cost is not None and cost > budget * BUDGET_OVERRUN_RATIO:
                    issues.append(ReviewIssue(
                        severity="major", category="over_engineering",
                        description=f"예상 시제품 비용 {cost:,.0f}원이 예산 {budget:,}원의 30% 이상 초과",
                        fix_instruction=f"시제품 구성을 축소하거나 상용 모듈로 대체해 비용을 {budget:,}원 수준으로 낮춰라.",
                    ))
                break
    return issues


def has_blocking(issues: list[ReviewIssue]) -> bool:
    return any(i.severity in ("critical", "major") for i in issues)


class Reviewer:
    def __init__(self, settings: Settings, llm: LLMClientProtocol, blackboard: Blackboard):
        self.settings = settings
        self.llm = llm
        self.bb = blackboard
        # v0.4: 승인된 팀 경험 규칙 주입. v0.62: 산출물 작성 에이전트 직군(agent_id) 기준 domain + general
        self.rules_fn: Optional[Callable[[str], str]] = None

    def system_prompt(self, agent_id: str = "") -> str:
        if self.rules_fn is None:
            return REVIEWER_PROMPT
        try:
            return REVIEWER_PROMPT + self.rules_fn(agent_id)
        except Exception:  # noqa: BLE001
            return REVIEWER_PROMPT

    def reviewer_provider(self, author_provider: str) -> Provider:
        """교차 모델 선택. 선호 리뷰어 키가 없으면 작성자와 다른 사용 가능한 제공사, 그래도 없으면 동일 제공사."""
        preferred: Provider = "claude" if author_provider == "openai" else "openai"
        healthy = getattr(self.llm, "is_healthy", lambda p: True)
        # 크레딧 부족 등으로 잠시 제외된 제공사는 뒤로 미룬다
        available = sorted(self.settings.available_providers(), key=lambda p: not healthy(p))
        if preferred in available and healthy(preferred):
            return preferred
        for p in available:
            if p != author_provider:
                return p
        return self.settings.resolve_provider(preferred)

    def _finalize(self, result: ReviewResult) -> ReviewResult:
        if result.decision == "REJECT" and result.retry_count >= self.settings.max_review_retries:
            result.decision = "ESCALATE"
        return result

    async def review(
        self, artifact: Artifact, charter: PoCCharter, *, require_llm: bool, retry_count: int = 0
    ) -> tuple[ReviewResult, dict[str, Any]]:
        content = self.bb.read_content(artifact)

        # 1단계: 0토큰 규칙 검증
        issues = rule_check(artifact, content, charter)
        if has_blocking(issues):
            return self._finalize(ReviewResult(
                target_artifact_id=artifact.artifact_id, reviewer_model="python:rules",
                decision="REJECT", issues=issues, retry_count=retry_count,
            )), {}
        if not require_llm:
            return ReviewResult(
                target_artifact_id=artifact.artifact_id, reviewer_model="python:rules",
                decision="PASS", issues=issues, retry_count=retry_count,
            ), {}

        # 2단계: 교차 모델 LLM 리뷰
        provider = self.reviewer_provider(artifact.author_provider)
        model = self.settings.model_for(provider, reviewer=True)
        # v0.62.1: 다른 에이전트의 검증된 요약도 함께 줘서 산출물 간 사실관계·예산 불일치를 잡게 한다
        others = ""
        try:
            summaries = {t: c for t, c in self.bb.get_verified_summaries(artifact.project_id).items()
                         if t != artifact.artifact_type}
            if summaries:
                others = "<other_verified_summaries>\n" + "\n".join(
                    f"- {t}: {c.headline} | 지표: {c.key_metrics}" for t, c in summaries.items()) + \
                    "\n</other_verified_summaries>\n\n"
        except Exception:  # noqa: BLE001
            others = ""
        user_prompt = (
            "<poc_charter>\n" + charter.model_dump_json(indent=1) + "\n</poc_charter>\n\n" + others +
            f"<artifact id=\"{artifact.artifact_id}\" type=\"{artifact.artifact_type}\" author=\"{artifact.author.name}\">\n"
            f"<summary>{artifact.summary.model_dump_json()}</summary>\n"
            f"<report>\n{content[:_MAX_REVIEW_CHARS]}\n</report>\n</artifact>"
        )
        llm_review, usage = await self.llm.generate_structured(
            provider, model, self.system_prompt(artifact.author.id.removeprefix("agent_")), user_prompt, ReviewLLM,
            avoid=artifact.author_provider,
        )
        all_issues = issues + llm_review.issues
        decision = "REJECT" if (llm_review.decision == "REJECT" or has_blocking(all_issues)) else "PASS"
        return self._finalize(ReviewResult(
            target_artifact_id=artifact.artifact_id,
            reviewer_model=f"{usage.get('provider', provider)}:{usage.get('model', model)}",
            decision=decision,
            issues=all_issues,
            advisory_notes=llm_review.advisory_notes,
            retry_count=retry_count,
        )), usage
