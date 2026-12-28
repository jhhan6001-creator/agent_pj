"""Platform 4.2.0 · 능동형 코파일럿 (L1 텔레메트리 · L2 4:3:2 결정론 랭커 · L3 개인 PC Connect 유휴 추론).

합성 데이터만 쓴다. 실제 연구 본문 · 키 · 개인 파일은 쓰지 않는다.
"""
from __future__ import annotations

import asyncio
import json
import time
import tomllib
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.proactive_engine import COOLDOWN_S, KST, PROMPT_MAX_CHARS, ProactiveEngine
from core.proactive_store import extract_keywords
from core.schemas import ProjectBlackboard
from core.versions import CONNECT

from .conftest import make_engine
from .test_v092 import KIM, KIM_H, LEE, LEE_H, TUNNEL

ROOT = Path(__file__).resolve().parent.parent
ME = "/api/me/connect"
PC = "/api/worker/connect"
INFO = {"hostname": "LAB-01", "version": CONNECT}
NOON = datetime(2026, 12, 16, 14, 0, tzinfo=KST)  # 수요일 피크 시간대 (리듬 고정)


# ------------------------------------------------------------------ 공통 준비
def seed(engine) -> None:
    for email, name in ((KIM, "김연구"), (LEE, "이연구")):
        engine.ops.upsert_user(email, display_name=name, role="member")
    engine.bb.save_project(ProjectBlackboard(project_id="pA", project_name="방수 칫솔 기구 개선"))
    engine.bb.save_project(ProjectBlackboard(project_id="pB", project_name="광센서 패치 시제품"))
    engine.bb.save_project(ProjectBlackboard(project_id="pSecret", project_name="비공개 방수 신소재"))
    engine.ops.set_project_private("pSecret", True)


def visible_public(pid: str) -> bool:
    return pid != "pSecret"


def dwell(engine, email, ms, *, route="project", project_id="pA", tab="brief"):
    engine.proactive_store.record_events(email, [{"route": route, "project_id": project_id, "tab": tab,
                                                  "event_kind": "dwell", "dwell_ms": ms, "interactions": 2}])


def cand(key, kind="run_command", **kw):
    """score_candidates 단위 시험용 합성 후보."""
    return {"key": key, "type": kw.get("type", "spec_review"), "title": kw.get("title", f"후보 {key}"),
            "reason": "합성 사유", "cta_label": "실행", "action_kind": kind, "needs_mail": False, "payload": {},
            "project_id": kw.get("project_id", ""), "badge": "", "route_affinity": kw.get("route_affinity", ("project",)),
            "tab_affinity": kw.get("tab_affinity", ()), "due_days": kw.get("due_days"), "gate": "", "bottleneck": "",
            "match_text": kw.get("match_text", f"후보 {key}")}


@pytest.fixture
def engine(settings):
    e = make_engine(settings)
    seed(e)
    return e


@pytest.fixture
def api(settings):
    settings.require_cf_access = True
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    e = make_engine(settings)
    seed(e)
    with TestClient(create_app(e)) as c:
        yield c, e


# ------------------------------------------------------------------ 1. 버전 경계
def test_version_boundaries():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    # 4.3.0 부터는 하한 검사 (이후 판에서 Platform 이 오를 수 있다)
    assert tuple(map(int, v["platform"].split("."))) >= (4, 2, 0) and tuple(map(int, v["connect"].split("."))) >= (0, 10, 5)
    assert tuple(map(int, v["engine"].split("."))) >= (4, 1, 0)  # Engine 은 이후 판에서 독립적으로 오를 수 있다
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == v["platform"]
    assert json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))["version"] == v["platform"]


# ------------------------------------------------------------------ 2. 4:3:2 가중 스코어링
def test_focus_ranking_beats_unrelated_items(engine):
    engine.urgent.create(title="협력사 시료 회신 취합", due_date="2026-12-17")
    u = engine.proactive_engine.remember_user(KIM, visible=visible_public)
    dwell(engine, KIM, 35_000)
    ev = engine.proactive_engine.evaluate(u, route="project", project_id="pA", tab="brief", now=NOON)
    top = ev["ranked"]
    assert top and top[0]["project_id"] == "pA" and top[0]["type"] == "brief_refine"
    assert top[0]["_parts"]["A"] == 1.0
    assert all(c["project_id"] != "pSecret" for c in top)


def test_dwell_curve_noise_vs_focus(engine):
    pe = engine.proactive_engine
    u = pe.remember_user(KIM, visible=visible_public)
    c = [cand("k1", project_id="pA", tab_affinity=("brief",))]
    base = {"route": "project", "project_id": "pA", "tab": "brief"}
    short = pe.score_candidates(u, [dict(x) for x in c], {"current": {**base, "dwell_ms": 2_000}}, now=NOON)[0]
    long = pe.score_candidates(u, [dict(x) for x in c], {"current": {**base, "dwell_ms": 35_000}}, now=NOON)[0]
    assert long["_parts"]["F"] - short["_parts"]["F"] > 0.15
    assert long["score"] > short["score"] + 5


def test_directive_boost_and_badge(engine):
    pe = engine.proactive_engine
    u = pe.remember_user(KIM, visible=visible_public)
    assert "칫솔" in extract_keywords("앞으로 칫솔 기구 방수 건 올라오면 알려줘")
    dwell(engine, KIM, 20_000)
    before = pe.evaluate(u, route="project", project_id="pA", tab="brief", now=NOON)["ranked"][0]
    assert before["_parts"]["M"] == 1.0 and not before["directive_matched"]
    engine.proactive_store.add_directive(KIM, "앞으로 칫솔 기구 방수 건 올라오면 알려줘")
    after = pe.evaluate(u, route="project", project_id="pA", tab="brief", now=NOON)["ranked"][0]
    assert after["key"] == before["key"] and after["directive_matched"] is True
    assert after["_parts"]["M"] == 1.25 and after["score"] == pytest.approx(before["score"] * 1.25, rel=0.01)
    assert pe.badge_for(after) == "내 지시 반영"
    engine.proactive_store.add_directive(KIM, "광센서 패치 우선 챙겨줘", scope_project_id="pB", priority=2)
    ranked = pe.evaluate(u, route="home", now=NOON)["ranked"]
    watch = [c for c in ranked if c["project_id"] == "pB"]
    assert watch and watch[0]["_parts"]["M"] == 1.35


def test_dismissed_keys_excluded_and_diversity_penalty(engine):
    pe = engine.proactive_engine
    u = pe.remember_user(KIM, visible=visible_public)
    dwell(engine, KIM, 20_000)
    first = pe.evaluate(u, route="project", project_id="pA", tab="brief", now=NOON)["ranked"][0]
    engine.work_profiles.record_feedback(KIM, suggestion_key=first["key"], suggestion_type=first["type"], outcome="dismissed")
    keys = [c["key"] for c in pe.evaluate(u, route="project", project_id="pA", tab="brief", now=NOON)["ranked"]]
    assert first["key"] not in keys

    snap = {"current": {"route": "project", "project_id": "pA", "tab": "spec", "dwell_ms": 20_000}}
    pool = [cand(f"r{i}", project_id="pA", tab_affinity=("spec",)) for i in range(3)]
    pool.append(cand("open", kind="open_project", project_id="pA", tab_affinity=("plan",), type="stage_resume"))
    picked = pe.score_candidates(u, pool, snap, now=NOON, limit=3)
    assert [p["action_kind"] for p in picked][:2] == ["run_command", "open_project"]  # 같은 종류 도배 방지
    for _ in range(3):
        engine.proactive_store.record_impression(KIM, ["r0"], min_gap_s=0)
    tired = pe.score_candidates(u, [cand("r0", project_id="pA", tab_affinity=("spec",))], snap, now=NOON)[0]
    assert tired["_parts"]["D"] == 0.55


# ------------------------------------------------------------------ 3. Markov 행동 전이 학습
def test_markov_transition_learning(api):
    c, e = api
    pe = e.proactive_engine
    u = pe.remember_user(KIM, visible=visible_public)
    pool = [cand("s1", type="spec_review", project_id="pA", tab_affinity=("files",)),
            cand("s2", type="input_digest", project_id="pA", tab_affinity=("files",))]
    snap = {"current": {"route": "project", "project_id": "pA", "tab": "files", "dwell_ms": 20_000}}
    before = {x["key"]: x["_parts"]["P"] for x in pe.score_candidates(u, [dict(p) for p in pool], snap, now=NOON, limit=2)}
    for _ in range(3):
        r = c.post("/api/me/next-actions/feedback", headers=KIM_H,
                   json={"suggestion_key": "s1", "suggestion_type": "spec_review", "outcome": "executed",
                         "from_state": "project:files", "project_id": "pA"})
        assert r.status_code == 200
    probs = e.proactive_store.transition_probs(KIM, "project:files", ["spec_review", "input_digest"])
    assert probs["spec_review"] > 0.8 > probs["input_digest"]
    after = {x["key"]: x["_parts"]["P"] for x in pe.score_candidates(u, [dict(p) for p in pool], snap, now=NOON, limit=2)}
    assert after["s1"] > before["s1"]
    # 상태 문자열 · 유형 형식이 다르면 기록하지 않는다 (메타데이터 화이트리스트)
    assert not e.proactive_store.record_transition(KIM, "project:<script>", "spec_review")
    assert not e.proactive_store.record_transition(KIM, "project:files", "DROP TABLE")
    assert e.proactive_store.transition_probs(LEE, "project:files", ["spec_review"])["spec_review"] == 1.0


# ------------------------------------------------------------------ 4. A안 무비용 오프라인 폴백
def test_offline_fallback_never_calls_shared_api(api):
    c, e = api
    e.settings.mock_llm = False  # 예전 구현은 이 조건에서 공용 키로 문구를 다듬었다
    e.quick.polish = AsyncMock(side_effect=AssertionError("팀 공용 API 호출 금지"))
    calls = len(e.llm.calls)
    e.proactive_store.record_events(KIM, [{"route": "project", "project_id": "pA", "tab": "brief", "dwell_ms": 30_000}])
    t0 = time.perf_counter()
    r = c.get("/api/copilot/proactive?route=project&project_id=pA&tab=brief", headers=KIM_H)
    elapsed = time.perf_counter() - t0
    body = r.json()
    assert r.status_code == 200 and body["items"] and body["llm_polished"] is False
    assert body["copilot_enabled"] is True and body["confidence"] == 0.0
    assert {"greeting", "route", "items", "teaser_line", "inferred_intent", "active_directives_count"} <= set(body)
    item = body["items"][0]
    assert {"key", "type", "title", "reason", "speech", "cta_label", "action_kind", "needs_mail", "payload",
            "project_id", "badge", "score", "directive_matched", "source_layer"} <= set(item)
    assert item["source_layer"] == "L2_rank" and item["badge"] == "지금 작업"
    assert elapsed < 1.0  # 테스트 클라이언트 왕복 포함 여유치. 본체는 DB 조회만 한다
    nxt = c.get("/api/me/next-actions?route=home", headers=KIM_H)
    assert nxt.status_code == 200 and nxt.json()["llm_polished"] is False
    # 개인 PC 가 연결되지 않은 상태의 L3 처리: 대기열 · 공용 키 없이 건너뛴다
    u = e.proactive_engine.remember_user(KIM, visible=visible_public)
    assert u.email == KIM
    out = asyncio.run(e.proactive_engine.process(KIM, "directive_added"))
    assert out is None and e.proactive_engine.stats["skip_connect_unavailable"] >= 1
    assert e.quick.polish.await_count == 0 and len(e.llm.calls) == calls


# ------------------------------------------------------------------ 5. PC 유휴 슬롯 · 전경 선점
def _pair(c):
    code = c.post(ME + "/pair", headers=KIM_H, json={}).json()["code"]
    token = c.post(PC + "/claim", headers={**TUNNEL, "Authorization": "Bearer " + code}, json=INFO).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    return token, device


@pytest.mark.asyncio
async def test_idle_slot_consent_light_model_and_preemption(api):
    from core.llm_clients import LLMClient, requester_scope

    c, e = api
    token, device = _pair(c)
    pc = {**TUNNEL, "Authorization": "Bearer " + token}
    try_run = e.llm.connect_proactive
    assert c.put(ME + "/route?device=" + device, headers=KIM_H).is_success
    assert await try_run(KIM, "합성 프롬프트") is None  # 동의 기록 없음 → 승인 창 방지
    assert c.put(ME + f"/route?device={device}&ax_consent=false", headers=KIM_H).is_success
    assert await try_run(KIM, "합성 프롬프트") is None
    assert await try_run(LEE, "합성 프롬프트") is None  # 다른 사람 기기는 쓰지 않는다
    assert c.put(ME + f"/route?device={device}&ax_consent=true", headers=KIM_H).is_success
    saved = c.put(ME + "/models", headers=KIM_H, json={"provider": "codex", "model": "", "effort": "high"})
    assert saved.status_code == 200, saved.text
    prefs_before = c.get(ME, headers=KIM_H).json()["models"]

    def pending():
        return c.post(PC + "/jobs", headers=pc, json=INFO).json()

    def act(item, action, answer=""):
        return c.post(PC + "/jobs/" + item["job"], headers=pc, json={"action": action, "answer": answer})

    # 1) 경량 모델로 1회 실행 (Codex 기본 · PC 모델 목록 없음 → 기본 모델 · low)
    task = asyncio.create_task(try_run(KIM, "합성 프롬프트 A", timeout_s=5))
    await asyncio.sleep(0.05)
    job = pending()
    assert job["prompt"] == "합성 프롬프트 A" and job["ax"] and job["ax_consent"]
    assert job["provider"] == "codex" and job["effort"] == "low"
    assert "합성 프롬프트" not in c.get(ME, headers=KIM_H).text  # 상태 화면에 백그라운드 작업을 띄우지 않는다
    assert act(job, "start").is_success
    assert act(job, "complete", '{"ok":1}').is_success
    answer, provider, model = await asyncio.wait_for(task, 3)
    assert answer == '{"ok":1}' and provider == "codex"

    # 2) 다시 대기시키고 전경 요청으로 선점되는지 본다
    task = asyncio.create_task(try_run(KIM, "합성 프롬프트 B", timeout_s=5))
    await asyncio.sleep(0.05)
    assert pending()["prompt"] == "합성 프롬프트 B"

    # 3) 백그라운드 작업이 대기 중일 때 전경 요청이 오면 즉시 선점
    llm = LLMClient(e.settings)
    llm.connect_run = e.llm.connect_run
    llm._text_once = AsyncMock(side_effect=AssertionError("unexpected API billing"))
    with requester_scope(KIM):
        fg = asyncio.create_task(llm.generate_text("gemini", "test", "system", "전경 질문"))
        assert await asyncio.wait_for(task, 2) is None  # 백그라운드는 바로 물러난다
        await asyncio.sleep(0.05)
        front = pending()
        assert "전경 질문" in front["prompt"]
        assert act(front, "start").is_success and act(front, "complete", "전경 답").is_success
        text, _usage = await asyncio.wait_for(fg, 3)
        assert text == "전경 답"
    assert c.get(ME, headers=KIM_H).json()["models"] == prefs_before  # 저장된 모델 · 노력 정도는 그대로
    assert prefs_before["codex"]["effort"] == "high"


def test_lightweight_preset_does_not_touch_saved_prefs():
    from core.connect_jobs import _lightweight_preset

    class Prefs:
        def __init__(self, cat):
            self.cat = cat

        def catalog(self, email, provider):
            return self.cat

    assert _lightweight_preset(Prefs(None), KIM, "claude") == ("haiku", "low")
    assert _lightweight_preset(Prefs(None), KIM, "codex") == ("", "low")
    cat = [{"id": "gpt-x", "efforts": ["low", "high"], "is_default": True},
           {"id": "gpt-x-mini", "efforts": ["minimal", "low"]}]
    prefs = Prefs(cat)
    assert _lightweight_preset(prefs, KIM, "codex") == ("gpt-x-mini", "minimal")
    assert _lightweight_preset(Prefs(cat[:1]), KIM, "codex") == ("", "low")
    assert prefs.cat == cat  # 목록 · 저장값을 바꾸지 않는다


# ------------------------------------------------------------------ 6. 6중 가드레일
@pytest.mark.asyncio
async def test_six_guardrails(engine, monkeypatch):
    pe = engine.proactive_engine
    u = pe.remember_user(KIM, visible=visible_public)
    dwell(engine, KIM, 15_000)
    ev = pe.evaluate(u)
    key = ev["ranked"][0]["key"]
    reply = json.dumps({"inferred_intent": "개요 보완", "primary_key": key, "teaser_line": "개요서부터 채워 볼까요?",
                        "quick_prompt": "개요서 목표를 정리해줘", "secondary_note": "", "confidence": 0.9}, ensure_ascii=False)
    fake = AsyncMock(return_value=(reply, "claude", "haiku"))
    pe._try_run = fake
    seen = []
    q = engine.events.subscribe()

    out = await pe.process(KIM, "telemetry")
    assert out and out["llm_polished"] and out["items"][0]["key"] == key and out["items"][0]["source_layer"] == "L3_personal"
    assert out["confidence"] == 0.9 and out["teaser_line"]
    prompt = fake.await_args.args[1]
    assert len(prompt) <= PROMPT_MAX_CHARS
    while not q.empty():
        seen.append(q.get_nowait())
    engine.events.unsubscribe(q)
    push = [x for x in seen if x.get("type") == "copilot_proactive"]
    assert push and push[0]["owner"] == KIM and push[0]["payload"]["items"][0]["key"] == key

    # ① 같은 상태 해시 → 재호출 없음 (캐시 히트)
    assert await pe.process(KIM, "directive_added") is None
    assert fake.await_count == 1 and pe.stats["skip_cache_hit"] == 1
    # GET 은 캐시를 병합해 바로 돌려준다
    merged = pe.proactive(u, route="project", project_id="pA", tab="brief")
    assert merged["llm_polished"] and merged["items"][0]["source_layer"] == "L3_personal"

    # ② 체류 12초 미만 화면 → 호출 안 함
    dwell(engine, KIM, 2_000, tab="plan")
    assert await pe.process(KIM, "telemetry") is None and pe.stats["skip_dwell"] == 1

    # ③ 쿨다운 · 연속 무응답 백오프 · 일일 상한
    dwell(engine, KIM, 20_000, tab="plan")
    assert await pe.process(KIM, "telemetry") is None and pe.stats["skip_cooldown"] == 1
    assert pe.cooldown_for(KIM) == COOLDOWN_S
    for _ in range(3):
        engine.proactive_store.record_impression(KIM, ["x"], pushed=True)
    assert pe.cooldown_for(KIM) > COOLDOWN_S
    engine.proactive_store.reset_on_feedback(KIM, "x", "executed")
    assert pe.cooldown_for(KIM) == COOLDOWN_S
    monkeypatch.setenv("RDAX_PROACTIVE_DAILY_CAP", "1")
    assert await pe.process(KIM, "directive_added") is None and pe.stats["skip_daily_cap"] == 1
    assert fake.await_count == 1

    # ⑤ 엄격 JSON · 환각 key · confidence 누락은 버린다
    keys = {key}
    assert ProactiveEngine.parse_llm("설명 없이 텍스트만", keys) is None
    assert ProactiveEngine.parse_llm(json.dumps({"primary_key": "invented", "teaser_line": "x", "confidence": 1}), keys) is None
    assert ProactiveEngine.parse_llm(json.dumps({"primary_key": key, "teaser_line": "x"}), keys) is None
    ok = ProactiveEngine.parse_llm("앞말 " + json.dumps({"primary_key": key, "teaser_line": "가" * 300, "confidence": 7}), keys)
    assert ok and ok["confidence"] == 1.0 and len(ok["teaser_line"]) <= 90


@pytest.mark.asyncio
async def test_worker_coalesces_one_job_per_user(engine):
    pe = engine.proactive_engine
    pe.remember_user(KIM, visible=visible_public)
    started = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def slow(email, prompt):
        calls.append(email)
        started.set()
        await release.wait()
        return "형식 위반 응답", "claude", "haiku"

    dwell(engine, KIM, 20_000)
    await pe.start(try_run_proactive=slow)
    try:
        pe.enqueue(KIM, "directive_added")
        await asyncio.wait_for(started.wait(), 2)
        for _ in range(5):
            pe.enqueue(KIM, "telemetry")
        assert len(pe._pending) == 1  # 유저당 1건으로 합친다
        release.set()
        await asyncio.sleep(0.2)
    finally:
        await pe.stop()
    assert calls == [KIM]  # 합쳐진 요청은 같은 상태 캐시 · 쿨다운에 걸려 다시 부르지 않는다
    assert pe.stats["discard_parse"] == 1


# ------------------------------------------------------------------ 7. owner · RBAC 격리
def test_owner_and_rbac_isolation(api):
    c, e = api
    d = c.post("/api/copilot/directives", headers=KIM_H, json={"raw_text": "광센서 패치 시제품 일정 바뀌면 알려줘"}).json()
    assert c.get("/api/copilot/directives", headers=LEE_H).json()["items"] == []
    assert c.patch(f"/api/copilot/directives/{d['id']}", headers=LEE_H, json={"active": False}).status_code == 404
    assert c.delete(f"/api/copilot/directives/{d['id']}", headers=LEE_H).status_code == 404
    assert c.post("/api/copilot/directives", headers=KIM_H,
                  json={"raw_text": "비공개 건 알려줘", "scope_project_id": "pSecret"}).status_code == 403
    # 비공개 과제 텔레메트리는 저장하지 않고, 화면 맥락도 비운다
    assert c.post("/api/copilot/telemetry", headers=KIM_H,
                  json={"events": [{"route": "project", "project_id": "pSecret", "tab": "brief", "dwell_ms": 40_000}]}
                  ).status_code == 202
    assert e.proactive_store.recent_session_snapshot(KIM)["current"]["project_id"] == ""
    p = c.get("/api/copilot/proactive?route=project&project_id=pSecret", headers=KIM_H).json()
    assert p["project_id"] == "" and all(i["project_id"] != "pSecret" for i in p["items"])
    assert "비공개 방수 신소재" not in json.dumps(p, ensure_ascii=False)
    # 지시 키워드가 비공개 과제 이름과 겹쳐도 후보로 만들지 않는다
    c.post("/api/copilot/directives", headers=KIM_H, json={"raw_text": "신소재 소식 챙겨줘"})
    home = c.get("/api/copilot/proactive?route=home", headers=KIM_H).json()
    assert all(i["project_id"] != "pSecret" for i in home["items"])
    # LEE 의 텔레메트리는 KIM 상태에 섞이지 않는다
    c.post("/api/copilot/telemetry", headers=LEE_H, json={"events": [{"route": "urgent", "dwell_ms": 9_000}]})
    assert e.proactive_store.recent_session_snapshot(KIM)["current"]["route"] != "urgent"
    # WS: copilot_proactive 는 owner 본인 화면에만
    with c.websocket_connect("/ws/events", headers=LEE_H) as ws:
        ws.receive_json()
        e.events.broadcast({"type": "copilot_proactive", "owner": KIM, "route": "home", "payload": {"items": []}})
        e.events.broadcast({"type": "marker", "message": "공개 표식"})
        assert ws.receive_json()["type"] == "marker"
    with c.websocket_connect("/ws/events", headers=KIM_H) as ws:
        ws.receive_json()
        e.events.broadcast({"type": "copilot_proactive", "owner": KIM, "route": "home", "payload": {"items": []}})
        got = ws.receive_json()
        assert got["type"] == "copilot_proactive" and got["owner"] == KIM


# ------------------------------------------------------------------ 8. API 통합
def test_api_end_to_end(api):
    c, e = api
    events = [{"route": "project", "project_id": "pA", "tab": "brief", "entity_type": "file", "entity_id": "f1",
               "event_kind": "dwell", "dwell_ms": 14_000, "interactions": 3, "text": "본문은 받지 않는다"}] * 25
    r = c.post("/api/copilot/telemetry", headers=KIM_H, json={"events": events})
    assert r.status_code == 202 and r.json() == {"ok": True}
    rows = e.proactive_store._rows("SELECT * FROM user_behavior_events WHERE email=?", (KIM,))
    assert len(rows) == 20 and "본문" not in json.dumps(rows, ensure_ascii=False)
    assert c.post("/api/copilot/telemetry", headers=KIM_H, json={"events": "x"}).status_code == 400

    p = c.get("/api/copilot/proactive?route=project&project_id=pA&tab=brief", headers=KIM_H).json()
    assert p["route"] == "project" and p["items"][0]["project_id"] == "pA" and p["active_directives_count"] == 0

    d = c.post("/api/copilot/directives", headers=KIM_H, json={"raw_text": "칫솔 기구 방수 건 우선 알려줘", "priority": 2})
    assert d.status_code == 200 and d.json()["active"] and "칫솔" in d.json()["keywords"]
    did = d.json()["id"]
    assert c.post("/api/copilot/directives", headers=KIM_H, json={"raw_text": " "}).status_code == 400
    p = c.get("/api/copilot/proactive?route=project&project_id=pA&tab=brief", headers=KIM_H).json()
    assert p["active_directives_count"] == 1 and p["items"][0]["directive_matched"] and p["items"][0]["badge"] == "내 지시 반영"
    t = c.patch(f"/api/copilot/directives/{did}", headers=KIM_H, json={"active": False})
    assert t.status_code == 200 and t.json()["active"] is False
    assert c.get("/api/copilot/directives", headers=KIM_H).json()["active_count"] == 0
    assert c.delete(f"/api/copilot/directives/{did}", headers=KIM_H).json() == {"deleted": did}
    assert c.get("/api/copilot/directives", headers=KIM_H).json()["items"] == []
    for i in range(15):
        assert c.post("/api/copilot/directives", headers=KIM_H, json={"raw_text": f"합성 지시 {i}번 알려줘"}).status_code == 200
    assert c.post("/api/copilot/directives", headers=KIM_H, json={"raw_text": "16번째 지시"}).status_code == 409


def test_copilot_chat_registers_watch_directive_and_injects_profile(api):
    from core.copilot import CopilotCtx, detect_watch_directive

    c, e = api
    assert detect_watch_directive("앞으로 칫솔 기구 방수 건 올라오면 알려줘")
    assert detect_watch_directive("항상 결론부터 말해줘") is None
    assert detect_watch_directive("회의 일정 알려줘") is None
    res = c.post("/api/copilot/chat", headers=KIM_H,
                 json={"message": "앞으로 칫솔 기구 방수 건 올라오면 알려줘", "view_context": {"route": "home"}})
    assert "내 관심 지시로 등록했습니다" in res.text  # 4.30.0 (ADR 050): 화면의 말투(합니다)와 「내 관심 · 지시사항」 이름에 맞춤
    assert [d["raw_text"] for d in e.proactive_store.list_directives(KIM)] == ["앞으로 칫솔 기구 방수 건 올라오면 알려줘"]
    ctx = CopilotCtx(email=KIM, role="member", display_name="김연구", discipline="", can=lambda _p: True,
                     visible=visible_public, projects=[])
    prof = c.app.state.copilot.personal_context(ctx, {})["user_profile"]
    assert prof["watch_directives"] == ["앞으로 칫솔 기구 방수 건 올라오면 알려줘"]
    other = CopilotCtx(email=LEE, role="member", display_name="이연구", discipline="", can=lambda _p: True,
                       visible=visible_public, projects=[])
    assert "watch_directives" not in c.app.state.copilot.personal_context(other, {})["user_profile"]


def test_frontend_contract_has_no_weight_ui():
    src = ROOT / "dashboard" / "src"
    copilot = (src / "components" / "GlobalCopilot.tsx").read_text(encoding="utf-8")
    client = (src / "api" / "client.ts").read_text(encoding="utf-8")
    tele = (src / "lib" / "copilotTelemetry.ts").read_text(encoding="utf-8")
    app = (src / "App.tsx").read_text(encoding="utf-8")
    for name in ("sendCopilotTelemetry", "listCopilotDirectives", "addCopilotDirective", "toggleCopilotDirective",
                 "deleteCopilotDirective", '"copilot_proactive"'):
        assert name in client
    assert 'e.type === "copilot_proactive"' in app and "emitProactiveUpdate" in app
    assert "document.hidden" in tele and "keepalive" in tele and "12_000" in tele and "3_000" in tele
    assert "from_state" in copilot and "내 관심·지시사항" in copilot and "onProactiveUpdate" in copilot
    for banned in ("4:3:2", "가중치", ".score}", "state_hash}", "W_FOCUS"):
        assert banned not in copilot
