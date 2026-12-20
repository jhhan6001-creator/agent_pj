"""Engine 4.2.0 · 검색 융합(BM25 + RRF) · 제안 랭커 감쇠 · 즉시 실행 DAG 스케줄링.

합성 데이터만 쓴다. 실제 연구 본문 · 키 · 개인 파일은 쓰지 않는다. 실제 모델 호출 없음(모의 LLM · 가짜 단계).
"""
from __future__ import annotations

import asyncio
import json
import time
import tomllib
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import proactive_engine as pe
from core.copilot import Copilot, CopilotCtx
from core.engine import EngineResult, _TaskOutcome
from core.llm_clients import MockLLMClient
from core.proactive_engine import bayes_ucb, fatigue
from core.retrieval import bm25_scores, diverse_top, query_coverage, rrf_fuse, tokenize
from core.schemas import ProjectBlackboard, SubTask, TaskPlan
from mcp_servers.rag_server import RagService

from .conftest import make_engine

ROOT = Path(__file__).resolve().parent.parent
KIM = "kim@example.com"


@pytest.fixture
def engine(settings):
    e = make_engine(settings)
    e.bb.save_project(ProjectBlackboard(project_id="pA", project_name="방수 칫솔 기구 개선"))
    e.bb.save_project(ProjectBlackboard(project_id="pB", project_name="광센서 패치 시제품"))
    e.bb.save_project(ProjectBlackboard(project_id="pSecret", project_name="비공개 방수 신소재"))
    return e


def _iso(days_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


# ------------------------------------------------------------------ 0. 버전 경계
def test_versions_engine_420_only():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    # Engine 4.2.0 고정. Platform 은 이후 판본(4.3.0 등)이 올라갈 수 있으므로 하한만 확인한다
    assert tuple(map(int, v["engine"].split("."))) >= (4, 2, 0) and tuple(map(int, v["connect"].split("."))) >= (0, 10, 5)
    assert tuple(int(x) for x in v["platform"].split(".")) >= (4, 2, 0)
    # 패키지 판본은 Platform 기준을 따른다
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == v["platform"]
    assert json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))["version"] == v["platform"]


# ------------------------------------------------------------------ 1. 한국어 BM25 · RRF 기본 성질
def test_korean_bigram_tokens_survive_particles():
    assert "방수" in tokenize("방수의")
    assert {"칫솔", "vcsel"} <= set(tokenize("VCSEL 칫솔을"))
    # 조사가 붙어도 2-gram 이 겹치므로 점수가 0 이 아니다 (예전 부분 문자열 방식은 '칫솔을' 이 '칫솔' 에 안 맞았다)
    s = bm25_scores("칫솔을 방수로", ["방수 칫솔 기구 개선", "광센서 패치 시제품"])
    assert s[0] > 0 and s[1] == 0
    assert 0 < query_coverage("방수 칫솔", "칫솔 방수 시험") <= 1.0


def test_rrf_rewards_agreement_and_weights():
    fused = rrf_fuse([(["a", "b", "c"], 1.0), (["b", "a"], 1.0)])
    assert fused["a"] == pytest.approx(fused["b"]) and fused["a"] > fused["c"]
    weighted = rrf_fuse([(["x"], 1.3), (["y"], 1.0)])
    assert weighted["x"] > weighted["y"]


def test_diverse_top_keeps_count_and_spreads_documents():
    items = [("d1", 1), ("d1", 2), ("d1", 3), ("d2", 4), ("d3", 5)]
    top = diverse_top(items, 4, group=lambda x: x[0], per_group=2)
    assert len(top) == 4
    assert [x[0] for x in top].count("d1") == 2 and {"d2", "d3"} <= {x[0] for x in top}
    # 다른 문서가 모자라면 남는 자리는 원래 순서로 채운다 (결과 수 불변)
    assert len(diverse_top(items[:3], 3, group=lambda x: x[0])) == 3


# ------------------------------------------------------------------ 2. 지식창고 하이브리드 검색 · 확장 캐시
async def test_rag_hybrid_fields_and_expansion_cache(settings, tmp_path: Path):
    doc = tmp_path / "synthetic_notes.md"
    doc.write_text("# 합성 시험 노트\n\n방수 칫솔 하우징의 실링 구조와 IPX7 침수 시험 조건을 정리한 합성 문서입니다.\n\n"
                   + "광센서 패치의 접착층 두께와 무관한 문단입니다. " * 20, encoding="utf-8")
    calls: list[str] = []

    class ExpandLLM(MockLLMClient):
        async def generate_text(self, provider, model, system_prompt, user_prompt):
            calls.append(user_prompt)
            return "waterproof toothbrush sealing IPX7", {"input_tokens": 5, "output_tokens": 5}

    settings.mock_llm = False
    settings.rag_llm_assist = True
    settings.api_keys = {"claude": "test", "openai": "", "gemini": ""}
    rag = RagService(settings, llm=ExpandLLM())
    try:
        await rag.ingest_document(str(doc), tier="project", project_id="p_syn", domain="me", is_test=True)
        first = await rag.search_knowledge("방수 칫솔 실링", project_id="p_syn", include_test=True)
        second = await rag.search_knowledge("방수 칫솔 실링", project_id="p_syn", include_test=True)
        assert calls == ["방수 칫솔 실링"]  # 같은 질의의 확장은 1시간 동안 다시 부르지 않는다
        assert first and second
        hit = first[0]
        assert {"score", "vector_score", "lexical_score", "rrf_score"} <= set(hit)
        assert "실링" in hit["text"]
    finally:
        rag.close()


# ------------------------------------------------------------------ 3. 코파일럿 작업공간 검색
async def test_workspace_search_handles_particles_and_rbac(engine):
    cp = Copilot(engine)
    projects = [{"project_id": p, "project_name": n} for p, n in
                (("pA", "방수 칫솔 기구 개선"), ("pB", "광센서 패치 시제품"))]  # 비공개 과제는 목록에 없다
    ctx = CopilotCtx(email=KIM, role="member", projects=projects, can=lambda _k: False, visible=lambda p: p != "pSecret")
    res = await cp._tool_search_workspace(ctx, {"query": "방수칫솔을 찾아줘", "scope": "projects"}, "")
    assert res.ok and res.sources
    assert res.sources[0]["title"] == "방수 칫솔 기구 개선"
    assert all(s.get("link", {}).get("project_id") != "pSecret" for s in res.sources)
    assert res.summary.startswith("검색 결과 ")
    miss = await cp._tool_search_workspace(ctx, {"query": "zzqx", "scope": "projects"}, "")
    assert miss.summary == "'zzqx' 와 맞는 자료를 찾지 못했습니다." and miss.sources == []


# ------------------------------------------------------------------ 4. 제안 랭커: Bayes-UCB · 감쇠 · 피로
def test_bayes_ucb_explores_unknown_types_and_converges():
    assert bayes_ucb(0, 0, 0.0) == pytest.approx(0.5)
    fresh = bayes_ucb(0, 0, 0.5)
    assert fresh == pytest.approx(0.5 + 0.5 * (1 / 12) ** 0.5)
    seasoned = bayes_ucb(10, 10, 0.5)  # 평균은 같고 불확실성만 줄었다
    assert 0.5 < seasoned < fresh
    assert bayes_ucb(0, 8) < bayes_ucb(8, 0) <= 1.0


def test_explore_kappa_env(monkeypatch):
    monkeypatch.setenv("RDAX_PROACTIVE_EXPLORE", "abc")
    assert pe._explore_kappa() == 0.5
    monkeypatch.setenv("RDAX_PROACTIVE_EXPLORE", "9")
    assert pe._explore_kappa() == 2.0
    monkeypatch.setenv("RDAX_PROACTIVE_EXPLORE", "0")
    assert pe._explore_kappa() == 0.0


def test_fatigue_is_smooth_with_floor():
    assert [fatigue(n) for n in (0, 1, 2)] == [1.0, 1.0, 1.0]
    assert fatigue(3) == pytest.approx(0.55)  # 4.1.0 과 같은 첫 감쇠
    assert fatigue(4) == pytest.approx(0.55 * 0.85)
    assert fatigue(50) == pytest.approx(0.35)


def test_feedback_stats_decay_recent_reactions(engine):
    store = engine.proactive_store
    engine.work_profiles  # suggestion_feedback 표 생성
    rows = [("executed", 42.0), ("dismissed", 0.0)]
    with store._conn:
        for outcome, age in rows:
            store._conn.execute(
                "INSERT INTO suggestion_feedback(id, user_email, suggestion_key, suggestion_type, outcome, project_id, created_at) "
                "VALUES (?,?,?,?,?,?,?)", (uuid.uuid4().hex, KIM, "k1", "spec_review", outcome, "pA", _iso(age)))
    raw = store.feedback_counts(KIM)["spec_review"]
    assert raw == {"executed": 1, "dismissed": 1}
    dec = store.feedback_stats(KIM)["spec_review"]
    assert dec["executed"] == pytest.approx(0.25, rel=0.02)  # 42일 = 반감기 21일 × 2
    assert dec["dismissed"] == pytest.approx(1.0, rel=0.02)
    # 최근 무시가 오래된 실행보다 무겁다 → 반응률 추정이 0.5 아래로 내려간다
    assert bayes_ucb(dec["executed"], dec["dismissed"], 0.0) < 0.5


def test_markov_transitions_decay(engine):
    store = engine.proactive_store
    with store._conn:
        store._conn.execute(
            "INSERT INTO user_transition_matrix(email, from_state, to_action, count, last_at) VALUES (?,?,?,?,?)",
            (KIM, "project:files", "spec_review", 10, _iso(60)))
    assert store.record_transition(KIM, "project:files", "input_digest")
    assert store.record_transition(KIM, "project:files", "input_digest")
    probs = store.transition_probs(KIM, "project:files", ["spec_review", "input_digest"])
    # 60일 전 10회 → 2.5 (반감기 30일), 최근 2회 → 2.0
    assert probs["spec_review"] == pytest.approx((2.5 + 0.5) / (4.5 + 1.0), rel=0.02)
    # 오래된 행에 새 전이를 쌓으면 감쇠 후 +1
    assert store.record_transition(KIM, "project:files", "spec_review")
    row = store._one("SELECT count FROM user_transition_matrix WHERE email=? AND to_action='spec_review'", (KIM,))
    assert float(row["count"]) == pytest.approx(3.5, rel=0.02)


# ------------------------------------------------------------------ 5. 즉시 실행 DAG 스케줄링
def _plan(*subs: tuple[str, str, list[str]]) -> TaskPlan:
    return TaskPlan(tier="tier1_targeted", intent_summary="합성 계획",
                    subtasks=[SubTask(task_id=t, agent_id=a, instruction="합성", depends_on=d) for t, a, d in subs])


def _fake_runner(engine, durations: dict[str, float], log: list[tuple[str, str, float]], *,
                 status: dict[str, str] | None = None):
    status = status or {}

    async def run_task(project_id, task, completed, attachments, on_progress, *, run_id=""):
        log.append(("start", task.task_id, time.monotonic()))
        await asyncio.sleep(durations.get(task.task_id, 0.01))
        log.append(("end", task.task_id, time.monotonic()))
        st = status.get(task.task_id, "ok")
        if st == "error":
            return _TaskOutcome(task, "error", error="합성 실패")
        return _TaskOutcome(task, st, artifact=SimpleNamespace(artifact_id=f"art_{task.task_id}"))

    async def finalize(*_a, **_k):
        return [], [], []

    engine._run_task = run_task
    engine._finalize_playbook = finalize


def _at(log, kind, tid):
    return next(t for k, i, t in log if k == kind and i == tid)


async def _run(engine, plan, **kw):
    return await engine._run_plan_inner("run_syn", "pA", "th_syn", plan, {}, [], None, final_gate=False, **kw)


async def test_eager_scheduler_starts_successor_before_slow_sibling(engine, monkeypatch):
    monkeypatch.delenv("RDAX_ENGINE_SCHEDULER", raising=False)
    log: list = []
    _fake_runner(engine, {"A": 0.02, "B": 0.40, "C": 0.02}, log)
    res = await _run(engine, _plan(("A", "researcher", []), ("B", "strategist", []), ("C", "planner", ["A"])))
    assert res.kind == "completed"
    assert _at(log, "start", "C") < _at(log, "end", "B")  # C 는 B 를 기다리지 않는다
    assert _at(log, "start", "C") >= _at(log, "end", "A")  # 의존성은 지킨다


async def test_layered_env_restores_barrier(engine, monkeypatch):
    monkeypatch.setenv("RDAX_ENGINE_SCHEDULER", "layered")
    log: list = []
    _fake_runner(engine, {"A": 0.02, "B": 0.15, "C": 0.02}, log)
    res = await _run(engine, _plan(("A", "researcher", []), ("B", "strategist", []), ("C", "planner", ["A"])))
    assert res.kind == "completed"
    assert _at(log, "start", "C") >= _at(log, "end", "B")


async def test_error_stops_new_launches_but_saves_in_flight(engine, monkeypatch):
    monkeypatch.delenv("RDAX_ENGINE_SCHEDULER", raising=False)
    log: list = []
    _fake_runner(engine, {"A": 0.01, "B": 0.10, "C": 0.01}, log, status={"A": "error"})
    completed: dict[str, str] = {}
    plan = _plan(("A", "researcher", []), ("B", "strategist", []), ("C", "planner", ["B"]))
    res = await engine._run_plan_inner("run_syn", "pA", "th_syn", plan, completed, [], None, final_gate=False)
    assert res.kind == "error" and "실패" in res.message
    assert completed == {"B": "art_B"}  # 이미 돌던 B 는 끝까지 기다려 저장 → 재시도 시 건너뛴다
    assert not any(i == "C" for _k, i, _t in log)  # 멈춘 뒤 새 단계는 띄우지 않는다


async def test_cycle_detected(engine):
    _fake_runner(engine, {}, [])
    res = await _run(engine, _plan(("A", "researcher", ["B"]), ("B", "strategist", ["A"])))
    assert res.kind == "error" and res.message == "❌ 실행 계획에 순환 의존성이 있습니다."


async def test_budget_block_waits_in_flight_then_blocks(engine, monkeypatch):
    monkeypatch.delenv("RDAX_ENGINE_SCHEDULER", raising=False)
    log: list = []
    _fake_runner(engine, {"A": 0.01, "B": 0.10}, log)
    calls = {"n": 0}

    def budget(project_id, thread_id=""):
        calls["n"] += 1
        return None if calls["n"] == 1 else EngineResult("blocked", "한도 초과", project_id, thread_id)

    engine.budget_block = budget
    completed: dict[str, str] = {}
    plan = _plan(("A", "researcher", []), ("B", "strategist", []), ("C", "planner", ["A"]))
    res = await engine._run_plan_inner("run_syn", "pA", "th_syn", plan, completed, [], None, final_gate=False)
    assert res.kind == "blocked" and "재시도" in res.message and res.plan is plan
    assert completed == {"A": "art_A", "B": "art_B"}
    assert not any(i == "C" for _k, i, _t in log)


async def test_cancel_flag_cancels_in_flight(engine, monkeypatch):
    monkeypatch.delenv("RDAX_ENGINE_SCHEDULER", raising=False)
    log: list = []
    _fake_runner(engine, {"A": 0.01, "B": 5.0}, log)
    flag = asyncio.Event()
    engine.cancel_flags["run_syn"] = flag
    real_run = engine._run_task

    async def run_and_cancel(project_id, task, *a, **k):
        out = await real_run(project_id, task, *a, **k)
        if task.task_id == "A":
            flag.set()
        return out

    engine._run_task = run_and_cancel
    t0 = time.monotonic()
    with pytest.raises(asyncio.CancelledError):
        await _run(engine, _plan(("A", "researcher", []), ("B", "strategist", [])))
    assert time.monotonic() - t0 < 2.0  # B(5초)를 기다리지 않고 바로 취소
