"""Core 단위 테스트 (API 키 불필요, MockLLMClient 사용)."""
from __future__ import annotations

from pathlib import Path

import pytest

from adapters.slack_app import clean_text, gate_blocks
from agents.registry import agent_actor
from core.blackboard import safe_name
from core.config import Settings, load_settings
from core.reviewer import Reviewer, rule_check
from core.router import PLAYBOOKS, decision_to_plan, load_playbook
from core.schemas import (
    Actor, Artifact, CharterUpdateLLM, IncomingEvent, NamedValue, PoCCharter, RouterDecisionLLM,
    SummaryCard, SummaryCardLLM, TargetedTaskLLM,
)
from tests.conftest import make_engine


def _artifact(bb, project_id="p1", atype="research", status="draft", content="가" * 200, **card_kw):
    version = bb.next_version(project_id, atype)
    aid = bb.new_artifact_id(project_id, atype, version)
    card = SummaryCard(headline=card_kw.pop("headline", "결론"), key_findings=card_kw.pop("key_findings", ["a"]), **card_kw)
    art = Artifact(
        artifact_id=aid, project_id=project_id, artifact_type=atype, version=version,
        author=agent_actor("researcher"), author_model="gemini:gemini-x", status=status, summary=card,
        content_path=str(bb.artifacts_dir(project_id) / f"{aid}.md"),
    )
    return bb.save_artifact(art, content=content)


def _event(message: str, project="p1", thread="t1") -> IncomingEvent:
    return IncomingEvent(event_id=f"e_{abs(hash(message))}", project_id=project, thread_id=thread, source="cli",
                         actor=Actor(id="lead_01", name="팀장", role="lead"), message=message)


# ------------------------------------------------------------------ 스키마/설정
def test_summary_card_llm_conversion_clamps_and_coerces():
    card = SummaryCardLLM(
        headline=" h ", key_findings=[str(i) for i in range(8)],
        key_metrics=[NamedValue(name="est_proto_cost_krw", value="1,200,000"), NamedValue(name="memo", value="abc")],
    ).to_card()
    assert card.headline == "h"
    assert len(card.key_findings) == 5
    assert card.key_metrics == {"est_proto_cost_krw": 1200000, "memo": "abc"}


def test_charter_update_to_dict_skips_empty():
    d = CharterUpdateLLM(proto_budget_krw=20_000_000, success_kpis=[NamedValue(name="온도", value="42")]).to_dict()
    assert d == {"proto_budget_krw": 20_000_000, "success_kpis": {"온도": 42}}


def test_safe_name_is_windows_compatible():
    assert safe_name('a<b>:c"/d\\e|f?g*') == "a_b__c__d_e_f_g_"
    assert safe_name("  ") == "default"
    assert safe_name("데모 프로젝트") == "데모 프로젝트"


def test_load_settings_model_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_MODEL", "claude-custom")
    monkeypatch.setenv("AGENT_PROVIDER_RESEARCHER", "claude")
    s = load_settings(tmp_path / "none.env")
    assert s.models["claude"] == "claude-custom"
    assert s.models["openai"] == "gpt-5.5"
    assert s.agent_provider_overrides["researcher"] == "claude"


def test_provider_fallback_when_key_missing():
    s = Settings(api_keys={"claude": "k", "gemini": "", "openai": ""})
    assert s.resolve_provider("gemini") == "claude"
    assert s.resolve_provider("claude") == "claude"
    with pytest.raises(RuntimeError):
        Settings(api_keys={}).resolve_provider("claude")


# ------------------------------------------------------------------ 블랙보드
def test_verified_summaries_hide_draft_and_rejected(blackboard):
    _artifact(blackboard, status="draft", headline="draft")
    _artifact(blackboard, status="rejected", headline="rejected")
    assert blackboard.get_verified_summaries("p1") == {}
    a3 = _artifact(blackboard, headline="v3")
    blackboard.set_artifact_status(a3.artifact_id, "verified")
    a4 = _artifact(blackboard, headline="v4")
    blackboard.set_artifact_status(a4.artifact_id, "approved")
    summaries = blackboard.get_verified_summaries("p1")
    assert summaries["research"].headline == "v4"  # 최신 버전
    assert blackboard.get_project("p1").latest_artifacts["research"] == a4.artifact_id


def test_artifact_content_written_utf8(blackboard):
    art = _artifact(blackboard, content="한글 원문 ✅ " * 20)
    raw = Path(art.content_path).read_bytes()
    assert raw.decode("utf-8").startswith("한글 원문")
    assert art.artifact_id == "art_p1_research_v1"


# ------------------------------------------------------------------ 리뷰어
def test_rule_check_schema_violations(blackboard):
    art = _artifact(blackboard, headline="", key_findings=[], content="짧음")
    issues = rule_check(art, "짧음", PoCCharter())
    assert {i.severity for i in issues} == {"critical"}
    assert len(issues) == 3


def test_rule_check_budget_overrun(blackboard):
    art = _artifact(blackboard, key_metrics={"est_proto_cost_krw": 14_000_000})
    issues = rule_check(art, "x" * 200, PoCCharter(proto_budget_krw=10_000_000))
    assert len(issues) == 1 and issues[0].severity == "major"
    ok = _artifact(blackboard, key_metrics={"est_proto_cost_krw": "1200만원"})
    assert rule_check(ok, "x" * 200, PoCCharter(proto_budget_krw=10_000_000)) == []


def test_cross_model_reviewer_selection(settings, blackboard):
    r = Reviewer(settings, None, blackboard)  # type: ignore[arg-type]
    assert r.reviewer_provider("claude") == "openai"
    assert r.reviewer_provider("gemini") == "openai"
    assert r.reviewer_provider("openai") == "claude"
    only_claude = Settings(api_keys={"claude": "k"})
    assert Reviewer(only_claude, None, blackboard).reviewer_provider("claude") == "claude"  # type: ignore[arg-type]


# ------------------------------------------------------------------ 라우터
def test_playbook_structure():
    tasks = {t.task_id: t for t in load_playbook("pb_poc_proposal", "x")}
    assert tasks["t1_research"].depends_on == [] and tasks["t2_strategy"].depends_on == []
    assert set(tasks["t3_plan"].depends_on) == {"t1_research", "t2_strategy"}
    assert all(tasks[t].depends_on == ["t3_plan"] for t in ("t4_hw", "t5_fw", "t6_me"))
    assert set(PLAYBOOKS) == {"pb_poc_proposal", "pb_proto_plan", "pb_tech_dive", "pb_spec_tradeoff", "pb_deep_research"}


def test_decision_to_plan_tier1_and_downgrade():
    plan = decision_to_plan(RouterDecisionLLM(
        tier="tier1_targeted", intent_summary="x",
        targeted_tasks=[TargetedTaskLLM(agent_id="fw_eng", instruction="인터락 검토")]), "req")
    assert plan.tier == "tier1_targeted" and plan.subtasks[0].agent_id == "fw_eng"
    empty = decision_to_plan(RouterDecisionLLM(tier="tier1_targeted", intent_summary="x"), "req")
    assert empty.tier == "tier0_direct"


# ------------------------------------------------------------------ 엔진 E2E (모의 LLM)
async def test_engine_tier0_direct(settings):
    engine = make_engine(settings)
    result = await engine.handle_event(_event("안녕하세요"))
    assert result.kind == "direct" and "MOCK" in result.message


async def test_engine_poc_proposal_gate_then_ppt(settings):
    engine = make_engine(settings)
    progress: list[str] = []

    async def on_progress(msg: str) -> None:
        progress.append(msg)

    result = await engine.handle_event(_event("RF 디바이스 PoC 제안 부탁해. 예산 2000만원, 10주"), on_progress)
    assert result.kind == "gate" and result.gate["kind"] == "ppt_approval"
    assert any("Researcher + Strategist" in m and "병렬" in m for m in progress)
    project = engine.bb.get_project("p1")
    assert project.charter.proto_budget_krw == 20_000_000
    assert project.charter.target_demo_weeks == 10
    assert project.phase == "poc_proposal"
    assert len(result.artifacts) == 6 and all(a.status == "verified" for a in result.artifacts)

    final = await engine.resume("p1", "approve")
    assert final.kind == "completed"
    assert final.artifacts[0].artifact_type == "ppt"
    assert engine.bb.get_project("p1").pending_human_gate is None
    statuses = {a.artifact_type: a.status for a in engine.bb.list_artifacts("p1")}
    assert statuses["prd"] == "approved" and statuses["ppt"] == "verified"


async def test_engine_reject_retry_then_pass(settings):
    engine = make_engine(settings, reject_first=1)
    result = await engine.handle_event(_event("RF 기전 기술 조사 해줘"))
    assert result.kind == "completed"
    hw = [a for a in engine.bb.list_artifacts("p1") if a.artifact_type == "hw"]
    assert [a.status for a in hw] == ["rejected", "verified"]
    assert "반영한 수정 지시" in engine.bb.read_content(hw[-1])


async def test_engine_escalate_after_two_rejections_and_approve(settings):
    engine = make_engine(settings, reject_first=3)
    result = await engine.handle_event(_event("RF 기전 기술 조사 해줘"))
    assert result.kind == "gate" and result.gate["kind"] == "escalation"
    hw = [a for a in engine.bb.list_artifacts("p1") if a.artifact_type == "hw"]
    # Core PR 5: 같은 반려 사유가 연속 2회면 2-Strike 차단기가 3회차 재작성 없이 바로 팀장 판단을 요청한다
    assert len(hw) == 2 and all(a.status == "rejected" for a in hw)
    assert "2-Strike" in str(result.gate)

    final = await engine.resume("p1", "approve")
    assert final.kind == "completed"
    assert engine.bb.get_artifact(hw[-1].artifact_id).status == "approved"


async def test_engine_escalation_revise_with_feedback(settings):
    engine = make_engine(settings, reject_first=3)
    await engine.handle_event(_event("RF 기전 기술 조사 해줘"))
    ask = await engine.resume("p1", "revise")
    assert ask.kind == "info" and engine.bb.get_project("p1").pending_human_gate["awaiting_feedback"]
    # 다음 메시지가 피드백으로 처리됨
    final = await engine.handle_event(_event("상용 모듈만 쓰도록 바꿔줘"))
    assert final.kind == "completed"


async def test_engine_view_lists_paths(settings):
    engine = make_engine(settings)
    await engine.handle_event(_event("펌웨어 인터락 검토해줘"))
    view = await engine.resume("p1", "view")
    assert view.kind == "view" and "art_p1_fw_v1" in view.message


# ------------------------------------------------------------------ Slack 어댑터 (네트워크 없이)
async def test_slack_helpers(settings):
    assert clean_text("<@U123ABC> PoC 제안  ") == "PoC 제안"
    engine = make_engine(settings)
    result = await engine.handle_event(_event("RF PoC 제안"))
    blocks = gate_blocks(result)
    ids = [e["action_id"] for e in blocks[1]["elements"]]
    assert ids == ["gate_approve", "gate_revise", "gate_view"]
    assert len(blocks[0]["text"]["text"]) <= 3000
