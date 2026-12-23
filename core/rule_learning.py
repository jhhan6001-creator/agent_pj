"""v0.62 학습 루프: 리뷰 반려 · 사람 교정 피드백 → 팀 경험 규칙 자동 제안 (명세서 v0.62 5.1).

트리거 2가지
1. 리뷰어가 severity major/critical 이슈로 반려(REJECT/ESCALATE) 했을 때 (schema 형식 오류는 제외)
2. 사람(팀장·팀원)이 Slack 스레드나 [✏️ 수정 요청] 으로 AI 산출물에 명시적 수정·지적을 남겼을 때

흐름: 경량 LLM(기본 VISION_MODEL = Gemini Flash 계열)으로 '다른 과제에도 쓸 수 있는 일반화 규칙 1문장 + domain' 추출
→ Telemetry.propose_rule(): 같은 domain 에 비슷한 규칙이 있으면 evidence_count += 1, 없으면 status=proposed 로 등록
→ 관리자 화면 승격 대기함에 노출 → 팀장이 승인하면 [팀 누적 경험 규칙] 으로 프롬프트에 주입.

학습 실패는 본 작업을 절대 막지 않는다 (예외는 로그만 남김).
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

from .change_log import by_ai, derived
from .config import Settings
from .llm_clients import LLMClientProtocol
from .schemas import RuleCandidateLLM
from .telemetry import RULE_DOMAINS, Telemetry

log = logging.getLogger("rdax.rules")

LEARN_SEVERITIES = ("major", "critical")
SKIP_CATEGORIES = ("schema",)  # 출력 형식 오류는 팀 규칙이 아니다

# Slack 스레드 메시지가 '교정 피드백'인지 가늠하는 단서 (질문·잡담은 제외)
CORRECTION_CUES = re.compile(
    r"(틀렸|틀린|잘못|오류|수정해|고쳐|다시 (해|작성|써)|아니라|아닌데|빠졌|누락|반영 안|기준이 아니|"
    r"하면 안 ?돼|하지 ?마|금지|주의해|확인해 ?봐|부정확|과장|근거 없|출처 없|wrong|incorrect|fix)",
    re.IGNORECASE)

AGENT_DOMAIN = {"hw_eng": "hw", "fw_eng": "fw", "me_eng": "me"}

RULE_PROMPT = """\
너는 뷰티디바이스 선행연구팀의 '팀 경험 규칙' 큐레이터다.
아래 피드백(리뷰어 반려 사유 또는 사람의 교정 지시)을 읽고, 다른 과제에도 그대로 재사용할 수 있는
일반화 규칙을 명령형 한국어 한 문장으로 만든다.
- 특정 과제명·파일명·사람 이름·날짜는 빼고, 수치 기준·절차·금지사항처럼 재사용 가능한 핵심만 남긴다.
- 이 과제에만 해당하는 지적(오탈자, 특정 문단 위치 등)이면 reusable=false 로 답한다.
- domain: general(공통) | hw(회로·전원) | fw(펌웨어) | me(기구·열) | regulatory(규제·안전)
"""


def looks_like_correction(text: str) -> bool:
    t = (text or "").strip()
    return len(t) >= 8 and bool(CORRECTION_CUES.search(t))


class RuleLearner:
    def __init__(self, settings: Settings, llm: LLMClientProtocol, telemetry: Telemetry):
        self.settings = settings
        self.llm = llm
        self.telemetry = telemetry

    def _model(self) -> tuple[Any, str]:
        """경량 모델: Vision 용 Flash 계열을 재사용 (키가 없으면 다른 제공사 기본 모델)."""
        return self.settings.resolve_vision()

    async def extract(self, feedback: str, *, agent_id: str = "", context: str = "") -> tuple[Optional[RuleCandidateLLM], dict[str, Any]]:
        provider, model = self._model()
        hint = AGENT_DOMAIN.get(agent_id, "")
        prompt = (f"<feedback>\n{feedback.strip()[:2000]}\n</feedback>\n"
                  + (f"<agent>{agent_id} (추정 domain: {hint})</agent>\n" if agent_id else "")
                  + (f"<context>\n{context.strip()[:800]}\n</context>" if context else ""))
        try:
            from .llm_clients import system_scope

            with system_scope():  # v0.8: 시스템 작업 → 팀 공용 키 · 경량 모델
                cand, usage = await self.llm.generate_structured(provider, model, RULE_PROMPT, prompt, RuleCandidateLLM)
        except Exception as exc:  # noqa: BLE001
            log.warning("규칙 추출 실패: %s", exc)
            return None, {}
        if cand.domain not in RULE_DOMAINS:
            cand.domain = "general"
        return cand, usage

    async def propose(self, feedback: str, *, project_id: str = "", run_id: str = "", agent_id: str = "",
                      context: str = "") -> Optional[dict[str, Any]]:
        if not (feedback or "").strip():
            return None
        cand, _usage = await self.extract(feedback, agent_id=agent_id, context=context)
        if cand is None or not cand.reusable or not cand.rule_text.strip():
            return None
        try:
            with by_ai(), derived("AI 학습 제안"):
                rule = self.telemetry.propose_rule(cand.domain, cand.rule_text, project_id, run_id)
        except Exception:  # noqa: BLE001
            log.warning("규칙 등록 실패", exc_info=True)
            return None
        log.info("경험 규칙 %s: [%s] %s (근거 %s회)", "제안" if rule.get("created") else "근거 누적",
                 rule["domain"], rule["rule_text"], rule.get("evidence_count", 1))
        return rule

    async def from_review(self, issues: list[Any], *, project_id: str, run_id: str = "",
                          agent_id: str = "") -> Optional[dict[str, Any]]:
        """리뷰 반려 이슈 중 major/critical (schema 제외) 만 모아 규칙 1건을 제안한다."""
        picked = []
        for i in issues:
            d = i.model_dump() if hasattr(i, "model_dump") else dict(i)
            if d.get("severity") in LEARN_SEVERITIES and d.get("category") not in SKIP_CATEGORIES:
                picked.append(d)
        if not picked:
            return None
        feedback = "\n".join(f"- [{d.get('severity')}/{d.get('category')}] {d.get('description', '')} "
                             f"→ {d.get('fix_instruction', '')}" for d in picked[:3])
        return await self.propose(feedback, project_id=project_id, run_id=run_id, agent_id=agent_id,
                                  context="리뷰어 반려 사유")

    async def from_human(self, text: str, *, project_id: str, run_id: str = "", agent_id: str = "",
                         force: bool = False) -> Optional[dict[str, Any]]:
        """사람 교정 피드백. force=False 면 교정 단서가 있는 메시지만 학습한다."""
        if not force and not looks_like_correction(text):
            return None
        return await self.propose(text, project_id=project_id, run_id=run_id, agent_id=agent_id,
                                  context="사람(팀장·팀원)의 교정 피드백")
