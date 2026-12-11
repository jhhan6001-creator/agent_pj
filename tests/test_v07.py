"""v0.7: 마이그레이션 · 5대 트랙 · 탐색방 개요서 · 정식 발의 · Researcher 5-Subagent · 파이프라인 개선 · 모범 과제 · API."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from agents.researcher import sub_verifier
from agents.researcher.common import Source, norm_ref
from core.api_server import create_app
from core.ax_store import AXStore
from core.db_v07_migration import SCHEMA_VERSION, check, migrate
from core.engine import PROMOTE
from core.pipeline_improver import expand_query, load_synonyms, load_tuning
from core.router import load_playbook
from core.schemas import Actor, IncomingEvent
from core.schemas_v07 import ClaimLLM
from core.tracks import TRACKS, apply_track, get_track

from .conftest import make_engine

CHAN = "C0GANOSC01"  # 실제 Slack 채널 ID 형식 → 새 과제는 탐색방


def _ev(pid: str, msg: str, n: int = 1, thread: str = "1700000000.0001") -> IncomingEvent:
    return IncomingEvent(event_id=f"e{n}_{pid}", project_id=pid, thread_id=thread, source="slack",
                         actor=Actor(id="slack_U1", name="김팀장", role="lead"), message=msg)


# ------------------------------------------------------------------ 마이그레이션
def test_migration_from_v062_db_backs_up_and_keeps_projects_active(tmp_path):
    from core.db_v62_migration import migrate as migrate_v62

    db = tmp_path / "data" / "blackboard.db"
    migrate_v62(db)  # user_version 7
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO projects(project_id, data_json, updated_at) VALUES ('C0OLDPROJ1', "
                 "'{\"project_id\":\"C0OLDPROJ1\",\"project_name\":\"old\"}', '2026-12-01')")
    conn.commit()
    conn.close()
    res = migrate(db)
    assert res["changed"] and res["from_version"] == 7 and res["backup"] and Path(res["backup"]).exists()
    assert "projects.lifecycle_stage" in res["added_columns"]
    info = check(db)
    assert info["version"] == SCHEMA_VERSION == 8 and not info["missing_tables"] and not info["missing_columns"]
    assert info["projects"][0]["lifecycle_stage"] == "ACTIVE" and info["projects"][0]["track_type"] == "integrated_poc"
    again = migrate(db)
    assert not again["changed"] and again["backup"] is None


# ------------------------------------------------------------------ 트랙
def test_track_filters_playbook_and_rewires_dependencies():
    tasks = load_playbook("pb_poc_proposal", "GaN 발진회로")
    kept, removed = apply_track(tasks, "circuit_device")
    assert removed == ["me_eng"] and {t.agent_id for t in kept} == {"researcher", "strategist", "planner", "hw_eng", "fw_eng"}
    kept, removed = apply_track(load_playbook("pb_proto_plan", "x"), "material_me")
    ids = {t.task_id: t for t in kept}
    assert set(removed) == {"hw_eng", "fw_eng"} and set(ids) == {"t2_me", "t4_wbs"}
    assert ids["t4_wbs"].depends_on == ["t2_me"]  # t3_fw(제외) → t1_hw(제외) + t2_me 로 이어 붙임
    kept, removed = apply_track(load_playbook("pb_poc_proposal", "x"), "tech_patent_study")
    assert {t.agent_id for t in kept} == {"researcher", "strategist", "planner"}
    assert [s.label for s in get_track("tech_patent_study").stages][-1] == "결과 PPT"
    assert len(TRACKS) == 5 and get_track("nope").track_type == "integrated_poc"


# ------------------------------------------------------------------ 근거 검증
def test_verifier_grades_and_flags():
    pool = [Source("L1", "paper", "PMID:12345678", "RF review", "Dermis heated to 40-45°C remodels collagen"),
            Source("T1", "datasheet", "https://www.ti.com/lit/ds/x.pdf", "LMG3422 datasheet", "RDS(on) 70 mΩ",
                   "https://www.ti.com/lit/ds/x.pdf", True),
            Source("P1", "patent", "US1234567B2", "RF device", "electrode temperature feedback"),
            Source("M1", "web", "https://blog.example.com/a", "blog", "market grows 12%")]
    claims = [
        ("sub_literature", ClaimLLM(rq_topic="기전", claim_summary="진피 40-45°C 가열", quantitative_data="45 °C",
                                    source_type="paper", source_ref="pmid: 12345678")),
        ("sub_tech_part", ClaimLLM(rq_topic="소자", claim_summary="온저항 50 mΩ", quantitative_data="50 mΩ",
                                   source_type="datasheet", source_ref="https://www.ti.com/lit/ds/x.pdf")),
        ("sub_patent_reg", ClaimLLM(rq_topic="특허", claim_summary="온도 피드백 전극", source_type="patent",
                                    source_ref="US1234567B2")),
        ("sub_market_need", ClaimLLM(rq_topic="시장", claim_summary="12% 성장", quantitative_data="12%",
                                     source_type="web", source_ref="https://blog.example.com/a")),
        ("sub_literature", ClaimLLM(rq_topic="기전", claim_summary="환각 주장", source_type="paper",
                                    source_ref="DOI:10.9999/fake")),
    ]
    rows = sub_verifier.verify(claims, pool)
    g = {r["claim_summary"]: r for r in rows}
    assert g["진피 40-45°C 가열"]["evidence_grade"] == "A" and g["진피 40-45°C 가열"]["verified_by_sub_verifier"] == 1
    assert g["온저항 50 mΩ"]["evidence_grade"] == "B" and "50" in g["온저항 50 mΩ"]["verifier_note"]  # 수치 불일치 강등
    assert g["온도 피드백 전극"]["evidence_grade"] == "B"
    assert g["12% 성장"]["evidence_grade"] == "C"
    flagged = [r for r in rows if not r["verified_by_sub_verifier"]]
    assert len(flagged) == 1 and flagged[0]["claim_summary"].startswith(sub_verifier.FLAG)
    md = sub_verifier.matrix_markdown(rows, ["장기 안전성"])
    assert "Evidence Matrix" in md and "제외된 주장" in md and "추가 조사 필요" in md
    assert norm_ref("https://doi.org/10.1/ABC/") == norm_ref("doi:10.1/abc")


# ------------------------------------------------------------------ 탐색방 → 개요서 → 정식 발의 → 심층리서치
async def test_incubation_brief_then_promote_runs_deep_research(settings):
    settings.incubation_mode = True
    engine = make_engine(settings)
    try:
        res = await engine.handle_event(_ev(CHAN, "GaN FET 발진회로 설계 및 검증 PoC 제안서 만들어줘"))
        assert res.kind == "info" and res.next_actions == [PROMOTE] and "개요서" in res.message
        meta = engine.ax.project_meta(CHAN)
        assert meta["lifecycle_stage"] == "INCUBATING" and meta["track_type"] == "circuit_device"
        assert meta["brief"]["recommended_track"] == "circuit_device" and meta["brief"]["work_packages"]
        assert not engine.bb.list_artifacts(CHAN)  # 탐색방에서는 풀코스를 돌리지 않는다

        res = await engine.promote(CHAN, "", "1700000000.0001")
        meta = engine.ax.project_meta(CHAN)
        assert meta["lifecycle_stage"] == "ACTIVE" and meta["project_code"].startswith("EZ-")
        assert meta["project_code"].endswith("-01") and "정식 과제 발의 완료" in res.message
        research = [a for a in engine.bb.list_artifacts(CHAN) if a.artifact_type == "research"]
        assert research and "Evidence Matrix" in Path(research[-1].content_path).read_text(encoding="utf-8")
        evs = engine.ax.list_evidences(project_id=CHAN)
        assert any(e["verified_by_sub_verifier"] for e in evs) and any(not e["verified_by_sub_verifier"] for e in evs)
        subs = {e["sub_agent"] for e in evs}
        assert "sub_market_need" not in subs and {"sub_literature", "sub_patent_reg"} <= subs  # 회로 트랙: 시장조사 생략
        assert research[-1].summary.key_metrics.get("evidence_A", 0) >= 1

        # 정식 과제가 된 뒤 PoC 제안서 → 회로 트랙이라 기구(ME) 단계 없음
        res = await engine.handle_event(_ev(CHAN, "PoC 제안서 만들어줘", n=2))
        assert res.kind == "gate"
        assert "me" not in {a.artifact_type for a in engine.bb.list_artifacts(CHAN)}
    finally:
        await engine.close()


async def test_cli_projects_stay_active_even_with_incubation(settings):
    settings.incubation_mode = True
    engine = make_engine(settings)
    try:
        res = await engine.handle_event(_ev("cli_demo", "RF PoC 제안서 만들어줘", thread="cli_1"))
        assert res.kind == "gate" and engine.ax.lifecycle("cli_demo") == "ACTIVE"
    finally:
        await engine.close()


# ------------------------------------------------------------------ 파이프라인 개선
async def test_improver_buckets_and_approval_apply(settings):
    engine = make_engine(settings)
    try:
        engine.bb.get_project("p1")
        p1 = await engine.improver.from_human("관련 사내 문서가 있는데 RAG 검색이 못 찾았어. 다시 해", project_id="p1")
        p2 = await engine.improver.from_human("GaN 과제에 불필요한 기구 작업이 들어갔고 일정도 틀렸어", project_id="p1")
        p3 = await engine.improver.from_human("기생 인덕턴스 검토가 누락됐어. 수정해", project_id="p1")
        assert (p1["bucket"], p2["bucket"], p3["bucket"]) == ("RETRIEVAL", "PLANNING", "ENGINEERING")
        assert await engine.improver.from_human("고마워요", project_id="p1") is None  # 교정 아님
        assert engine.ax.proposal_counts()["RETRIEVAL"] == 1

        out = engine.improver.approve(p1["id"])
        assert out["applied"] and engine.ax.get_proposal(p1["id"])["status"] == "approved"
        assert "질화갈륨" in load_synonyms(settings)["GaN"]
        assert "질화갈륨" in expand_query("GaN FET 발진", load_synonyms(settings))
        engine.improver.approve(p2["id"])
        t = load_tuning(settings)
        assert t["schedule_factor"] and any(t["wbs_notes"].values())
        engine.improver.approve(p3["id"])
        assert any(r["status"] == "approved" and "MOCK 규칙" in r["rule_text"] for r in engine.telemetry.list_rules())
        k = engine.improver.kpis()
        assert k["approved_improvements"] >= 3 and set(k["pending"]) == {"RETRIEVAL", "RESEARCH", "PLANNING", "ENGINEERING"}
        p4 = await engine.improver.from_human("근거 출처가 블로그뿐이야. 논문으로 고쳐", project_id="p1")
        assert p4["bucket"] == "RESEARCH" and engine.improver.dismiss(p4["id"])["status"] == "dismissed"
    finally:
        await engine.close()


async def test_review_reject_creates_improvement(settings):
    engine = make_engine(settings, reject_first=1)
    try:
        await engine.handle_event(_ev("p2", "RF PoC 제안서 만들어줘", thread="cli_x"))
        await engine.drain_background()
        assert engine.ax.list_proposals(status="proposed")  # '수치 근거 출처가 없음' → RESEARCH
    finally:
        await engine.close()


async def test_golden_case_feeds_intake(settings):
    engine = make_engine(settings)
    try:
        engine.bb.get_project("gold1")
        engine.ax.save_brief("gold1", {"title": "GaN 발진회로 검증", "work_packages": [{"name": "보드 제작", "duration_weeks": 3}]})
        engine.ax.set_track("gold1", "circuit_device")
        g = engine.register_golden_case("gold1", "부품 수급 2주 여유")
        assert g["track_type"] == "circuit_device" and engine.ax.list_golden_cases("circuit_device")
        assert engine.ax.similar_golden_cases("GaN 발진회로 신규", "circuit_device")
        project = engine.bb.get_project("new1")
        engine.ax.save_brief("new1", {"title": "GaN 발진회로 2차", "recommended_track": "circuit_device"})
        prompt = engine.intake.build_prompt(project, message="GaN 발진회로")
        assert "<golden_cases>" in prompt and "부품 수급 2주 여유" in prompt
    finally:
        await engine.close()


def test_store_codes_and_name_cache(tmp_path):
    store = AXStore(tmp_path / "x.db")
    store._exec("INSERT INTO projects(project_id, data_json, updated_at) VALUES ('a', '{}', 'x')")
    store._exec("INSERT INTO projects(project_id, data_json, updated_at) VALUES ('b', '{}', 'x')")
    assert store.promote("a", "fw_algorithm")["project_code"].endswith("-01")
    assert store.promote("b", "bogus")["track_type"] == "integrated_poc"
    assert store.project_meta("b")["project_code"].endswith("-02")
    store.cache_name("C0123ABCD9", "channel", "#poc-gan-osc")
    assert store.names("channel") == {"C0123ABCD9": "#poc-gan-osc"}
    store.close()


# ------------------------------------------------------------------ API
def _wait_until(fn, timeout: float = 30):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("timeout")


def test_api_promote_evidence_and_improvements(settings):
    settings.incubation_mode = True
    settings.lead_emails = ("lead@example.com",)
    engine = make_engine(settings)
    app = create_app(engine)
    with TestClient(app) as client:
        assert len(client.get("/api/tracks").json()) == 5
        engine.bb.get_project(CHAN)
        engine.ax.save_brief(CHAN, {"title": "GaN FET 발진회로 설계 및 검증", "recommended_track": "circuit_device"})
        engine.ax.cache_name(CHAN, "channel", "#poc-gan-osc")
        p = next(x for x in client.get("/api/projects").json() if x["project_id"] == CHAN)
        assert p["lifecycle_stage"] == "INCUBATING" and p["project_name"] == "GaN FET 발진회로 설계 및 검증"
        assert p["channel_name"] == "#poc-gan-osc" and p["has_brief"]
        b = client.get(f"/api/projects/{CHAN}/brief").json()
        assert b["track"]["track_type"] == "integrated_poc" or b["brief"]["title"]
        assert client.post(f"/api/projects/{CHAN}/promote", json={"track_type": "bad"}).status_code == 400
        assert client.post(f"/api/projects/{CHAN}/promote", json={"track_type": "circuit_device"}).json()["status"] == "started"
        _wait_until(lambda: engine.ax.project_meta(CHAN)["project_code"] and not engine.is_busy(CHAN)
                    and engine.ax.list_evidences(project_id=CHAN))
        flow = client.get(f"/api/projects/{CHAN}/flow").json()
        assert [s["label"] for s in flow["stages"]] == ["개요·근거", "심층리서치", "회로·시뮬레이션", "보드·파형검증", "결과 PPT"]
        assert flow["track_type"] == "circuit_device"
        ev = client.get("/api/evidences", params={"project_id": CHAN}).json()
        assert ev["total"] >= 1 and ev["items"][0]["project_code"].startswith("EZ-")
        assert client.get("/api/evidences", params={"grade": "A"}).json()["summary"]["B"] == 0
        engine.ax.add_proposal(bucket="PLANNING", symptom="기구 작업 과다", action={"wbs_note": "기구 제외"},
                               project_id=CHAN)
        items = client.get("/api/admin/improvements").json()["items"]
        r = client.post(f"/api/admin/improvements/{items[0]['id']}/approve", json={}).json()
        assert r["applied"]
        assert client.get("/api/admin/improvements/kpis").json()["approved_improvements"] == 1
        assert client.post(f"/api/projects/{CHAN}/golden", json={"key_lessons": "x"}).json()["project_id"] == CHAN
        # 팀원은 파이프라인 개선 접근 불가
        assert client.get("/api/admin/improvements", headers={"X-Dev-Role": "member"}).status_code == 403


def test_promote_modal_blocks():
    from adapters.slack_app import modal_select, promote_modal

    view = promote_modal({"project_id": CHAN}, "circuit_device")
    sel = view["blocks"][1]["element"]
    assert len(sel["options"]) == 5 and sel["initial_option"]["value"] == "circuit_device"
    state = {"state": {"values": {"track": {"value": {"selected_option": {"value": "material_me"}}}}}}
    assert modal_select(state, "track") == "material_me"
