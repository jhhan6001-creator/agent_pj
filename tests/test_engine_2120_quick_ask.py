"""Engine 2.12.0 / Platform 1.25.0: 팀 공용 키 즉답 경로.
조회 · 요약 · 위치 질문만 경량 모델이 현황으로 답하고, 작업 요청 · 한도 초과 · 키 없음 · 실패는 개인 구독 경로(route=command)로 넘긴다.
모든 데이터는 합성 값이며 실제 API 를 부르지 않는다."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import Settings
from core.llm_clients import LLMClient, LLMError, QUICK_MODELS
from core.quick_ask import AGENT_ID, QuickAsk, build_facts, classify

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
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}


def test_versions_2120():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    pkg = json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "dashboard" / "package-lock.json").read_text(encoding="utf-8"))
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    # Engine 3.0.0 / Platform 3.0.0 부터는 버전 동기만 본다 (현재 버전은 test_v3_phase1_copilot_speed 가 고정)
    assert tuple(map(int, v["connect"].split("."))) >= (0, 10, 4)  # 3.5.0: Connect 0.10.5 (내 PC AI 시간 · 답 길이)
    assert v["platform"] == pkg["version"] == lock["version"] == lock["packages"][""]["version"] == py["project"]["version"]
    assert "## 2.12.0" in (ROOT / "docs" / "CHANGELOG_ENGINE.md").read_text(encoding="utf-8")
    assert "## 1.25.0" in (ROOT / "docs" / "CHANGELOG_PLATFORM.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- 분류 규칙
@pytest.mark.parametrize("q", [
    "이번 주 마감 뭐 있어?", "VCSEL 과제 진행 상황 알려줘", "병목 걸린 과제 어디야", "최근 AI 결과 요약해줘",
    "다음 마일스톤 언제야", "검토 대기 몇 건?",
])
def test_classify_quick(q):
    assert classify(q)[0] == "quick"


@pytest.mark.parametrize("q", [
    "시험 보고서 초안 작성해줘", "마감일을 금요일로 바꿔", "팀장님께 결과 메일 보내", "PPT 3장 수정해줘",
    "이 과제 다시 실행해", "두 시료 데이터 비교해줘", "고마워", "", "가" * 201,
])
def test_classify_command(q):
    assert classify(q)[0] == "command"


def test_build_facts_scopes_to_project_and_caps():
    projects = [{"project_id": f"p{i}", "project_name": f"과제{i}", "phase_label": "실험", "signal": "ok",
                 "bottleneck_count": 1 if i == 1 else 0, "bottleneck_tag": "시료 입고 지연"} for i in range(30)]
    ms = [{"project_id": "p1", "title": "중간 점검", "due_date": "2026-12-19", "status": "open"},
          {"project_id": "p2", "title": "시제품", "due_date": "2026-12-18", "status": "open"}]
    res = [{"project_id": "p1", "message": "✅ 보고서 완성", "created_at": "2026-12-16T01:00:00+00:00"}]
    all_f = build_facts(projects, ms, res)
    assert len(all_f["과제"]) == 20 and all_f["일정"][0]["항목"] == "시제품"  # 마감 빠른 순
    one = build_facts(projects, ms, res, project_id="p1")
    assert [p["과제"] for p in one["과제"]] == ["과제1"] and one["과제"][0]["병목"].startswith("1건")
    assert [m["항목"] for m in one["일정"]] == ["중간 점검"] and one["범위"] == "과제1"
    assert one["최근AI결과"][0]["과제"] == "과제1"


# ---------------------------------------------------------------- 실제 클라이언트: 경량 모델 · 팀 공용 키만
def test_quick_routes_use_team_light_models_only():
    s = Settings(mock_llm=False, api_keys={"gemini": "g-test", "claude": "c-test", "openai": "o-test"})
    llm = LLMClient(s)
    assert llm.quick_routes() == [("gemini", QUICK_MODELS["gemini"]), ("claude", QUICK_MODELS["claude"])]
    s2 = Settings(mock_llm=False, api_keys={"openai": "o-test"}, background_provider="openai",
                  background_model="light-model-x")
    assert LLMClient(s2).quick_routes() == [("openai", "light-model-x")]
    assert LLMClient(Settings(mock_llm=False, api_keys={"openai": "o-test"})).quick_routes() == []  # 주 모델로 넘어가지 않는다


def test_quick_answer_falls_to_next_light_model_and_bills_team():
    s = Settings(mock_llm=False, api_keys={"gemini": "g-test", "claude": "c-test"}, quick_timeout_s=1)
    llm = LLMClient(s)
    calls = []

    async def fake_once(p, m, system, prompt, max_tokens):
        calls.append((p, m))
        if p == "gemini":
            await asyncio.sleep(2)  # 타임아웃 → 다음 경량 모델
        return "답", {"provider": p, "model": m, "input_tokens": 10, "output_tokens": 5}

    llm._quick_once = fake_once  # type: ignore[assignment]
    text, usage = asyncio.run(llm.quick_answer("[질문] x"))
    assert text == "답" and usage["billed_to"] == "team" and usage["provider"] == "claude"
    assert calls == [("gemini", QUICK_MODELS["gemini"]), ("claude", QUICK_MODELS["claude"])]
    with pytest.raises(LLMError):
        asyncio.run(LLMClient(Settings(mock_llm=False)).quick_answer("x"))


# ---------------------------------------------------------------- 서비스: 한도
def test_budget_limits_route_to_command(settings):
    eng = make_engine(settings)
    qa: QuickAsk = eng.quick
    facts = {"과제": []}
    ok = asyncio.run(qa.answer("진행 상황 알려줘", facts, email=KIM))
    assert ok["route"] == "answer" and ok["answer"].startswith("[MOCK 즉답]")
    ev = eng.telemetry.list_events("", limit=10)
    assert any(e["agent_id"] == AGENT_ID and e["billed_to"] == "team" for e in ev)
    # 즉답 한도 초과 → 개인 구독 경로
    eng.telemetry.record_event({"agent_id": AGENT_ID, "provider": "gemini", "model": "gemini-3.8-flash",
                                "cost_usd": 5.0, "billed_to": "team", "status": "completed"})
    assert asyncio.run(qa.answer("진행 상황 알려줘", facts))["reason"] == "quick_limit"
    settings.quick_daily_limit_usd = 0
    assert asyncio.run(qa.answer("진행 상황 알려줘", facts))["reason"] == "quick_off"
    # 전체 일일 한도(DAILY_COST_LIMIT_USD) 안에서만 쓴다
    settings.quick_daily_limit_usd = 50
    settings.daily_cost_limit_usd = 20
    eng.telemetry.record_event({"agent_id": "researcher", "provider": "claude", "model": "claude-sonnet-5-5",
                                "cost_usd": 16.0, "billed_to": "team", "status": "completed"})
    assert asyncio.run(qa.answer("진행 상황 알려줘", facts))["reason"] == "daily_limit"
    # 작업 요청은 한도와 무관하게 바로 넘긴다 (모델을 부르지 않는다)
    n = len(eng.llm.calls)
    assert asyncio.run(qa.answer("보고서 작성해줘", facts)) == {"route": "command", "reason": "work_request"}
    assert len(eng.llm.calls) == n


# ---------------------------------------------------------------- API: 활동 계정 · 보기 권한
@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="kim", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_quick_ask_api_answers_lookup_and_hands_off_work(client):
    r = client.post("/api/me/quick-ask", json={"q": "이번 주 마감 뭐 있어?"}, headers=KIM_H)
    assert r.status_code == 200 and r.json()["route"] == "answer"
    assert "cost_usd" not in r.json()  # 비용 열람 권한이 없으면 비용을 빼고 준다
    w = client.post("/api/me/quick-ask", json={"q": "시험 보고서 초안 작성해줘"}, headers=KIM_H).json()
    assert w == {"route": "command", "reason": "work_request"}
    assert client.post("/api/me/quick-ask", json={"q": "  "}, headers=KIM_H).status_code == 400


def test_quick_ask_api_hides_private_projects(client):
    eng = client.engine
    eng.ops.set_project_private("hidden_p", True)
    eng.events.broadcast({"type": "result", "project_id": "hidden_p", "kind": "completed",
                          "message": "비공개 결과 문구", "run_id": "h1"})
    eng.events.broadcast({"type": "result", "project_id": "open_p", "kind": "completed",
                          "message": "공개 결과 문구", "run_id": "o1"})
    seen: list[str] = []
    orig = eng.llm.quick_answer

    async def spy(prompt, **kw):
        seen.append(prompt)
        return await orig(prompt, **kw)

    eng.llm.quick_answer = spy  # type: ignore[assignment]
    assert client.post("/api/me/quick-ask", json={"q": "최근 결과 알려줘"}, headers=KIM_H).json()["route"] == "answer"
    assert "비공개 결과 문구" not in seen[-1]  # 볼 수 없는 과제의 결과는 즉답 근거에 넣지 않는다
    assert client.post("/api/me/quick-ask", json={"q": "상태 알려줘", "project_id": "hidden_p"},
                       headers=KIM_H).status_code == 403
    lead = client.post("/api/me/quick-ask", json={"q": "최근 결과 알려줘"}, headers=LEAD_H).json()
    assert lead["route"] == "answer" and "비공개 결과 문구" in seen[-1] and "공개 결과 문구" in seen[-1]


# ---------------------------------------------------------------- 화면: 비서가 먼저 즉답을 묻고, 아니면 기존 지시 경로
def test_floating_assistant_tries_quick_ask_first():
    # Platform 3.0.0: 플로팅 비서는 전역 코파일럿(GlobalCopilot)으로 바뀌었다. 코파일럿 SSE 가 먼저이고,
    # 서버가 코파일럿을 모르면(구버전) 종전 즉답 → 과제 지시 순서로 넘긴다. 메일 요청은 서버 도구(draft_email)가 초안 모달을 연다.
    fa = (SRC / "components" / "GlobalCopilot.tsx").read_text(encoding="utf-8")
    client_ts = (SRC / "api" / "client.ts").read_text(encoding="utf-8")
    assert '"/api/me/quick-ask"' in client_ts and "QuickAskResponse" in client_ts
    i_chat, i_quick, i_cmd = fa.index("api.copilotChat("), fa.index("api.quickAsk(q, projectId)"), fa.index("await sendAsCommand(q)")
    assert fa.index("await legacyAsk(q, aid)") > i_chat and i_quick < i_cmd  # 즉답이 아니면 기존 개인 구독 경로로 넘긴다
    assert 'r.route === "answer"' in fa and "과제에 AI 지시로 넘기기" in fa
    # 4.19.0: 답변 글자마다 다시 읽히던 대화 전체의 aria-live 대신 시작 · 완료 · 실패만 한 번씩 알린다
    assert 'aria-live="polite"' not in fa and 'className="sr-only" role="status">{spoken}' in fa
    assert 'setMailInit({ ...a.init })' in fa  # 메일은 초안 모달만 연다
