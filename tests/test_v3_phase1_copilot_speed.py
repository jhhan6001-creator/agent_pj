"""Engine 3.0.0 / Platform 3.0.0 · RD-AX 3.0 Phase 1: 전역 AI 코파일럿 · 속도 개편.
- 3-Tier 모델(Fast = 팀 공용 경량 모델 직통) · Fast 라우터 · Hot path 비동기 · Review-on-Gate
- 코파일럿 SSE (8개 도구 · RBAC · 메일은 초안 모달만 · 기록 변경은 확인 버튼)
모든 데이터는 합성 값이며 실제 API 를 부르지 않는다."""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import DEFAULT_FAST_MODELS, Settings, load_settings
from core.copilot import TOOL_NAMES, TOOLS, Copilot, CopilotCtx, detect_intent
from core.engine import Engine
from core.llm_clients import LLMClient, LLMError, MockLLMClient, normalize_messages
from core.router import Router
from core.schemas import Actor, IncomingEvent, RouterDecisionLLM, SubTask, TaskPlan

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


# ---------------------------------------------------------------- 버전
def test_versions_300():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    pkg = json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((ROOT / "dashboard" / "package-lock.json").read_text(encoding="utf-8"))
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ver = lambda x: tuple(int(n) for n in x.split("."))  # noqa: E731 — 3.0.0 이후 판본에서도 유지
    assert ver(v["engine"]) >= (3, 0, 0) and tuple(map(int, v["connect"].split("."))) >= (0, 10, 4)
    assert ver(v["platform"]) >= (3, 0, 0)
    assert v["platform"] == pkg["version"] == lock["version"] == lock["packages"][""]["version"] == py["project"]["version"]
    assert "## 3.0.0" in (ROOT / "docs" / "CHANGELOG_ENGINE.md").read_text(encoding="utf-8")
    assert "## 3.0.0" in (ROOT / "docs" / "CHANGELOG_PLATFORM.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- 3-Tier 설정
def test_fast_defaults_match_repo_models(monkeypatch):
    assert DEFAULT_FAST_MODELS["gemini"] == "gemini-3.8-flash" and DEFAULT_FAST_MODELS["claude"] == "claude-haiku-5-5"
    s = Settings(mock_llm=True)
    assert s.router_tier == "fast" and s.hot_path_async and s.review_on_gate and s.copilot_enabled
    assert s.fast_order() == ["gemini", "claude", "openai"]
    for k, val in {"FAST_PROVIDER": "claude", "FAST_CLAUDE_MODEL": "claude-haiku-x", "ROUTER_TIER": "balanced",
                   "HOT_PATH_ASYNC": "false", "REVIEW_ON_GATE": "0", "COPILOT_ENABLED": "false"}.items():
        monkeypatch.setenv(k, val)
    s2 = load_settings()
    assert s2.fast_order()[0] == "claude" and s2.fast_model_for("claude") == "claude-haiku-x"
    assert s2.router_tier == "balanced" and not s2.hot_path_async and not s2.review_on_gate and not s2.copilot_enabled


def test_quick_routes_follow_fast_order_and_skip_empty_models():
    s = Settings(mock_llm=False, api_keys={"gemini": "g-test", "claude": "c-test", "openai": "o-test"})
    s.fast_provider = "claude"
    llm = LLMClient(s)
    routes = llm.quick_routes()
    assert routes[0] == ("claude", "claude-haiku-5-5") and ("gemini", "gemini-3.8-flash") in routes
    assert all(p != "openai" for p, _ in routes)  # OpenAI 경량 모델은 지정하지 않으면 쓰지 않는다


def test_normalize_messages_alternates_and_starts_with_user():
    msgs = normalize_messages([{"role": "assistant", "content": "안내"}, {"role": "user", "content": "a"},
                               {"role": "user", "content": "b"}, {"role": "assistant", "content": "c"}, {"role": "user", "content": ""}])
    roles = [m["role"] for m in msgs]
    assert roles[0] == "user" and all(roles[i] != roles[i + 1] for i in range(len(roles) - 1))
    assert "a" in msgs[0]["content"] and "b" in msgs[0]["content"]


def test_quick_text_returns_text_and_team_usage():
    s = Settings(mock_llm=False, api_keys={"gemini": "g-test"})
    llm = LLMClient(s)

    async def fake_once(p, m, system, prompt, max_tokens, **kw):
        return "답", {"provider": p, "model": m, "input_tokens": 3, "output_tokens": 2}

    llm._quick_once = fake_once  # type: ignore[assignment]
    text, usage = asyncio.run(llm.quick_text("질문", system_prompt="시스템"))
    assert text == "답" and usage["billed_to"] == "team"


def test_stream_text_fast_falls_to_next_light_model_before_first_token():
    s = Settings(mock_llm=False, api_keys={"gemini": "g-test", "claude": "c-test"})
    llm = LLMClient(s)
    tried: list[str] = []

    async def fake_stream(p, m, system, msgs, tools, max_tokens):
        tried.append(p)
        if p == "gemini":
            raise LLMError("503 high demand")
        yield {"type": "delta", "text": "안"}
        yield {"type": "delta", "text": "녕"}
        yield {"type": "done", "usage": {"provider": p, "model": m}}

    llm._stream_once = fake_stream  # type: ignore[assignment]

    async def collect():
        return [e async for e in llm.stream_text(tier="fast", system_prompt="s", messages=[{"role": "user", "content": "hi"}])]

    evs = asyncio.run(collect())
    assert tried == ["gemini", "claude"]
    assert "".join(e["text"] for e in evs if e["type"] == "delta") == "안녕"
    done = evs[-1]
    assert done["type"] == "done" and done["usage"]["billed_to"] == "team" and done["usage"]["tier"] == "fast"


def test_stream_text_without_team_key_raises():
    llm = LLMClient(Settings(mock_llm=False, api_keys={}))

    async def run():
        async for _ in llm.stream_text(tier="fast", messages=[{"role": "user", "content": "x"}]):
            pass

    with pytest.raises(LLMError):
        asyncio.run(run())


def test_mock_stream_text_calls_tool_then_answers():
    llm = MockLLMClient()

    async def collect(msgs, tools):
        return [e async for e in llm.stream_text(tier="fast", messages=msgs, tools=tools)]

    first = asyncio.run(collect([{"role": "user", "content": "긴급업무 화면으로 이동해줘"}], TOOLS))
    assert first[0] == {"type": "tool_call", "name": "navigate_to", "arguments": {"route": "urgent", "reason": "긴급업무 화면으로 이동해줘"}}
    after = asyncio.run(collect([{"role": "user", "content": "[도구 결과]\n이동했습니다."}], TOOLS))
    assert "".join(e.get("text", "") for e in after).startswith("[MOCK 코파일럿] 이동했습니다.")


# ---------------------------------------------------------------- Fast 라우터
def _event(msg: str = "회로 검토해줘", pid: str = "p_fast") -> IncomingEvent:
    return IncomingEvent(event_id=f"e_{pid}", project_id=pid, thread_id="t1", source="web",
                         actor=Actor(id="web_lead", name="팀장", role="lead"), message=msg)


def test_router_uses_fast_tier_then_falls_back(settings):
    eng = make_engine(settings)
    project = eng.bb.get_project("p_fast", "Fast 과제")
    calls: list[str] = []
    orig = eng.llm.fast_structured

    async def spy(system, user, schema):
        calls.append("fast")
        return await orig(system, user, schema)

    eng.llm.fast_structured = spy  # type: ignore[assignment]
    plan, usage = asyncio.run(eng.router.route(project, _event()))
    assert calls == ["fast"] and usage.get("billed_to") == "team" and usage.get("tier") == "fast"

    async def boom(system, user, schema):
        raise LLMError("timeout")

    eng.llm.fast_structured = boom  # type: ignore[assignment]
    n = len([c for c in eng.llm.calls if c.get("kind") == "structured"])
    plan2, _ = asyncio.run(eng.router.route(project, _event()))
    assert plan2.intent_summary and len([c for c in eng.llm.calls if c.get("kind") == "structured"]) == n + 1


def test_router_skips_fast_when_quick_budget_exhausted(settings):
    settings.quick_daily_limit_usd = 0  # 즉답(팀 공용 Fast) 한도 0 = 끔
    eng = make_engine(settings)
    assert eng.router.use_fast() is False
    settings.quick_daily_limit_usd = 5
    settings.router_tier = "balanced"
    assert eng.router.use_fast() is False


# ---------------------------------------------------------------- Hot path 비동기 · Review-on-Gate
def test_hot_path_async_does_not_wait_for_context_sidecar(settings):
    eng = make_engine(settings)
    gate = asyncio.Event()
    seen: list[str] = []

    async def slow_sidecar(event):
        seen.append("start")
        await gate.wait()
        seen.append("end")
        return []

    eng._context_sidecar = slow_sidecar  # type: ignore[assignment]

    async def run():
        res = await asyncio.wait_for(eng.handle_event(_event("안녕하세요", "p_hot")), 10)
        assert seen == ["start"]  # 본 요청은 기억 갱신을 기다리지 않는다
        gate.set()
        await asyncio.sleep(0.05)
        return res

    res = asyncio.run(run())
    assert res is not None and seen == ["start", "end"]


def test_hot_path_sync_mode_waits(settings):
    settings.hot_path_async = False
    eng = make_engine(settings)
    order: list[str] = []

    async def sidecar(event):
        order.append("sidecar")
        return []

    eng._context_sidecar = sidecar  # type: ignore[assignment]
    asyncio.run(eng.handle_event(_event("안녕하세요", "p_sync")))
    assert order == ["sidecar"]


def test_review_on_gate_skips_single_targeted_only():
    def plan(tier, agents):
        return TaskPlan(tier=tier, intent_summary="x", subtasks=[
            SubTask(task_id=f"t{i}", agent_id=a, instruction="i", require_llm_review=True) for i, a in enumerate(agents)])

    one = Engine.apply_review_on_gate(plan("tier1_targeted", ["hw_eng"]))
    assert one.subtasks[0].require_llm_review is False
    ppt = Engine.apply_review_on_gate(plan("tier1_targeted", ["ppt_builder"]))
    assert ppt.subtasks[0].require_llm_review is True  # 최종 산출물은 교차 리뷰 유지
    many = Engine.apply_review_on_gate(plan("tier1_targeted", ["hw_eng", "fw_eng"]))
    assert all(t.require_llm_review for t in many.subtasks)
    pb = Engine.apply_review_on_gate(plan("tier2_playbook", ["hw_eng"]))
    assert pb.subtasks[0].require_llm_review is True


# ---------------------------------------------------------------- 의도 규칙 (폴백 · 모의 공용)
@pytest.mark.parametrize("msg,tool,extra", [
    ("팀장님께 결과 메일 써줘", "draft_email", {}),
    ("긴급업무 화면으로 이동해줘", "navigate_to", {"route": "urgent"}),
    ("일정 달력 열어줘", "navigate_to", {"route": "calendar"}),
    ("긴급업무 등록: 시료 분석 취합", "manage_urgent_task", {"action": "create"}),
    ("진행 중인 긴급업무 알려줘", "manage_urgent_task", {"action": "list"}),
    ("지연된 병목 알려줘", "manage_bottleneck", {"action": "list"}),
    ("병목 해소 처리해줘", "manage_bottleneck", {"action": "resolve"}),
    ("계획 일정 일주일 미뤄줘", "update_project_plan", {}),
    ("이번 주 PPT 보고서 만들어줘", "generate_report_or_ppt", {"format": "ppt"}),
    ("마이크로니들 최신 동향 조사해줘", "run_quick_research", {"depth": "quick"}),
    ("VCSEL 데이터시트 어디 있어?", "search_workspace", {}),
])
def test_detect_intent(msg, tool, extra):
    name, args = detect_intent(msg)
    assert name == tool and name in TOOL_NAMES
    for k, v in extra.items():
        assert args[k] == v


def test_detect_intent_small_talk_is_none():
    assert detect_intent("안녕") is None and detect_intent("") is None


def test_tools_are_eight_with_json_schema():
    # Engine 3.3.0: 9번째 도구 ask_clarification 추가 (기존 8개는 그대로 유지)
    assert set(TOOL_NAMES) >= {
        "navigate_to", "search_workspace", "draft_email", "run_quick_research", "generate_report_or_ppt",
        "update_project_plan", "manage_urgent_task", "manage_bottleneck"} and len(TOOLS) >= 8
    for t in TOOLS:
        assert t["parameters"]["type"] == "object" and t["description"]


# ---------------------------------------------------------------- 도구 단위 (RBAC)
def _ctx(**kw) -> CopilotCtx:
    perms = set(kw.pop("perms", []))
    hidden = set(kw.pop("hidden", []))
    base = dict(email=KIM, role="member", can=lambda k: k in perms, visible=lambda pid: pid not in hidden,
                projects=[{"project_id": "p_a", "project_name": "VCSEL 패치"}])
    base.update(kw)
    return CopilotCtx(**base)


def test_tool_rbac_and_no_send(settings):
    eng = make_engine(settings)
    cp = Copilot(eng)
    run = lambda ctx, name, args, view=None: asyncio.run(cp.run_tool(ctx, name, args, view or {}))  # noqa: E731

    assert not run(_ctx(), "navigate_to", {"route": "improve", "reason": "x"}).ok  # 팀원은 개선·관제 불가
    assert run(_ctx(role="lead"), "navigate_to", {"route": "improve", "reason": "x"}).ok
    hid = run(_ctx(hidden={"p_secret"}), "navigate_to", {"route": "project", "project_id": "p_secret", "reason": "x"})
    assert not hid.ok and not hid.events  # 볼 수 없는 과제는 열지 않는다
    nav = run(_ctx(), "navigate_to", {"route": "project", "project_id": "p_a", "tab": "flow", "highlight_id": "h1", "reason": "x"})
    assert nav.events[0]["data"] == {"type": "navigate", "route": "project", "project_id": "p_a", "tab": "flow", "highlight_id": "h1"}

    mail = run(_ctx(), "draft_email", {"context_type": "general", "instruction": "결과 보고"}, {"project_id": "p_a"})
    assert mail.events[0]["data"]["type"] == "open_mail_draft" and mail.events[0]["data"]["init"]["context_id"] == "p_a"
    assert "발송했습니다" not in mail.summary  # 초안만 연다

    assert not run(_ctx(), "manage_bottleneck", {"action": "list"}).ok  # 일정 열람 권한 필요
    cr = run(_ctx(perms={"view_milestones_meetings"}), "manage_bottleneck", {"action": "create", "title": "시료 지연"})
    assert not cr.ok  # 보고 권한 필요
    cr2 = run(_ctx(perms={"view_milestones_meetings", "report_bottlenecks"}), "manage_bottleneck",
              {"action": "create", "title": "시료 지연"}, {"project_id": "p_a"})
    act = cr2.events[0]["data"]
    assert act["type"] == "confirm_action" and act["path"] == "/api/bottlenecks" and act["body"]["project_id"] == "p_a"
    assert eng.bottlenecks.list() == []  # 확인 버튼 전에는 아무것도 만들지 않는다

    ut = run(_ctx(), "manage_urgent_task", {"action": "create", "raw_text": "샘플 취합"})
    assert ut.events[0]["data"]["path"] == "/api/urgent-tasks" and eng.urgent.list() == []

    deep = run(_ctx(), "run_quick_research", {"topic": "LED 마스크", "depth": "deep", "project_id": "p_a"})
    assert not deep.ok  # AI 작업 지시 권한(run_commands) 필요


def test_tool_starts_background_job_with_permission(settings):
    eng = make_engine(settings)
    started: list[tuple[str, str]] = []

    async def start(pid, msg):
        started.append((pid, msg))
        return {"status": "started", "thread_id": "web_1"}

    ctx = _ctx(perms={"run_commands"}, start_command=start)
    res = asyncio.run(Copilot(eng).run_tool(ctx, "generate_report_or_ppt", {"format": "ppt", "instruction": "주간 보고"},
                                            {"project_id": "p_a"}))
    assert started and started[0][0] == "p_a" and "PPT" in started[0][1]
    assert res.events[0]["event"] == "background_job" and res.events[0]["data"]["status"] == "running"


# ---------------------------------------------------------------- API (SSE)
@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="kim", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_copilot_chat_streams_tool_then_answer(client):
    r = client.post("/api/copilot/chat", json={"message": "긴급업무 화면으로 이동해줘", "view_context": {"route": "home"}}, headers=KIM_H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert r.headers.get("cache-control") == "no-cache"
    evs = sse_events(r.text)
    kinds = [e for e, _ in evs]
    assert kinds[0] == "status" and kinds[-1] == "done" and "delta" in kinds
    nav = [d for e, d in evs if e == "client_action"]
    assert nav == [{"type": "navigate", "route": "urgent"}]
    done = evs[-1][1]
    assert done["tools"] == ["navigate_to"] and 1 <= len(done["followups"]) <= 3 and done["mode"] == "llm"
    assert "cost_usd" not in json.dumps(evs)


def test_copilot_mail_opens_draft_only(client):
    mail = client.engine.mail
    if mail is not None:
        def no_send(*a, **k):
            raise AssertionError("코파일럿은 메일을 보내지 않는다")
        for name in ("send_draft", "send", "send_mail"):
            if hasattr(mail, name):
                setattr(mail, name, no_send)
    evs = sse_events(client.post("/api/copilot/chat", json={"message": "팀장님께 결과 메일 써줘", "view_context": {"route": "home"}},
                                 headers=KIM_H).text)
    acts = [d for e, d in evs if e == "client_action"]
    assert acts and acts[0]["type"] == "open_mail_draft"


def test_copilot_drops_hidden_project_context_and_denies_improve(client):
    client.engine.ops.set_project_private("p_hidden", True)
    seen: list[str] = []
    orig = client.engine.llm.stream_text

    def spy(**kw):
        seen.append(kw["system_prompt"])
        return orig(**kw)

    client.engine.llm.stream_text = spy  # type: ignore[assignment]
    evs = sse_events(client.post("/api/copilot/chat", json={"message": "개선 화면 열어줘",
                                                             "view_context": {"route": "project", "project_id": "p_hidden"}},
                                 headers=KIM_H).text)
    assert "p_hidden" not in seen[0]  # 볼 수 없는 과제 맥락은 모델에 넘기지 않는다
    assert not [d for e, d in evs if e == "client_action"]
    assert "권한" in "".join(d.get("text", "") for e, d in evs if e == "delta")


def test_copilot_rules_fallback_when_budget_exhausted(client):
    client.engine.settings.quick_daily_limit_usd = 0
    n = len(client.engine.llm.calls)
    evs = sse_events(client.post("/api/copilot/chat", json={"message": "긴급업무 등록: 시료 분석 취합", "view_context": {"route": "urgent"}},
                                 headers=KIM_H).text)
    assert len(client.engine.llm.calls) == n  # 모델을 부르지 않는다
    acts = [d for e, d in evs if e == "client_action"]
    assert acts[0]["type"] == "confirm_action" and acts[0]["method"] == "POST" and acts[0]["path"] == "/api/urgent-tasks"
    assert evs[-1][1]["mode"] == "rules" and evs[-1][1]["budget"] == "quick_off"
    small = sse_events(client.post("/api/copilot/chat", json={"message": "안녕", "view_context": {"route": "home"}}, headers=KIM_H).text)
    assert "한도 설정" in "".join(d.get("text", "") for e, d in small if e == "delta")
    assert small[-1][1]["recovery"] == "quick_off"


def test_copilot_distinguishes_empty_and_interrupted_model_stream(client, monkeypatch):
    async def silent(**kwargs):
        yield {"type": "done", "usage": {}}

    def events():
        return sse_events(client.post("/api/copilot/chat", headers=KIM_H,
                                      json={"message": "안녕", "view_context": {"route": "home"}}).text)

    monkeypatch.setattr(client.engine.llm, "stream_text", silent)
    blank = events()
    assert blank[-1][1]["recovery"] == "model_empty"
    assert "답변 본문" in "".join(d.get("text", "") for e, d in blank if e == "delta")

    async def interrupted(**kwargs):
        yield {"type": "delta", "text": "먼저 받은 내용"}
        raise TimeoutError("private provider error")

    monkeypatch.setattr(client.engine.llm, "stream_text", interrupted)
    partial = events()
    assert any(e == "delta" and d["text"] == "먼저 받은 내용" for e, d in partial)
    assert any(e == "error" and "도중에 끊겼습니다" in d["message"] for e, d in partial)
    assert "private provider error" not in str(partial)


def test_copilot_confirm_paths_are_existing_endpoints(client):
    # 확인 버튼이 부르는 경로는 기존 REST 엔드포인트 (권한 · 감사 로그 그대로)
    r = client.post("/api/urgent-tasks", json={"raw_text": "시료 분석 결과 취합"}, headers=KIM_H)
    assert r.status_code == 200
    tid = r.json()["id"]
    evs = sse_events(client.post("/api/copilot/chat", json={"message": "긴급업무 완료 처리해줘", "view_context": {"route": "urgent"}},
                                 headers=KIM_H).text)
    act = [d for e, d in evs if e == "client_action"][0]
    assert act == {**act, "type": "confirm_action", "method": "PATCH", "path": f"/api/urgent-tasks/{tid}", "body": {"status": "done"}}
    ts = read("api/client.ts")
    for pat in (r"/^\/api\/urgent-tasks$/", r"/^\/api\/urgent-tasks\/[\w-]+$/", r"/^\/api\/bottlenecks$/", r"/^\/api\/bottlenecks\/[\w-]+\/resolve$/"):
        assert pat in ts
    assert re.fullmatch(r"/api/urgent-tasks/[\w-]+", act["path"])


def test_copilot_requires_active_account_and_message(client):
    assert client.post("/api/copilot/chat", json={"message": "  ", "view_context": {}}, headers=KIM_H).status_code == 400
    p = client.get("/api/copilot/proactive?route=home", headers=KIM_H)
    assert p.status_code == 200 and "items" in p.json() and p.json()["copilot_enabled"] is True


def test_copilot_cost_recorded_under_quick_limit(client):
    from core.quick_ask import AGENT_ID

    client.post("/api/copilot/chat", json={"message": "긴급업무 화면으로 이동해줘", "view_context": {"route": "home"}}, headers=KIM_H)
    evs = client.engine.telemetry.list_events("", limit=50)
    assert any(e.get("agent_id") == AGENT_ID and e.get("message") == "코파일럿" for e in evs)


# ---------------------------------------------------------------- 화면
def test_global_copilot_ui():
    gc = read("components/GlobalCopilot.tsx")
    app = read("App.tsx")
    assert "<GlobalCopilot" in app and not (SRC / "components" / "FloatingAssistant.tsx").exists()
    assert '(e.ctrlKey || e.metaKey)' in gc and 'e.key.toLowerCase() === "k"' in gc  # Ctrl/Cmd+K
    assert "useVisualViewport(" in gc and "keyboardHeight" in gc  # 모바일 하단 시트 · 가상 키보드
    assert "setDocked(" in gc and "copilotDock" in gc  # 작은 카드 ↔ 오른쪽 도킹
    assert "copilotConfirmAllowed(a)" in gc and "api.copilotConfirm(a)" in gc  # 확인 버튼 후 기존 API
    assert "flashHighlight(" in gc and "requestProjectTab(" in gc
    assert "view_context" in gc and "currentProjectView(projectId)" in gc
    assert "isComposing" in gc  # 한글 조합 중 Enter 오발송 방지
    pw = read("pages/ProjectWorkspace.tsx")
    assert "takePendingTab(projectId)" in pw and "reportProjectView(projectId, sub)" in pw
    for rel in ("components/UrgentTaskPanel.tsx", "components/InspectorDrawer.tsx", "components/Workspace.tsx"):
        assert "data-hl=" in read(rel), rel
    css = read("index.css")
    assert ".copilot-hl" in css and "html[data-copilot-dock]" in css
    ts = read("api/client.ts")
    assert "export function parseSseChunk" in ts and '"/api/copilot/chat"' in ts and "/api/copilot/proactive" in ts
