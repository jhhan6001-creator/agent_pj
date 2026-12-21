"""Engine 3.3.0 / Platform 3.3.0 · RD-AX 3.3: 코파일럿 · 내 업무 데스크 업그레이드.
- Fast 티어 서킷 브레이커(429 · 503 · 시간 초과 → 일정 시간 후보 맨 뒤) · 첫 토큰 6초 · 지연 EMA 정렬
- Claude · OpenAI 호출에는 temperature 를 넣지 않는다 (Gemini 만)
- 코파일럿 개인 맥락(<user_profile> · <recent_work> · <project_context>) · 타인 프로필 비노출
- ask_clarification 역질문 → SSE client_action {type: "clarify"} · 2단 지능 승격(choose_tier)
- 사용자 화면 '바통' → 「오늘의 집중 TASK」 · 「단계 완료 · 다음 전환」 · 「완료 기준」
- 내 업무 데스크 3구역(Hero · 집중 TASK · GPS + 작업함)
모든 데이터는 합성 값이며 실제 API 를 부르지 않는다."""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import Settings
from core.copilot import TOOL_NAMES, TOOLS, Copilot, CopilotCtx, choose_tier, detect_clarify
from core.llm_clients import LLMClient, QUICK_MODELS

from .conftest import make_engine

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEE = "lee@example.com"
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def sse_events(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        out.append((lines[0][len("event: "):], json.loads(lines[1][len("data: "):])))
    return out


class Http429(Exception):
    status_code = 429


# ---------------------------------------------------------------- 버전
def test_versions_330():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    pkg = json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "dashboard" / "package-lock.json").read_text(encoding="utf-8"))
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert v["engine"] >= "3.3.0" and v["platform"] >= "3.3.0" and tuple(map(int, v["connect"].split("."))) >= (0, 10, 4)
    assert pkg["version"] == lock["version"] == lock["packages"][""]["version"] == py["project"]["version"] == v["platform"]
    assert "## 3.3.0" in (ROOT / "docs" / "CHANGELOG_ENGINE.md").read_text(encoding="utf-8")
    assert "## 3.3.0" in (ROOT / "docs" / "CHANGELOG_PLATFORM.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- 1. Fast 티어 서킷 브레이커
def _two_fast() -> LLMClient:
    return LLMClient(Settings(mock_llm=False, api_keys={"gemini": "g-test", "claude": "c-test"}, quick_timeout_s=1,
                              fast_cooldown_s=300))


def test_fast_defaults_330():
    s = Settings(mock_llm=False)
    assert s.fast_first_token_s == 6.0 and s.fast_cooldown_s == 300.0 and s.quick_timeout_s == 10.0


@pytest.mark.parametrize("exc", [Http429("rate limited"), asyncio.TimeoutError()])
def test_circuit_breaker_skips_failed_fast_model_next_time(exc):
    llm = _two_fast()
    calls: list[str] = []

    async def fake_once(p, m, system, prompt, max_tokens, **kw):
        calls.append(p)
        if p == "gemini":
            raise exc
        return "답", {"provider": p, "model": m, "input_tokens": 3, "output_tokens": 2}

    llm._quick_once = fake_once  # type: ignore[assignment]
    text, usage = asyncio.run(llm.quick_text("[질문] x"))
    assert text == "답" and usage["provider"] == "claude" and calls[0] == "gemini"
    assert llm.fast_cooling("gemini", QUICK_MODELS["gemini"])
    # 두 번째 요청: 쿨다운 중인 첫 후보를 건너뛰고 두 번째 제공사로 바로 간다
    calls.clear()
    asyncio.run(llm.quick_text("[질문] y"))
    assert calls == ["claude"]
    assert llm.fast_candidates()[-1][0] == "gemini"
    st = {r["provider"]: r for r in llm.fast_status()}
    assert st["gemini"]["cooldown_s"] > 200 and st["claude"]["latency_ms"] is not None


def test_auth_errors_do_not_trip_breaker():
    llm = _two_fast()

    class Http400(Exception):
        status_code = 400

    llm.mark_fast_failure("gemini", QUICK_MODELS["gemini"], Http400("bad request"))
    assert not llm.fast_cooling("gemini", QUICK_MODELS["gemini"])


def test_fast_candidates_follow_latency_ema():
    llm = _two_fast()
    g, c = ("gemini", QUICK_MODELS["gemini"]), ("claude", QUICK_MODELS["claude"])
    assert llm.fast_candidates() == [g, c]  # 미측정: 설정 순서
    llm.record_fast_latency(*c, 0.4)
    assert llm.fast_candidates()[0] == c  # 측정된 후보 먼저
    llm.record_fast_latency(*g, 0.2)
    assert llm.fast_candidates() == [g, c]  # 더 빠른 쪽 먼저
    llm.record_fast_latency(*g, 3.0)  # EMA: 0.3*3000 + 0.7*200 = 1040ms > 400ms
    assert llm.fast_candidates() == [c, g]


def test_cooldown_expires(monkeypatch):
    llm = _two_fast()
    import core.llm_clients as mod
    now = [1000.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: now[0])
    llm.mark_fast_failure("gemini", QUICK_MODELS["gemini"], asyncio.TimeoutError())
    assert llm.fast_cooling("gemini", QUICK_MODELS["gemini"])
    now[0] += 301
    assert not llm.fast_cooling("gemini", QUICK_MODELS["gemini"])


def test_claude_fast_call_sends_no_temperature():
    llm = LLMClient(Settings(mock_llm=False, api_keys={"claude": "c-test"}))
    seen: dict = {}

    class Msgs:
        async def create(self, **kw):
            seen.update(kw)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")],
                                   usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    llm._claude = lambda *a, **k: SimpleNamespace(messages=Msgs())  # type: ignore[assignment]
    text, _u = asyncio.run(llm._quick_once("claude", "claude-light", "sys", "q", 100, temperature=0.7))
    assert text == "ok" and "temperature" not in seen
    src = (ROOT / "core" / "llm_clients.py").read_text(encoding="utf-8")
    assert "first_token_s" in src and "fast_first_token_s" in src


# ---------------------------------------------------------------- 2. 개인 맥락 · 역질문 · 티어
def _ctx(**kw) -> CopilotCtx:
    base = dict(email=KIM, role="member", display_name="김연구", discipline="hw", can=lambda k: False,
                visible=lambda pid: pid != "p_secret",
                projects=[{"project_id": "p_a", "project_name": "VCSEL 패치"}])
    base.update(kw)
    return CopilotCtx(**base)


def _seed_profile(eng, email: str, *, strengths: list[str], notes: str) -> None:
    store = eng.work_profiles
    store._exec(
        "INSERT OR REPLACE INTO member_work_profiles(email, display_name, discipline, role, preferred_channel, work_rhythm, "
        "strengths_json, bottleneck_patterns_json, action_weights_json, lead_notes, profile_md, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (email, email.split("@")[0], "hw", "member", "slack", "morning", json.dumps(strengths, ensure_ascii=False),
         json.dumps(["[합성] 시료 입고 지연"], ensure_ascii=False), json.dumps({"research": 1.4, "mail": 0.8, "report": 1.1}),
         notes, "", "2026-12-01T00:00:00+00:00"))


def test_facts_include_own_profile_and_recent_work_only(settings):
    eng = make_engine(settings)
    _seed_profile(eng, KIM, strengths=["[합성] 회로 시뮬레이션"], notes="[합성] 목표 수치를 먼저 제시")
    _seed_profile(eng, LEE, strengths=["[합성] 타인 강점 문구"], notes="[합성] 타인 지침 문구")
    eng.ops.log_activity(actor_email=KIM, action_type="message", summary="[합성] 드라이버 회로 검토", project_id="p_a",
                         source="dashboard")
    eng.ops.log_activity(actor_email=LEE, action_type="message", summary="[합성] 타인 활동", project_id="p_a",
                         source="dashboard")
    eng.ops.log_activity(actor_email=KIM, action_type="message", summary="[합성] 비공개 과제 활동", project_id="p_secret",
                         source="dashboard")
    cp = Copilot(eng)
    facts = cp._facts(_ctx(), {"project_id": "p_a"})
    assert "user_profile" in facts and "recent_work" in facts
    prof = facts["user_profile"]
    assert prof["strengths"] == ["[합성] 회로 시뮬레이션"] and prof["preferred_channel"] == "slack"
    assert prof["frequent_actions"][0] == "research" and len(prof["frequent_actions"]) <= 3
    acts = [a["summary"] for a in facts["recent_work"].get("activities", [])]
    assert acts == ["[합성] 드라이버 회로 검토"]
    dump = json.dumps(facts, ensure_ascii=False) + cp._system(_ctx(), {"project_id": "p_a"})
    assert "타인" not in dump and "비공개 과제 활동" not in dump
    sysmsg = cp._system(_ctx(), {"project_id": "p_a"})
    assert "<user_profile>" in sysmsg and "<recent_work>" in sysmsg and "수석 R&D 비서" in sysmsg


def test_personal_context_is_cached(settings):
    eng = make_engine(settings)
    cp = Copilot(eng)
    calls = []
    orig = cp._user_profile

    def spy(ctx):
        calls.append(1)
        return orig(ctx)

    cp._user_profile = spy  # type: ignore[assignment]
    cp.personal_context(_ctx(), {})
    cp.personal_context(_ctx(), {})
    assert len(calls) == 1  # 60초 TTL 캐시


def test_ask_clarification_tool_schema_and_event(settings):
    assert "ask_clarification" in TOOL_NAMES and len(TOOLS) == 9
    tool = next(t for t in TOOLS if t["name"] == "ask_clarification")
    assert tool["parameters"]["required"] == ["question", "options"]
    eng = make_engine(settings)
    res = asyncio.run(Copilot(eng).run_tool(_ctx(), "ask_clarification", {
        "question": "어떤 메일인가요?",
        "options": [{"label": "1. 진행 공유", "prompt": "진행 공유 메일 초안 써줘"},
                    {"label": "2. 병목 확인", "prompt": "병목 확인 메일 초안 써줘"}]}, {}))
    assert res.ok and res.events[0]["event"] == "client_action"
    assert res.events[0]["data"]["type"] == "clarify" and len(res.events[0]["data"]["options"]) == 2
    bad = asyncio.run(Copilot(eng).run_tool(_ctx(), "ask_clarification", {"question": "?", "options": [{"label": "a", "prompt": "b"}]}, {}))
    assert not bad.ok  # 선택지가 2개 미만이면 묻지 않는다


@pytest.mark.parametrize("msg,expect", [
    ("메일 써줘", True), ("보고서 작성해줘", True), ("일정 확인해줘", True), ("VCSEL 과제 정리해줘", True),
    ("팀장님께 VCSEL 시험 결과 공유 메일 써줘", False), ("긴급업무 화면으로 이동해줘", False), ("안녕", False),
])
def test_detect_clarify(msg, expect):
    got = detect_clarify(msg)
    assert (got is not None) == expect
    if got:
        q, opts = got
        assert q and 2 <= len(opts) <= 4 and all(o["label"] and o["prompt"] for o in opts)


@pytest.mark.parametrize("msg,tier", [
    ("긴급업무 화면으로 이동해줘", "fast"), ("이번 주 마감 알려줘", "fast"),
    ("VCSEL 드라이버 회로 두 가지 방식의 장단점을 비교해줘", "balanced"),
    ("패치 기구 구조 재설계 방향성을 검토해줘", "balanced"),
])
def test_choose_tier(msg, tier):
    assert choose_tier(msg) == tier
    assert choose_tier("아무거나", tool_results=2) == "balanced"


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="kim", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_copilot_sse_emits_clarify(client):
    r = client.post("/api/copilot/chat", json={"message": "메일 써줘", "view_context": {"route": "home"}}, headers=KIM_H)
    assert r.status_code == 200
    evs = sse_events(r.text)
    clar = [d for e, d in evs if e == "client_action" and d.get("type") == "clarify"]
    assert clar and clar[0]["question"] and 2 <= len(clar[0]["options"]) <= 4
    assert all(o["prompt"] for o in clar[0]["options"])
    assert evs[-1][0] == "done" and "ask_clarification" in evs[-1][1]["tools"]
    assert not [d for e, d in evs if e == "client_action" and d.get("type") == "open_mail_draft"]  # 되묻기만, 초안 미개시


def test_copilot_ui_renders_clarify_chips():
    gc = read("components/GlobalCopilot.tsx")
    ts = read("api/client.ts")
    assert 'type: "clarify"' in ts and "CopilotClarifyOption" in ts
    assert 'e.data.type === "clarify"' in gc and "data-clarify" in gc and "sendRef.current(o.prompt)" in gc
    assert "border-accent-line/60" in gc and "text-accent" in gc  # Teal 외곽선 칩 (4.12.2 의미 토큰, T-04)


# ---------------------------------------------------------------- 3. 문구: '바통' 제거
def test_baton_wording_replaced():
    for rel in ("components/MorningDesk.tsx", "components/PlanReviewBoard.tsx", "components/ProjectGpsBanner.tsx",
                "components/NewProjectKickoffModal.tsx"):
        assert "바통" not in read(rel), rel
    for py in ("morning_desk.py", "plan_architect.py"):
        assert "바통" not in (ROOT / "core" / py).read_text(encoding="utf-8"), py
    api = (ROOT / "core" / "api_server.py").read_text(encoding="utf-8")
    assert [ln for ln in api.splitlines() if "바통" in ln] == [
        ln for ln in api.splitlines() if "바통" in ln and "호환" in ln]  # 3.2.0 이전 활동 기록 매핑만 남긴다
    assert "단계 완료 · 다음 전환" in read("components/PlanReviewBoard.tsx")
    assert "현재 집중 TASK" in read("components/ProjectGpsBanner.tsx")
    assert "/plan/handoff" in read("api/client.ts")  # API 경로 · DB 컬럼은 유지


# ---------------------------------------------------------------- 4. 내 업무 데스크
def test_morning_desk_layout():
    # 3.5.0: 청록 글자색은 같은 값의 토큰(text-brand-ink = #7CEAEF)으로 바꿨다 (test_platform_1230 토큰 규칙)
    # 4.12.2: 코드모드가 원시 색을 의미 토큰으로 바꿨다(T-05).
    # 4.14.0 T-19(계획안 10.1): 스튜디오 조명 첫 패널, 집중 TASK는 패널 안 행 + 종류 칩(왼쪽 3px 띠 없음),
    #   GPS 막대는 9.18 seg-cell, 번짐 그림자 · 메시 없음
    d = read("components/MorningDesk.tsx")
    assert "hero-mesh" not in d and "from-[#0B1218]" not in d and "shadow-[0_0_8px" not in d and "w-[3px]" not in d
    for s in ('data-desk="hero"', "light-studio", "light-edge", "좋은 아침입니다", "오후 업무 화이팅입니다", "오늘도 수고 많으셨습니다",
              "집중 TASK", "진행 과제", "AI 작업", "오늘의 집중 TASK", 'className="chip shrink-0" data-tone={k.tone}',
              "line-clamp-2 break-keep text-t3 text-fg-strong", "완료 시", "오늘의 집중 TASK를 모두 확인했습니다", "참여 과제 GPS",
              "SpotlightCard", "seg-cell", "<Led", "<BorderBeam", "<BackgroundJobTray", "line-clamp-2 break-keep",
              "md:grid-cols-[minmax(0,65fr)_minmax(0,35fr)]", "한 번 더 누르면 전환합니다", "api.planHandoff(", "askCopilot(",
              "오늘 먼저 볼 일", "내 답이 필요한 협조 요청"):
        assert s in d, s
    # 모바일: 히어로 → 집중 TASK → GPS → 작업함
    assert "{hero}{focus}{gps}{tray}" in d
    for bad in ("text-[9px]", "text-[10px]", "text-[11px]", "text-zinc-600", "text-zinc-700", "h-screen"):
        assert bad not in d


def test_morning_desk_api_uses_new_wording(client):
    eng = client.engine
    body = client.get("/api/me/morning-desk", headers=KIM_H).json()
    assert "focus" in body
    text = json.dumps(body, ensure_ascii=False)
    assert "바통" not in text and "끝내면" not in text
    src = (ROOT / "core" / "morning_desk.py").read_text(encoding="utf-8")
    assert re.search(r'"완료 시 → ', src) and "단계 완료 · 다음 전환" in src
    assert eng is not None
