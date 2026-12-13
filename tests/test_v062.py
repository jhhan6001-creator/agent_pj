"""v0.62: JSON Envelope · is_test 격리 · 실행 추적 · 학습 루프 · 시드 지식."""
from __future__ import annotations

import asyncio
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.blackboard import Blackboard, is_test_project, is_test_source
from core.config import Settings
from core.db_utils import blackboard_db_name, qdrant_dir_name
from core.db_v62_migration import SCHEMA_VERSION, check, migrate
from core.engine import Engine
from core.llm_clients import MockLLMClient
from core.mcp_client import MCPGateway
from core.mcp_response import EnvelopeError, err_response, ok_list, unwrap_items
from core.rule_learning import RuleLearner, looks_like_correction
from core.schemas import Actor, IncomingEvent
from core.telemetry import Telemetry, rule_similarity

from .conftest import make_engine
from .test_v04 import _event

REAL = "C0CPYTC12TV"


@pytest.fixture(autouse=True)
def _prod_env(monkeypatch):
    """기본은 운영 환경으로 (테스트 환경 분기는 개별 테스트에서 켠다). 끝나면 원래 값으로 되돌린다."""
    monkeypatch.setenv("RD_AX_ENV", "")
    monkeypatch.delenv("RD_AX_ENV")


# ------------------------------------------------------------------ 패치 1: Envelope
def test_envelope_helpers():
    assert ok_list([]) == {"ok": True, "count": 0, "items": [], "filters": {}, "message": "No matching records found"}
    assert ok_list([1, 2], {"a": 1})["message"] == "Success"
    err = err_response("RAG_UNAVAILABLE", "down")
    assert err["ok"] is False and err["items"] == [] and err["error_code"] == "RAG_UNAVAILABLE"
    assert unwrap_items(ok_list([{"x": 1}])) == [{"x": 1}]
    assert unwrap_items("") == [] and unwrap_items([3]) == [3]
    with pytest.raises(EnvelopeError):
        unwrap_items(err)


async def test_empty_search_returns_explicit_envelope(settings):
    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        res = await gw.call("rag", "search_knowledge", {"query": "없는 내용", "project_id": "p1"})
        assert res["ok"] is True and res["count"] == 0 and res["items"] == []
        assert res["filters"]["include_test"] is False and res["message"] == "No matching records found"
        assert await gw.search_knowledge("없는 내용", "p1") == []
        rules = await gw.call("blackboard", "list_learned_rules", {"status": "approved"})
        assert rules == {**rules, "ok": True, "count": 0, "items": []}
        bad = await gw.call("rag", "inspect_document_chunks", {"doc_id": "nope"})
        assert bad["ok"] is False and bad["error_code"] and bad["items"] == []
        web = await gw.call("web", "search_patents", {"query": "x"})
        assert web["ok"] is True and isinstance(web["items"], list)
    finally:
        await gw.close()


# ------------------------------------------------------------------ 패치 2: is_test 격리
def test_is_test_detection(monkeypatch):
    assert is_test_project("v03_test") and is_test_project("pc_mock") and is_test_project("rf-demo-1")
    assert not is_test_project(REAL) and not is_test_project("C0TESTDEMO12")  # 실제 채널 ID 형식이면 실과제
    assert not is_test_project("poc_rf_lifting")
    assert is_test_source("rf-demo.pdf") and is_test_source("a.md", "pc_mock") and not is_test_source("spec.md", REAL)
    monkeypatch.setenv("RD_AX_ENV", "test")
    assert is_test_project(REAL) and blackboard_db_name() == "test_blackboard.db" and qdrant_dir_name() == "qdrant_test"
    s = Settings(data_dir=Path("/tmp/x"))
    assert s.db_path.name == "test_blackboard.db" and s.qdrant_path.name == "qdrant_test"


def test_mock_flag_implies_test_env(monkeypatch, tmp_path):
    from core.config import load_settings

    s = load_settings(tmp_path / "none.env", mock=True)
    assert s.db_path.name == "test_blackboard.db"


def _old_db(path: Path) -> None:
    """v0.61 상태의 DB (user_version 6) + 사용자 PC 와 같은 과제들."""
    from core.db_v6_migration import migrate as migrate_v6
    from core.schemas import ProjectBlackboard
    from core.telemetry import _SCHEMA as TEL

    migrate_v6(path, backup=False)
    conn = sqlite3.connect(str(path))
    conn.executescript(TEL)
    for pid in (REAL, "v03_test", "pc_mock"):
        conn.execute("INSERT INTO projects(project_id, data_json, updated_at) VALUES (?, ?, ?)",
                     (pid, ProjectBlackboard(project_id=pid, project_name=pid).model_dump_json(), "2026-12-01T00:00:00"))
    conn.execute("INSERT INTO pipeline_runs(run_id, project_id, thread_id, intent, plan_json, status, started_at, "
                 "finished_at) VALUES ('run_old', ?, '1733.1', 'RF 리프팅 PoC 제안', '{}', 'gate', "
                 "'2026-12-08T01:00:00', '2026-12-08T01:10:00')", (REAL,))
    conn.execute("INSERT INTO pipeline_runs(run_id, project_id, thread_id, intent, plan_json, status, started_at) "
                 "VALUES ('run_t', 'pc_mock', 'cli', 'mock', '{}', 'running', '2026-12-08T02:00:00')")
    conn.execute("INSERT INTO execution_events(run_id, project_id, agent_id, status, created_at) "
                 "VALUES ('run_t', 'pc_mock', 'researcher', 'running', '2026-12-08T02:00:01')")
    for src, pid in (("rf-demo.pdf", "demo_proj"), ("IEC60601.pdf", "GLOBAL")):
        conn.execute("INSERT INTO rag_catalog(doc_id, tier, category, project_id, domain, source_file, updated_at) "
                     "VALUES (?, 'project', 'other', ?, 'general', ?, '2026-12-01')", (f"d_{src}", pid, src))
    conn.execute("INSERT INTO learned_rules(rule_id, domain, rule_text, status, created_at) "
                 "VALUES ('r1', 'hw', '옛 규칙', 'pending', '2026-12-01')")
    conn.commit()
    conn.close()


def test_migration_backfill_and_backup(tmp_path):
    db = tmp_path / "data" / "blackboard.db"
    _old_db(db)
    res = migrate(db)
    assert res["changed"] and res["from_version"] == 6 and Path(res["backup"]).exists()
    assert "projects.latest_run_id" in res["added_columns"] and "learned_rules.evidence_count" in res["added_columns"]
    b = res["backfill"]
    assert b["test_projects"] == 2 and b["test_rag_docs"] == 1 and b["test_events"] == 1 and b["rules_renamed"] == 1
    info = check(db)
    assert info["version"] == SCHEMA_VERSION and not info["missing_columns"]
    rows = {p["project_id"]: p for p in info["projects"]}
    assert rows[REAL]["is_test"] == 0 and rows["v03_test"]["is_test"] == 1 and rows["pc_mock"]["is_test"] == 1
    assert rows[REAL]["latest_run_id"] == "run_old" and rows[REAL]["latest_run_status"] == "waiting_approval"
    assert rows["pc_mock"]["latest_run_status"] == "interrupted"
    assert migrate(db)["changed"] is False  # 두 번째는 아무것도 안 함
    conn = sqlite3.connect(str(db))
    assert conn.execute("SELECT status FROM pipeline_runs WHERE run_id='run_t'").fetchone()[0] == "interrupted"
    assert conn.execute("SELECT status FROM learned_rules").fetchone()[0] == "proposed"
    conn.close()


async def test_list_active_projects_excludes_test_dod(settings):
    """DoD 2: 기본 조회에서 v03_test · pc_mock 제외, C0CPYTC12TV 만 + latest_* 채워짐."""
    settings.ensure_dirs()
    _old_db(settings.db_path)
    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        env = await gw.call("blackboard", "list_active_projects", {})
        assert env["ok"] and env["filters"] == {"include_test": False}
        ids = [p["project_id"] for p in env["items"]]
        assert ids == [REAL]
        p = env["items"][0]
        assert p["latest_run_id"] == "run_old" and p["latest_intent"] == "RF 리프팅 PoC 제안"
        assert p["latest_run_status"] == "waiting_approval" and p["is_test"] is False
        both = await gw.call("blackboard", "list_active_projects", {"include_test": True})
        assert {p["project_id"] for p in both["items"]} == {REAL, "v03_test", "pc_mock"}
    finally:
        await gw.close()


async def test_rag_search_excludes_test_docs(settings, tmp_path):
    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        demo = tmp_path / "rf-demo.md"
        demo.write_text("# 데모\n\nRF 전극 온도 데모 측정값", encoding="utf-8")
        real = tmp_path / "rf_spec.md"
        real.write_text("# 사양\n\nRF 전극 온도 실측 사양", encoding="utf-8")
        r1 = await gw.ingest_document(str(demo), "project", REAL)
        await gw.ingest_document(str(real), "project", REAL)
        assert r1["is_test"] is True
        hits = await gw.search_knowledge("RF 전극 온도", REAL)
        assert hits and all(h["source_file"] != "rf-demo.md" for h in hits)
        with_test = await gw.search_knowledge("RF 전극 온도", REAL, include_test=True)
        assert any(h["source_file"] == "rf-demo.md" for h in with_test)
        docs = (await gw.call("rag", "list_rag_documents", {}))["items"]
        assert [d["source_file"] for d in docs] == ["rf_spec.md"]
        stats = await gw.call("rag", "get_rag_category_stats", {})
        assert stats["total"]["docs"] == 1 and stats["hidden_test_docs"] == 1
        flags = await gw.call("rag", "apply_test_flags", {})
        assert flags["documents"] == 2 and flags["marked_test"] == 1
    finally:
        await gw.close()


def test_api_projects_hide_tests_by_default(settings):
    from core.versions import CURRENT
    engine = make_engine(settings)
    for pid in (REAL, "v03_test"):
        engine.bb.get_project(pid)
    client = TestClient(create_app(engine))
    assert [p["project_id"] for p in client.get("/api/projects").json()] == [REAL]
    assert client.get("/api/projects").json()[0]["release"] == CURRENT.model_dump()
    assert len(client.get("/api/projects?include_test=true").json()) == 2
    assert client.get("/health").json()["env"] == "prod"


# ------------------------------------------------------------------ 패치 3: 실행 추적
async def test_latest_run_tracking_gate(settings):
    engine = make_engine(settings)
    res = await engine.handle_event(_event(REAL))
    assert res.kind == "gate"
    latest = engine.bb.get_latest_run(REAL)
    assert latest["latest_run_id"] == res.run_id and latest["latest_run_status"] == "waiting_approval"
    assert latest["latest_intent"] and latest["latest_run_updated_at"]
    await engine.close()


async def test_latest_run_cancelled(settings):
    engine = Engine(settings, llm=MockLLMClient(delay=0.2))
    task = asyncio.create_task(engine.handle_event(_event(REAL)))
    for _ in range(100):
        await asyncio.sleep(0.05)
        if engine.active_run(REAL):
            break
    assert engine.bb.get_latest_run(REAL)["latest_run_status"] in ("running", "reviewing")
    engine.cancel(REAL)
    res = await task
    assert res.kind == "cancelled"
    assert engine.bb.get_latest_run(REAL)["latest_run_status"] == "cancelled"
    await engine.close()


def test_stale_run_recovery(settings):
    settings.ensure_dirs()
    bb = Blackboard(settings.db_path, settings.workspace_dir)
    bb.get_project(REAL)
    bb.update_project_latest_run(REAL, "run_z", "중단된 실행", "reviewing")
    bb.close()
    engine = make_engine(settings)  # 기동 시 복구
    latest = engine.bb.get_latest_run(REAL)
    assert latest["latest_run_status"] == "interrupted" and latest["latest_intent"] == "중단된 실행"
    with pytest.raises(ValueError):
        engine.bb.update_project_latest_run(REAL, "r", None, "weird")


# ------------------------------------------------------------------ 패치 4: 학습 루프
def test_propose_rule_dedupes_and_orders(tmp_path):
    t = Telemetry(tmp_path / "bb.db")
    a = t.propose_rule("hw", "RF 전극 표면 온도는 43°C 이하로 유지한다", "p1")
    b = t.propose_rule("hw", "RF 전극 표면 온도는 43℃ 이하로 유지한다.", "p2")
    assert a["created"] and not b["created"] and b["rule_id"] == a["rule_id"] and b["evidence_count"] == 2
    c = t.propose_rule("fw", "RF 전극 표면 온도는 43°C 이하로 유지한다", "p1")  # 다른 domain 은 별개
    assert c["created"]
    assert rule_similarity("워치독 필수", "배터리 PCM 필수") < 0.82
    t.set_rule_status(a["rule_id"], "approved")
    t.add_rule("general", "수치에는 출처를 단다", status="approved")
    t.add_rule("me", "기구 규칙", status="approved")
    prompt = t.rules_prompt(["general", "regulatory", "hw"])
    assert "[팀 누적 경험 규칙]" in prompt and "근거 2회" in prompt and "기구 규칙" not in prompt
    assert prompt.index("43°C") < prompt.index("출처")  # evidence_count DESC
    assert [r["rule_id"] for r in t.list_rules("pending", "hw")] == []
    assert len(t.list_rules("proposed")) == 1


async def test_review_reject_proposes_rule_dod(settings):
    """DoD 3: 리뷰 반려 1회 시뮬레이션 → list_learned_rules(status=proposed) 에 1건 이상."""
    engine = make_engine(settings, reject_first=1)
    await engine.handle_event(_event(REAL))
    await engine.drain_background()
    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        env = await gw.call("blackboard", "list_learned_rules", {"status": "proposed"})
        assert env["ok"] and env["count"] >= 1
        assert any("출처" in r["rule_text"] for r in env["items"])
    finally:
        await gw.close()
    await engine.close()


async def test_human_correction_in_slack_thread_learns(settings):
    engine = make_engine(settings)
    ev = _event(REAL, thread="1733.000100")
    await engine.handle_event(ev)
    project = engine.bb.get_project(REAL)
    project.pending_human_gate = None  # 게이트 없이 스레드에서 지적하는 상황
    engine.bb.save_project(project)
    fix = IncomingEvent(event_id=f"e_{time.time_ns()}", project_id=REAL, thread_id="1733.000100", source="slack",
                        actor=Actor(id="u1", name="팀장", role="lead"),
                        message="온도 기준이 틀렸어. 연속 접촉은 43도 이하로 고쳐줘")
    await engine.handle_event(fix)
    await engine.drain_background()
    rules = engine.telemetry.list_rules("proposed")
    assert any("43도" in r["rule_text"] for r in rules)
    await engine.close()


async def test_rule_learner_filters():
    assert looks_like_correction("이 수치 틀렸어요, 고쳐주세요") and not looks_like_correction("감사합니다!")

    class _T:
        def __init__(self):
            self.calls = []

        def propose_rule(self, *a):
            self.calls.append(a)
            return {"rule_id": "r", "domain": a[0], "rule_text": a[1], "created": True}

    t = _T()
    learner = RuleLearner(Settings(mock_llm=True), MockLLMClient(), t)  # type: ignore[arg-type]
    assert await learner.from_review([{"severity": "minor", "category": "grounding", "description": "x"}],
                                     project_id="p") is None
    assert await learner.from_review([{"severity": "major", "category": "schema", "description": "x"}],
                                     project_id="p") is None
    assert await learner.from_review([{"severity": "critical", "category": "safety_physics",
                                       "description": "온도 인터락 없음", "fix_instruction": "NTC 이중화"}],
                                     project_id="p") is not None
    assert len(t.calls) == 1


# ------------------------------------------------------------------ 시드 지식
async def test_seed_knowledge_dod(settings):
    """DoD 4: 시드 적재 후 '표피 온도 안전 기준' 검색 → tier=domain 시드 문서."""
    from scripts.seed_knowledge import seed

    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        res = await seed(settings, gateway=gw, echo=lambda *_: None)
        assert len(res["ingested"]) == 2 and not res["failed"]
        again = await seed(settings, gateway=gw, echo=lambda *_: None)
        assert len(again["skipped"]) == 2  # SHA-256 로 건너뜀
        hits = await gw.search_knowledge("표피 온도 안전 기준", "any_project")
        assert hits and hits[0]["tier"] == "domain" and hits[0]["source_file"] == "seed_skin_thermal_safety.md"
        assert any(h["tier"] == "company" for h in await gw.search_knowledge("미용기기 의료기기 경계 효능 표방", "p"))
        assert (settings.workspace_dir / "_company_kb" / "seed_k_fda_beauty_boundary.md").exists()
    finally:
        await gw.close()


def test_legacy_project_keeps_unknown_release(blackboard):
    from core.schemas import ProjectBlackboard

    legacy = ProjectBlackboard.model_validate_json('{"project_id":"old","project_name":"Legacy"}')
    blackboard.save_project(legacy)
    assert blackboard.get_project("old").release is None
