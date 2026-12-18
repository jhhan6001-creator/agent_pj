"""Core PR 5: 토큰 예산 패커 · 실행 캐시(U01) · 2-Strike · token_source · 고정 벤치마크 6건.

모든 입력은 합성 예시다 (실제 데이터시트·사내 자료 아님)."""
from __future__ import annotations

import math

import pytest

from core.benchmark_harness import CORE_BENCH_CASES, CORE_BENCH_SEEDS, run_core_benchmark, run_core_case, wilcoxon_signed_rank
from core.context_packer import (
    ContextItem, ExecutionCache, TokenCounter, TwoStrikeBreaker, acl_scope_for, hamming, pack_context, signature_from_exception,
    signature_from_review, simhash64,
)
from core.llm_clients import LLMClient, MockLLMClient, _usage, requester_scope, with_estimated_tokens
from core.schemas import ReviewIssue
from core.telemetry import Telemetry
from tests.conftest import make_engine

HEUR = TokenCounter(force_heuristic=True)


def _item(iid: str, text: str, **kw) -> ContextItem:
    return ContextItem(item_id=iid, text=text, citation=iid, **kw)


# ------------------------------------------------------------------ 1. 2계층 패커
def test_stratum0_never_cut_and_split_plan_when_over_70pct():
    s0 = [_item(f"lock{i}", "잠금값 " + "가" * 60, kind="baseline_lock", stratum=0) for i in range(4)]
    s1 = [_item("ev", "근거 " + "나" * 30, rel=1.0)]
    pack = pack_context(s0 + s1, budget_tokens=150, counter=HEUR)
    assert all(f"lock{i}" in pack.selected_ids for i in range(4))          # 예산을 넘어도 자르지 않음
    assert all(it.text.endswith("가" * 60) for it in pack.selected if it.stratum == 0)
    assert pack.split_required and pack.stratum0_tokens > 0.7 * 150
    cap = int(150 * 0.7)
    for group in pack.split_plan:                                          # 각 묶음은 70% 이하, 항목은 통째로
        assert sum(HEUR.count(next(i.text for i in s0 if i.item_id == g)) for g in group) <= cap
    assert sorted(g for grp in pack.split_plan for g in grp) == sorted(i.item_id for i in s0)
    assert "ev" in pack.dropped                                            # Stratum 1 은 남은 예산 없음


def test_water_filling_density_order_and_lost_in_the_middle_placement():
    items = [
        _item("req", "요구사항 계약: 출력 5 V", kind="requirement", stratum=0),
        _item("conf", "CONFLICTS_WITH: A 와 B 동시 사용 금지", kind="conflict", stratum=0),
        _item("big", "큰 근거 " + "다" * 300, rel=1.0),                        # 들어가지 않음 → 건너뜀
        _item("hi", "핵심 근거 표 1.0 MHz", rel=1.0, dag_hop=0),
        _item("far", "먼 근거 " + "라" * 20, rel=1.0, dag_hop=3),
        _item("lo", "약한 근거 " + "마" * 20, rel=0.2, dag_hop=0),
    ]
    pack = pack_context(items, budget_tokens=120, counter=HEUR)
    assert "big" in pack.dropped and {"hi", "far", "lo"} <= set(pack.selected_ids)
    assert math.isclose(items[4].utility, math.exp(-0.45 * 3))
    order = [i.item_id for i in pack.ordered()]
    assert order[0] == "req" and order[-1] == "conf"                       # 핵심 제약 맨 앞, 충돌 규칙 맨 끝
    mid = order[1:-1]
    assert mid.index("hi") < mid.index("far")                              # 유용도 높은 근거가 앞


def test_simhash_dedup_merges_citation_and_superseded_revision():
    base = "충전 사양서: 종지 전압 4.20 V, 종지 전류 0.05 C, 0~45 °C 범위에서만 충전 허용, 과충전 보호 4.25 V."
    twin = base.replace(", ", ",  ") + " "                                  # 재업로드(공백만 다름)
    assert hamming(simhash64(base), simhash64(twin)) <= 8
    items = [_item("a", base, rel=1.0), _item("b", twin, rel=0.9),
             _item("revB", base.replace("4.20", "4.35"), rel=0.9, w_auth=0.3, superseded_by="a")]
    pack = pack_context(items, budget_tokens=500, counter=HEUR)
    assert pack.selected_ids == ["a"]
    assert "b" in pack.citations_for("a") and any("revB" in c for c in pack.citations_for("a"))


# ------------------------------------------------------------------ 2. 레지스트리 연결 (고정 글자 절단 제거)
def test_registry_prompt_no_fixed_8000_cut_and_budget_note(settings):
    engine = make_engine(settings)
    bb = engine.bb
    project = bb.get_project("p5", "패커 시험")
    prev = "\n\n".join(f"단락 {i}: " + "이전 산출물 본문 " * 40 for i in range(40))
    assert len(prev) > 8000
    full = engine.runner.build_packed_prompt(project, "2장만 고쳐라", [], previous_content=prev)
    assert "단락 39:" in full.prompt and "<previous_artifact>" in full.prompt   # 8000자에서 잘리지 않음
    settings.context_budget_tokens = 2500
    small = engine.runner.build_packed_prompt(project, "2장만 고쳐라", [], previous_content=prev)
    assert small.pack.dropped and "토큰 예산으로" in small.prompt
    assert "<poc_charter>" in small.prompt                                     # Stratum 0 유지
    assert small.prompt.rstrip().endswith("</instruction>")


def test_registry_conflict_ontology_placed_right_before_instruction(settings):
    engine = make_engine(settings)
    project = engine.bb.get_project("p5c", "충돌 배치")
    engine.runner.memory_fn = lambda pid, q: (
        "<project_memory>\n합의: 3.3 V 계통\n</project_memory>",
        "<engineering_ontology>\nCHG_STAT CONFLICTS_WITH CHG_PRESENT\n</engineering_ontology>")
    prompt = engine.runner.build_user_prompt(project, "충전 시험 설계", [], knowledge=[
        {"source_file": "spec.pdf", "page_no": 3, "tier": "project", "score": 0.8, "text": "충전 상태 핀 정의"}])
    i_ont = prompt.index("<engineering_ontology>")
    assert i_ont > prompt.index("<knowledge>") and i_ont > prompt.index("<project_memory>")
    assert prompt.index("<instruction>") > i_ont


# ------------------------------------------------------------------ 3. U01 실행 캐시
async def test_u01_same_evidence_same_conditions_cache_hit_zero_llm_calls(settings):
    engine = make_engine(settings)
    llm: MockLLMClient = engine.llm  # type: ignore[assignment]
    project = engine.bb.get_project("p_u01", "캐시 시험")
    art1, u1 = await engine.runner.run("planner", project, "3.3 V LDO 전원부 설계", [])
    calls = len(llm.calls)
    assert u1["cache_hit"] is False and calls >= 1
    art2, u2 = await engine.runner.run("planner", project, "  3.3 V LDO 전원부 설계 ", [])
    assert len(llm.calls) == calls                                              # 추가 LLM 호출 0회
    assert u2["cache_hit"] is True and u2["input_tokens"] == 0 and u2["output_tokens"] == 0
    assert art2.summary.headline == art1.summary.headline
    assert art2.summary.open_risks == art1.summary.open_risks                    # 미결 위험도 그대로 (새 질문 0)

    # 조건이 바뀌면 다시 생성
    await engine.runner.run("planner", project, "3.3 V LDO 전원부 설계", [], fix_instructions=["효율 표 추가"])
    assert len(llm.calls) == calls + 1
    # 다른 팀원의 개인 범위는 팀 캐시·타인 캐시를 공유하지 않는다
    with requester_scope("b@example.com"):
        _, u3 = await engine.runner.run("planner", project, "3.3 V LDO 전원부 설계", [])
    assert u3["cache_hit"] is False and len(llm.calls) == calls + 2


async def test_u01_input_change_is_a_miss_then_hit(settings):
    """요청 의도가 바뀌면 미스, 공백·대소문자만 다른 동일 의도 재요청은 적중."""
    engine = make_engine(settings)
    project = engine.bb.get_project("p_u01b", "입력 변경")
    _, a = await engine.runner.run("planner", project, "전원부 설계 계획", [])
    _, b = await engine.runner.run("planner", project, "통신부 설계 계획", [])
    n = len(engine.llm.calls)  # type: ignore[attr-defined]
    _, c = await engine.runner.run("planner", project, "  통신부   설계 계획 ", [])
    assert a["cache_hit"] is False and b["cache_hit"] is False and c["cache_hit"] is True
    assert len(engine.llm.calls) == n  # type: ignore[attr-defined]


def test_execution_cache_acl_scope_isolation(tmp_path):
    cache = ExecutionCache(tmp_path / "c.db")
    cache.put("k1", acl_scope_for("a@example.com"), '{"x": 1}')
    assert cache.get("k1", acl_scope_for("b@example.com")) is None
    assert cache.get("k1", acl_scope_for("a@example.com"))["hits"] == 1
    assert acl_scope_for("", system=True) == "team"
    cache.close()


async def test_execution_cache_can_be_disabled(settings):
    settings.execution_cache = False
    engine = make_engine(settings)
    project = engine.bb.get_project("p_nc", "캐시 끔")
    await engine.runner.run("hw_eng", project, "전원부", [])
    n = len(engine.llm.calls)  # type: ignore[attr-defined]
    _, u = await engine.runner.run("hw_eng", project, "전원부", [])
    assert len(engine.llm.calls) == n + 1 and u["cache_hit"] is False  # type: ignore[attr-defined]


# ------------------------------------------------------------------ 4. token_source
def test_token_source_actual_unavailable_estimated():
    assert _usage("claude", "m", 10, 5)["token_source"] == "actual"
    assert _usage("claude", "m", None, None)["token_source"] == "unavailable"
    est = with_estimated_tokens({"provider": "connect", "input_tokens": 0, "output_tokens": 0}, "프롬프트 " * 20, "답변")
    assert est["token_source"] == "estimated" and est["input_tokens"] == 0
    assert est["estimated_input_tokens"] > 0 and est["estimated_output_tokens"] > 0
    real = with_estimated_tokens({"input_tokens": 7, "output_tokens": 3, "token_source": "actual"}, "x", "y")
    assert real["token_source"] == "actual" and "estimated_input_tokens" not in real


async def test_connect_path_records_estimated_tokens_not_zero(settings):
    client = LLMClient(settings)

    async def fake_connect(email, prompt, team_ok=False):
        return "연결 PC 답변 본문", "codex-pc"

    client.connect_run = fake_connect
    with requester_scope("a@example.com"):
        text, usage = await client.generate_text("claude", "m", "시스템", "사용자 질문 " * 10)
    assert text == "연결 PC 답변 본문"
    assert usage["token_source"] == "estimated" and usage["input_tokens"] == 0
    assert usage["estimated_input_tokens"] > 0 and usage["estimated_output_tokens"] > 0


def test_telemetry_token_source_summary_separates_estimates(tmp_path):
    t = Telemetry(tmp_path / "t.db")
    t.record_event({"project_id": "p", "agent_id": "hw_eng", "status": "reviewing", "provider": "claude",
                    "model": "claude-opus-5-5", "input_tokens": 1000, "output_tokens": 200,
                    "data": {"token_source": "actual"}})
    t.record_event({"project_id": "p", "agent_id": "hw_eng", "status": "reviewing", "provider": "connect",
                    "model": "codex-pc", "data": {"token_source": "estimated", "estimated_input_tokens": 900,
                                                   "estimated_output_tokens": 150}})
    t.record_event({"project_id": "p", "agent_id": "hw_eng", "status": "reviewing", "provider": "claude",
                    "model": "claude-opus-5-5", "data": {"token_source": "actual", "cache_hit": True}})
    s = t.token_source_summary()
    assert s["actual"]["calls"] == 1 and s["actual"]["input_tokens"] == 1000 and s["actual"]["cost_usd"] > 0
    assert s["estimated"]["input_tokens"] == 900 and s["estimated"]["cost_usd"] == 0
    assert s["cache_hit"]["calls"] == 1 and s["cache_hit"]["input_tokens"] == 0
    t.close()


# ------------------------------------------------------------------ 5. 2-Strike
def test_two_strike_breaker_signatures():
    b = TwoStrikeBreaker()
    sig = ("BuildError", "main.c", "gpio_init", 4)
    assert b.record(sig) is False and b.record(sig) is True and b.tripped == sig
    b.reset()
    assert b.record(sig) is False and b.record(("BuildError", "main.c", "gpio_init", 5)) is False

    def boom():
        raise ValueError("x")

    with pytest.raises(ValueError) as e1:
        boom()
    with pytest.raises(ValueError) as e2:
        boom()
    assert signature_from_exception(e1.value) == signature_from_exception(e2.value)
    issue = ReviewIssue(severity="major", category="grounding", description="출처 없음", fix_instruction="출처를 달아라")
    other = ReviewIssue(severity="major", category="schema", description="형식", fix_instruction="표로 정리하라")
    assert signature_from_review("hw_eng", [issue]) == signature_from_review("hw_eng", [issue])
    assert signature_from_review("hw_eng", [issue]) != signature_from_review("hw_eng", [other])


async def test_two_strike_can_be_disabled_keeps_old_retry_count(settings):
    from tests.test_core import _event

    settings.two_strike_breaker = False
    engine = make_engine(settings, reject_first=3)
    result = await engine.handle_event(_event("RF 기전 기술 조사 해줘"))
    hw = [a for a in engine.bb.list_artifacts("p1") if a.artifact_type == "hw"]
    assert result.gate["kind"] == "escalation" and len(hw) == 3


# ------------------------------------------------------------------ 6. 고정 벤치마크 6건 × 3회
@pytest.mark.parametrize("case", CORE_BENCH_CASES, ids=[c["case_id"] for c in CORE_BENCH_CASES])
def test_core_benchmark_case_zero_tolerance_and_not_worse(case):
    for seed in CORE_BENCH_SEEDS:
        run = run_core_case(case, seed, HEUR)
        assert run["packer"]["safety_violations"] == 0, (seed, run["packer"])
        assert run["packer"]["f1"] >= run["legacy"]["f1"], (seed, run)
        assert run["packer"]["recall"] == 1.0, (seed, run["packer"])


def test_core_benchmark_aggregate_wilcoxon(tmp_path):
    rec = run_core_benchmark(out_dir=tmp_path, counter=HEUR)
    assert rec["zero_tolerance_gate"] == "PASS" and rec["packer"]["safety_violation_rate_pct"] == 0.0
    assert rec["packer"]["f1_median"] > rec["legacy"]["f1_median"]
    assert rec["wilcoxon_f1"]["p_value"] < 0.05 and rec["wilcoxon_f1"]["w_minus"] == 0
    assert len(rec["runs"]) == 18 and (tmp_path / rec["report_path"].split("/")[-1]).is_file()
    assert rec["token_source"] == "estimated" and rec["tokenizer"] == "heuristic"


def test_wilcoxon_exact_small_sample():
    assert wilcoxon_signed_rank([1, 2, 3, 4, 5])["p_value"] == pytest.approx(0.0625)
    assert wilcoxon_signed_rank([0, 0])["p_value"] == 1.0
    r = wilcoxon_signed_rank([1, -2, 3, -4, 5, 6])
    assert r["w_plus"] == 15 and r["w_minus"] == 6 and 0.3 < r["p_value"] < 0.7
