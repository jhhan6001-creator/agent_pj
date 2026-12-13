"""v1.0 Core Engine 정교화 종합 테스트.

검증 범위
- 역질문 게이트 (tier_clarify): 모호한 요청에 불필요한 에이전트 실행 없이 날카로운 역질문 반환
- Targeted Context Pack: 상위 산출물의 표·계산·토폴로지 원문이 하위 엔지니어 프롬프트에 직접 전달됨
- 선임 엔지니어 청사진 프롬프트 (HW 배터리/토폴로지/발진+증폭, ME FPCB/소재/예상도) 및 RA 잔소리 금지
- 공학 전문 리뷰어 (예산 30% 초과 비차단 + 직군별 도메인 루브릭 + 최신 기술 검색 참조)
- 2-Tier 모델 티어링 (탐색=개인 구독, 공학 리뷰/최종 PPT/컨셉 예상도=system_api_scope AX 고성능 API)
- Nano Banana Pro (gemini-3-pro-image) 컨셉 예상도 이미지 자동 생성 및 보고서 삽입
- 부분 수정 (Surgical Revision): 특정 직군/특정 슬라이드만 정밀 패치 + <previous_artifact> 주입
- 용어 정리 (정식 프로젝트 등록 · 기술 제안 · 프로젝트 개요 4요소 · 버전 1.0.0)
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from adapters.slack_app import PROMOTE_WORDS
from adapters.slack_spark import SPARK
from agents.prompts import AGENT_PROMPTS, COMMON_RULES, DOMAIN_RUBRICS, REVIEWER_PROMPT, ROUTER_PROMPT
from agents.registry import _extract_technical_excerpt, agent_actor
from core.api_server import VERSION, create_app
from core.intake_brief import brief_markdown
from core.llm_clients import MockLLMClient, current_requester, requester_scope
from core.reviewer import Reviewer, rule_check
from core.router import decision_to_plan
from core.schemas import (
    Actor, AgentOutputLLM, Artifact, IncomingEvent, NamedValue, PoCCharter, RouterDecisionLLM, SummaryCard,
    SummaryCardLLM,
)

from .conftest import make_engine

ROOT = Path(__file__).resolve().parent.parent


def _event(message: str, project: str = "p10", thread: str = "t10") -> IncomingEvent:
    return IncomingEvent(
        event_id=f"e_{abs(hash(message))}", project_id=project, thread_id=thread, source="cli",
        actor=Actor(id="lead_01", name="팀장", role="lead"), message=message,
    )


# ------------------------------------------------------------------ 1. 역질문 게이트
def test_router_decision_tier_clarify_formats_questions():
    plan = decision_to_plan(RouterDecisionLLM(
        tier="tier_clarify",
        intent_summary="핵심 공학 전제 확인 필요",
        clarification_questions=["목표 RF 출력과 1회 시술 시간은?", "배터리 구동이 필수인가요?"],
    ), "눈가 기기 해볼까")
    assert plan.tier == "tier_clarify"
    assert len(plan.clarification_questions) == 2
    assert "1. 목표 RF 출력" in (plan.direct_answer or "")
    assert plan.subtasks == []


async def test_engine_tier_clarify_skips_heavy_agents(settings):
    engine = make_engine(settings)
    res = await engine.handle_event(_event("애매한 아이디어인데 눈가 RF 기기 만들어볼까?"))
    assert res.kind == "clarify"
    assert res.plan is not None and res.plan.tier == "tier_clarify"
    assert len(res.plan.clarification_questions) >= 2
    assert "1." in res.message
    assert engine.bb.list_artifacts("p10") == []


# ------------------------------------------------------------------ 2. 청사진 프롬프트 & Targeted Context Pack
def test_v10_prompts_enforce_blueprint_and_ban_ra_nagging():
    assert "RA식 원론" in COMMON_RULES and "구현 청사진" in COMMON_RULES
    assert "배터리" in AGENT_PROMPTS["hw_eng"] and "전력 토폴로지" in AGENT_PROMPTS["hw_eng"]
    assert "발진회로" in AGENT_PROMPTS["hw_eng"] and "증폭" in AGENT_PROMPTS["hw_eng"]
    assert "FPCB" in AGENT_PROMPTS["me_eng"] and "gemini-3-pro-image" in AGENT_PROMPTS["me_eng"]
    assert "tier_clarify" in ROUTER_PROMPT
    assert "구현 가능" in REVIEWER_PROMPT and "예산" in REVIEWER_PROMPT
    assert {"hw_eng", "me_eng", "fw_eng", "ppt_builder"} <= set(DOMAIN_RUBRICS)


def test_targeted_context_pack_preserves_tables_and_numbers(settings):
    engine = make_engine(settings)
    bb = engine.bb
    bb.get_project("p_ctx", "RF 핸드헬드")
    aid = bb.new_artifact_id("p_ctx", "research", 1)
    long_content = (
        "# 리서치 개요\n" + ("서론 배경 설명입니다. " * 180) + "\n\n"
        "## 핵심 파라미터 비교표\n"
        "| 항목 | 수치 | 출처 |\n|---|---|---|\n| RF 주파수 | 1.0 MHz | PMID:12345 |\n| 피크 전력 | 15 W | 데이터시트 |\n\n"
        "## 계산 검증 (Python)\n| 항목 | 계산식 | 결과 | 단위 |\n|---|---|---|---|\n| peak_current | `15 / 3.7` | 4.05 | A |\n"
    )
    art = Artifact(
        artifact_id=aid, project_id="p_ctx", artifact_type="research", version=1,
        author=agent_actor("researcher"), author_model="gemini:mock", status="verified",
        summary=SummaryCard(headline="1MHz 15W RF 가능", key_findings=["요약1"]),
        content_path=str(bb.artifacts_dir("p_ctx") / f"{aid}.md"),
    )
    bb.save_artifact(art, content=long_content)

    excerpt = _extract_technical_excerpt(long_content, "hw_eng", limit=1200)
    assert "1.0 MHz" in excerpt and "peak_current" in excerpt

    prompt = engine.runner.build_user_prompt(
        bb.get_project("p_ctx"), "HW 토폴로지 설계", [art], target_agent_id="hw_eng",
    )
    assert "<upstream_technical_context>" in prompt
    assert "1.0 MHz" in prompt and "4.05" in prompt


# ------------------------------------------------------------------ 3. 공학 전문 리뷰어 & 2-Tier 모델 전략
async def test_principal_tech_reviewer_budget_nonblocking_and_latest_tech_search(settings, blackboard):
    recorded_prompts: list[tuple[str, str, bool]] = []

    class RecordingLLM(MockLLMClient):
        async def generate_structured(self, provider, model, system_prompt, user_prompt, response_schema, avoid=None):
            req = current_requester()
            recorded_prompts.append((system_prompt, user_prompt, bool(req and req.system)))
            return await super().generate_structured(provider, model, system_prompt, user_prompt, response_schema, avoid=avoid)

    llm = RecordingLLM()
    reviewer = Reviewer(settings, llm, blackboard)

    async def fake_search(q: str) -> list[dict[str, Any]]:
        return [{"title": "GaN Class-E RF Driver 2026", "url": "https://example.org/gan", "content": "92% efficiency at 1MHz"}]

    reviewer.search_fn = fake_search
    aid = blackboard.new_artifact_id("p_rev", "hw", 1)
    art = Artifact(
        artifact_id=aid, project_id="p_rev", artifact_type="hw", version=1,
        author=agent_actor("hw_eng"), author_model="claude:mock", status="draft",
        summary=SummaryCard(
            headline="2S Li-ion + Class-E 1MHz 증폭 청사진",
            key_findings=["배터리 4A 피크 감당 가능"],
            key_metrics={"est_proto_cost_krw": 25_000_000},  # 예산(10M) 초과해도 v1.0 기본은 공학 리뷰 진행
        ),
        content_path=str(blackboard.artifacts_dir("p_rev") / f"{aid}.md"),
    )
    blackboard.save_artifact(art, content="전력 토폴로지 및 발진/증폭 청사진 본문 " * 20)

    # rule_check 직접 호출 시 enforce_budget=False 동작 확인
    nonblocking = rule_check(art, "x" * 200, PoCCharter(proto_budget_krw=10_000_000), enforce_budget=False)
    assert len(nonblocking) == 1 and nonblocking[0].severity == "minor"

    with requester_scope(email="kim@example.com"):
        res, _usage = await reviewer.review(art, PoCCharter(proto_budget_krw=10_000_000), require_llm=True)

    assert res.decision == "PASS"
    assert len(recorded_prompts) == 1
    sys_p, user_p, used_system_api = recorded_prompts[0]
    assert "HW 공학 전문 검증 체크리스트" in sys_p
    assert "<latest_tech_reference>" in user_p and "GaN Class-E RF Driver 2026" in user_p
    assert used_system_api is True  # 2-Tier 전략: 공학 리뷰어는 AX 시스템 고성능 API 사용


async def test_two_tier_routing_personal_for_explore_system_api_for_ppt(settings):
    scopes: list[tuple[str, bool]] = []

    class ScopeLLM(MockLLMClient):
        async def generate_structured(self, provider, model, system_prompt, user_prompt, response_schema, avoid=None):
            req = current_requester()
            scopes.append((response_schema.__name__, bool(req and req.system)))
            return await super().generate_structured(provider, model, system_prompt, user_prompt, response_schema, avoid=avoid)

    engine = make_engine(settings)
    engine.llm = ScopeLLM()
    engine.router.llm = engine.llm
    engine.reviewer.llm = engine.llm
    engine.runner.llm = engine.llm

    with requester_scope(email="kim@example.com"):
        gate_res = await engine.handle_event(_event("RF PoC 제안서 작성해줘", project="p_tier"))
        assert gate_res.kind == "gate"
        final_res = await engine.resume("p_tier", "approve")
        assert final_res.kind == "completed"

    router_scopes = [is_sys for name, is_sys in scopes if name == "RouterDecisionLLM"]
    agent_scopes = [is_sys for name, is_sys in scopes if name == "AgentOutputLLM"]
    review_scopes = [is_sys for name, is_sys in scopes if name == "ReviewLLM"]
    ppt_scopes = [is_sys for name, is_sys in scopes if name == "PPTAgentOutputLLM"]

    assert router_scopes and all(s is False for s in router_scopes)  # 탐색/라우팅 = 개인 구독
    assert agent_scopes and all(s is False for s in agent_scopes)    # 구현 초안 = 개인 구독
    assert review_scopes and all(s is True for s in review_scopes)   # 공학 리뷰 = AX 고성능 API
    assert ppt_scopes and all(s is True for s in ppt_scopes)         # 최종 PPT = AX 고성능 API


# ------------------------------------------------------------------ 4. Nano Banana Pro 컨셉 예상도
async def test_me_eng_generates_concept_image_via_nano_banana_pro(settings):
    class ConceptLLM(MockLLMClient):
        async def generate_structured(self, provider, model, system_prompt, user_prompt, response_schema, avoid=None):
            out, usage = await super().generate_structured(provider, model, system_prompt, user_prompt, response_schema, avoid=avoid)
            if isinstance(out, AgentOutputLLM) and "[AGENT:me_eng]" in system_prompt:
                out.visual_concept_prompt = "Exploded technical concept diagram of a handheld flexible LSR beauty device with FPCB"
            return out, usage

    engine = make_engine(settings)
    engine.llm = ConceptLLM()
    engine.runner.llm = engine.llm
    project = engine.bb.get_project("p_img", "플렉서블 FPCB 핸드헬드")

    art, usage = await engine.runner.run("me_eng", project, "FPCB에 맞는 플렉서블 실리콘 기구 제안해줘")
    img_path = Path(art.summary.key_metrics["concept_image_path"])
    assert img_path.is_file() and img_path.suffix == ".png"
    assert usage.get("image_model") == settings.image_model == "gemini-3-pro-image"
    content = engine.bb.read_content(art)
    assert "컨셉 예상도" in content and img_path.name in content


# ------------------------------------------------------------------ 5. 부분 수정 (Surgical Revision)
async def test_surgical_revision_updates_only_targeted_discipline(settings):
    engine = make_engine(settings)
    res = await engine.handle_event(_event("RF 디바이스 PoC 제안 부탁해", project="p_surg"))
    assert res.kind == "gate" and res.gate["kind"] == "ppt_approval"
    from core.versions import CURRENT
    assert engine.bb.get_project("p_surg").release == CURRENT
    assert all(a.release == CURRENT for a in engine.bb.list_artifacts("p_surg"))
    before = {a.artifact_type: a.version for a in engine.bb.list_artifacts("p_surg")}
    assert before["hw"] == 1 and before["me"] == 1 and before["research"] == 1

    # HW 회로 토폴로지만 수정 요청 → 전체 재라우팅 없이 HW만 v2 생성!
    revised = await engine.resume("p_surg", "revise", feedback="HW 회로 토폴로지를 Half-Bridge 방식으로 수정해줘")
    assert revised.kind == "gate" and revised.gate["kind"] == "ppt_approval"
    after_versions: dict[str, list[int]] = {}
    for a in engine.bb.list_artifacts("p_surg"):
        after_versions.setdefault(a.artifact_type, []).append(a.version)
    assert after_versions["hw"] == [1, 2]
    assert after_versions["me"] == [1]
    assert after_versions["research"] == [1]
    assert after_versions["fw"] == [1]


async def test_revise_ppt_slide_endpoint(settings):
    engine = make_engine(settings)
    await engine.handle_event(_event("RF PoC 제안", project="p_pptrev"))
    await engine.resume("p_pptrev", "approve")
    with TestClient(create_app(engine)) as client:
        r = client.post("/api/projects/p_pptrev/ppt/revise", json={"feedback": "4번 슬라이드 비교표에 A사 모델 추가해줘"})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["ok"] is True and data["artifacts"]
    ppts = [a for a in engine.bb.list_artifacts("p_pptrev") if a.artifact_type == "ppt"]
    assert len(ppts) == 2


# ------------------------------------------------------------------ 6. 용어·개요·버전 정렬
def test_v10_terminology_brief_and_version():
    assert PROMOTE_WORDS.search("정식 프로젝트 등록")
    assert PROMOTE_WORDS.search("정식 과제 발의")  # 하위 호환
    assert SPARK.match("기술 제안 RF 1MHz")
    assert SPARK.match("구현안 제안 FPCB")
    md = brief_markdown({
        "title": "플렉서블 RF 기기",
        "necessity": "눈가 곡면 밀착 필요",
        "background": "기존 경질 전극 한계",
        "purpose": "42℃ 균일 가열 검증",
        "final_deliverable": "Benchtop + 컨셉 예상도 + 임원 보고 PPT",
    })
    assert "목적: 42℃ 균일 가열 검증" in md
    assert "최종 산출물: Benchtop + 컨셉 예상도 + 임원 보고 PPT" in md
    from core.versions import PLATFORM
    assert VERSION == PLATFORM
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == VERSION
    assert (ROOT / "docs" / "v1_0_PC_확인_가이드.md").is_file()
