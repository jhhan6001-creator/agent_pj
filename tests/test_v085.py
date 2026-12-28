"""v0.85: 병목·지연 보고 · 일정 달력 피드 · 공용 자산 권한 · 개인 구독 워커(eztem-worker) 1순위 라우팅."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from core.api_server import create_app
from core.bottlenecks import BottleneckStore, inline_tag, parse_bottleneck_report, parse_korean_date
from core.db_v085_migration import SCHEMA_VERSION, check, migrate
from core.llm_clients import LLMClient, requester_scope, system_scope
from core.worker_hub import WorkerHub, WorkerPrefs

from .conftest import make_engine

from core.bottlenecks import _today as _seoul_today  # 서버가 쓰는 오늘(서울)과 같은 날로 계산한다

ROOT = Path(__file__).resolve().parent.parent
CHAN = "C0BOTTLE01"
LEAD = "lead@example.com"
MEMBER = "kim@example.com"
MEMBER_H = {"X-Dev-Role": "member"}


# ------------------------------------------------------------------ 마이그레이션
def test_migration_creates_bottleneck_tables_and_is_idempotent(tmp_path):
    db = tmp_path / "blackboard.db"
    sqlite3.connect(db).close()
    res = migrate(db)
    assert res["changed"] and res["to_version"] == SCHEMA_VERSION == 10
    assert {"project_bottlenecks", "worker_prefs"} <= set(res["created_tables"])
    assert migrate(db)["changed"] is False
    info = check(db)
    assert info["version"] == 10 and not info["missing_tables"]
    r = __import__("subprocess").run([sys.executable, str(ROOT / "scripts" / "migrate_v085.py"), "--check"],
                                     capture_output=True, text=True, encoding="utf-8",
                                     env={**__import__("os").environ, "DATA_DIR": str(tmp_path), "RD_AX_ENV": "test"})
    assert r.returncode == 0, r.stderr


# ------------------------------------------------------------------ 자연어 파서
def test_korean_date_and_report_parser():
    today = date(2026, 12, 11)  # 금요일
    assert parse_korean_date("다음 주 화요일까지", today) == "2026-12-15"
    assert parse_korean_date("이번 주 금요일", today) == "2026-12-11"
    assert parse_korean_date("12/20 예상", today) == "2026-12-20"
    assert parse_korean_date("1월 5일", today) == "2027-01-05"
    assert parse_korean_date("D-3", today) == "2026-12-14"
    assert parse_korean_date("3일 뒤 회신", today) == "2026-12-14"
    assert parse_korean_date("내일", today) == "2026-12-12"
    assert parse_korean_date("미정", today) == ""
    p = parse_bottleneck_report("병목 보고: 기구개발팀 도면 전달 지연으로 목업 조립이 다음 주 화요일까지 밀릴 예정", today)
    assert p["category"] == "cross_team" and p["counterparty"] == "기구개발팀"
    assert p["expected_resolve_date"] == "2026-12-15" and "목업 조립" in p["impact_summary"]
    assert p["title"] == "기구개발팀 도면 전달 지연"
    assert parse_bottleneck_report("외주 PCB 업체 견적 회신 대기", today)["category"] == "vendor"
    assert parse_bottleneck_report("OO전자 샘플 입고 지연 D-5", today)["category"] == "parts"
    assert parse_bottleneck_report("팀장 결재 대기로 발주 보류", today)["category"] == "approval"


def test_bottleneck_store_days_overdue_and_tag(tmp_path):
    store = BottleneckStore(tmp_path / "bb.db")
    five_ago = (_seoul_today() - timedelta(days=5)).isoformat()
    a = store.create(project_id=CHAN, title="기구설계 도면 지연", counterparty="기구개발팀", reported_at=five_ago,
                     expected_resolve_date=(_seoul_today() - timedelta(days=1)).isoformat())
    b = store.create(project_id=CHAN, title="PCB 견적 회신 대기", category="vendor")
    assert a["d_label"] == "D+5" and a["overdue"] and a["alert"] == "red"
    assert b["d_label"] == "D+0" and not b["overdue"]
    rows = store.list(project_id=CHAN, statuses=("open", "escalated"))
    assert [r["id"] for r in rows] == [a["id"], b["id"]]  # 지연 경과일 큰 순
    assert inline_tag(rows) == "병목 2건 (기구설계 도면 지연 D+5)"
    s = store.summary()
    assert s["open"] == 2 and s["overdue"] == 1
    assert {c["category"]: c["count"] for c in s["by_category"]}["vendor"] == 1
    with pytest.raises(ValueError):
        store.create(project_id=CHAN, title="x", category="nope")
    done = store.resolve(a["id"], "도면 수령")
    assert done["status"] == "resolved" and done["resolved_at"] and not done["overdue"]
    assert len(store.list(statuses=("open",))) == 1
    reopened = store.update(a["id"], status="open")
    assert reopened["resolved_at"] == ""


# ------------------------------------------------------------------ API: 병목 · 달력 · 권한
def test_bottleneck_api_calendar_feed_and_member_permissions(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.bb.get_project(CHAN, "RF 리프팅 PoC")
    engine.ax.set_lifecycle(CHAN, "ACTIVE")
    ms = engine.ops.upsert_item(item_type="milestone", project_id=CHAN, title="1차 목업 조립",
                                due_date=(_seoul_today() + timedelta(days=3)).isoformat())
    engine.ops.upsert_item(item_type="meeting", project_id=CHAN, title="기구 협의", due_date=_seoul_today().isoformat())
    app = create_app(engine)
    with TestClient(app) as c:
        parsed = c.post("/api/bottlenecks/parse", json={"text": "외주 PCB 업체 견적 회신 대기 12/30"}, headers=MEMBER_H).json()
        assert parsed["category"] == "vendor"
        # 팀원도 병목 보고 가능
        r = c.post("/api/bottlenecks", json={"project_id": CHAN, "title": "기구설계 도면 전달 지연",
                                             "category": "cross_team", "counterparty": "기구개발팀",
                                             "reported_at": (_seoul_today() - timedelta(days=4)).isoformat(),
                                             "expected_resolve_date": (_seoul_today() + timedelta(days=2)).isoformat()},
                   headers=MEMBER_H)
        assert r.status_code == 200, r.text
        bn = r.json()
        assert bn["d_label"] == "D+4" and bn["project_name"] == "RF 리프팅 PoC"
        lst = c.get("/api/bottlenecks").json()
        assert lst["summary"]["open"] == 1 and lst["items"][0]["id"] == bn["id"] and lst["can_report"]
        p = next(x for x in c.get("/api/projects").json() if x["project_id"] == CHAN)
        assert p["bottleneck_count"] == 1 and p["bottleneck_tag"] == "병목 1건 (기구설계 도면 지연 D+4)"
        # 팀장 개입 요청 → 빨간 강조
        esc = c.patch(f"/api/bottlenecks/{bn['id']}", json={"status": "escalated"}, headers=MEMBER_H).json()
        assert esc["status"] == "escalated" and esc["alert"] == "red"
        # 달력 피드: 마일스톤 + 미팅 + 병목 구간
        start = (_seoul_today() - timedelta(days=30)).isoformat()
        end = (_seoul_today() + timedelta(days=30)).isoformat()
        cal = c.get(f"/api/calendar/events?start={start}&end={end}").json()
        kinds = {e["extendedProps"]["kind"] for e in cal["events"]}
        assert kinds == {"milestone", "meeting", "bottleneck"}
        bev = next(e for e in cal["events"] if e["extendedProps"]["kind"] == "bottleneck")
        assert bev["start"] == (_seoul_today() - timedelta(days=4)).isoformat()
        assert bev["end"] == (_seoul_today() + timedelta(days=3)).isoformat()  # 예정일 포함 (end 는 다음날)
        mev = next(e for e in cal["events"] if e["extendedProps"]["kind"] == "milestone")
        assert mev["editable"] is True
        only_bn = c.get(f"/api/calendar/events?start={start}&end={end}&layers=bottleneck").json()
        assert {e["extendedProps"]["kind"] for e in only_bn["events"]} == {"bottleneck"}
        # 팀원은 마일스톤 드래그 불가 (편집 권한 없음)
        mcal = c.get(f"/api/calendar/events?start={start}&end={end}", headers=MEMBER_H).json()
        assert not mcal["can_edit"] and not any(e["editable"] for e in mcal["events"])
        # 마일스톤 드래그 앤 드롭 = PATCH due_date
        new_due = (_seoul_today() + timedelta(days=7)).isoformat()
        assert c.patch(f"/api/milestones/{ms['id']}", json={"due_date": new_due}).json()["due_date"] == new_due
        assert c.patch(f"/api/milestones/{ms['id']}", json={"due_date": new_due}, headers=MEMBER_H).status_code == 403
        # 해소 (팀원 가능), 삭제는 팀장만
        res = c.post(f"/api/bottlenecks/{bn['id']}/resolve", json={"feedback": "도면 수령"}, headers=MEMBER_H).json()
        assert res["status"] == "resolved" and res["resolution_note"] == "도면 수령"
        assert c.get("/api/bottlenecks").json()["summary"]["open"] == 0
        assert len(c.get("/api/bottlenecks?status=all").json()["items"]) == 1
        cal = c.get("/api/calendar/events", params={"start": start, "end": end}).json()
        assert {e["extendedProps"]["kind"] for e in cal["events"]} == {"milestone", "meeting"}
        assert c.delete(f"/api/bottlenecks/{bn['id']}", headers=MEMBER_H).status_code == 403
        assert c.delete(f"/api/bottlenecks/{bn['id']}").status_code == 200
        assert c.post("/api/bottlenecks", json={"project_id": CHAN, "title": ""}).status_code == 400


def test_shared_assets_member_can_view_and_propose_lead_confirms(settings):
    engine = make_engine(settings)
    engine.bb.get_project(CHAN, "RF 리프팅 PoC")
    app = create_app(engine)
    with TestClient(app) as c:
        # 팀원: 설계·검토 기준 제안 O, 확정/수정/삭제 X
        r = c.post("/api/rules", json={"domain": "hw", "rule_text": "RF 전극 표면 온도는 42℃ 이하"}, headers=MEMBER_H)
        assert r.status_code == 200
        rid = r.json()["rule_id"]
        assert c.post(f"/api/rules/{rid}/approve", headers=MEMBER_H).status_code == 403
        assert c.put(f"/api/rules/{rid}", json={"rule_text": "x"}, headers=MEMBER_H).status_code == 403
        assert c.delete(f"/api/rules/{rid}", headers=MEMBER_H).status_code == 403
        assert any(x["rule_id"] == rid for x in c.get("/api/rules", headers=MEMBER_H).json())
        # 팀장: 수정 · 확정 · 삭제
        assert c.put(f"/api/rules/{rid}", json={"rule_text": "RF 전극 표면 온도는 41℃ 이하"}).json()["rule_text"].endswith("41℃ 이하")
        assert c.post(f"/api/rules/{rid}/approve").json()["status"] == "approved"
        assert c.delete(f"/api/rules/{rid}").json()["ok"]
        # 표준 레퍼런스 과제: 팀원 열람 O, 지정 X
        g = c.get("/api/golden-cases", headers=MEMBER_H)
        assert g.status_code == 200 and g.json()["can_manage"] is False
        assert c.post(f"/api/projects/{CHAN}/golden", json={"key_lessons": "x"}, headers=MEMBER_H).status_code == 403
        me = c.get("/api/auth/me", headers=MEMBER_H).json()
        assert me["permissions"]["propose_rules"] and me["permissions"]["report_bottlenecks"]
        assert not me["permissions"]["manage_rules"]


# ------------------------------------------------------------------ Slack 병목 보고
def test_slack_bottleneck_report_creates_row_and_card(settings):
    from adapters.slack_app import BOTTLENECK_WORDS, SlackAdapter, bottleneck_blocks

    engine = make_engine(settings)
    engine.bb.get_project(CHAN, "RF 리프팅 PoC")
    assert BOTTLENECK_WORDS.match("병목 보고: 기구개발팀 도면 지연")
    assert BOTTLENECK_WORDS.match("병목: 부품 수급 지연")
    assert not BOTTLENECK_WORDS.match("병목 분석해줘")
    posted: list[dict] = []

    class FakeClient:
        async def chat_postMessage(self, **kw):
            posted.append(kw)
            return {"ok": True, "ts": "1.1"}

        async def users_info(self, user):
            return {"user": {"real_name": "김연구", "profile": {}}}

    adapter = SlackAdapter.__new__(SlackAdapter)
    adapter.engine = engine
    adapter.settings = settings
    adapter._name_cache = {}
    adapter._user_name = lambda client, u: asyncio.sleep(0, "김연구")  # type: ignore[assignment]
    row = asyncio.run(adapter.report_bottleneck(FakeClient(), CHAN, "1.0", "U0KIM",
                                                "병목 보고: 기구개발팀 도면 전달 지연으로 목업 조립이 다음 주 화요일까지 밀릴 예정"))
    assert row and row["category"] == "cross_team" and row["counterparty"] == "기구개발팀" and row["source"] == "slack"
    assert row["expected_resolve_date"]
    blocks = posted[0]["blocks"]
    actions = next(b for b in blocks if b["type"] == "actions")["elements"]
    assert {a["action_id"] for a in actions} >= {"bottleneck_resolve", "bottleneck_escalate"}
    assert all(a.get("value") == row["id"] for a in actions if a["action_id"] != "bottleneck_view")
    resolved = bottleneck_blocks({**row, "status": "resolved"})
    assert not any(b["type"] == "actions" for b in resolved)


# ------------------------------------------------------------------ 워커 허브 · 1순위 라우팅
class _Out(BaseModel):
    answer: str
    score: int


class FakeHub:
    def __init__(self, text: str = "구독 응답", fail: bool = False):
        self.text, self.fail, self.calls = text, fail, []

    def available(self, email: str) -> bool:
        return email == MEMBER

    def mark_dead(self, email: str, seconds: float = 0) -> None:
        pass

    async def run(self, email, *, system, prompt, provider="", model="", timeout_s=None, project_id=""):
        self.calls.append({"email": email, "system": system, "prompt": prompt, "provider": provider})
        if self.fail:
            raise RuntimeError("워커 연결이 끊어졌습니다.")
        return self.text, {"provider": "worker", "model": "codex-subscription", "input_tokens": 0,
                           "output_tokens": 0, "engine": "codex", "via": "worker"}


def test_llm_client_routes_requester_to_worker_first(settings):
    client = LLMClient(settings)
    hub = FakeHub()
    client.workers = hub
    with requester_scope(MEMBER):
        text, usage = asyncio.run(client.generate_text("claude", "claude-sonnet-5-5", "sys", "hello"))
    assert text == "구독 응답" and usage["provider"] == "worker" and usage["billed_to"] == MEMBER
    hub.text = '```json\n{"answer": "ok", "score": 3}\n```'
    with requester_scope(MEMBER):
        out, usage = asyncio.run(client.generate_structured("openai", "gpt-5.5", "sys", "q", _Out))
    assert out.score == 3 and "JSON Schema" in hub.calls[-1]["prompt"] and hub.calls[-1]["provider"] == "openai"
    # 시스템 백그라운드 작업 · 워커 없는 팀원은 워커를 건너뛴다
    n = len(hub.calls)
    called: list[str] = []

    async def fake_text_once(self, p, m, s, u, t=0.3, api_key=None):
        called.append(p)
        return "팀 키 응답", {"provider": p, "model": m, "input_tokens": 1, "output_tokens": 1}

    settings.api_keys = {"claude": "sk-test"}
    LLMClient._text_once, orig = fake_text_once, LLMClient._text_once  # type: ignore[method-assign]
    try:
        with requester_scope(MEMBER), system_scope():
            text, usage = asyncio.run(client.generate_text("claude", "m", "s", "u"))
        assert text == "팀 키 응답" and usage["billed_to"] == "team" and len(hub.calls) == n
        with requester_scope("other@example.com"):
            assert asyncio.run(client.generate_text("claude", "m", "s", "u"))[0] == "팀 키 응답"
        # 워커 실패 → 팀 공용 키로 이어서
        hub.fail = True
        with requester_scope(MEMBER):
            text, usage = asyncio.run(client.generate_text("claude", "m", "s", "u"))
        assert text == "팀 키 응답" and usage["billed_to"] == "team"
    finally:
        LLMClient._text_once = orig  # type: ignore[method-assign]


def test_worker_hub_engine_pick_and_prefs(tmp_path):
    prefs = WorkerPrefs(tmp_path / "bb.db")
    hub = WorkerHub(prefs=prefs)
    from core.worker_hub import WorkerConn

    async def send(obj):
        return None
    conn = WorkerConn(email=MEMBER, send=send, engines=["codex", "gemini"], default_engine="gemini")
    hub.register(conn)
    assert hub.available(MEMBER) and not hub.available(LEAD)
    assert hub.pick_engine(MEMBER, "openai") == "codex"    # 같은 회사 구독
    assert hub.pick_engine(MEMBER, "claude") == "gemini"   # v0.92: claude 요청 → 워커 기본 (GPT/Gemini)
    prefs.put(MEMBER, preferred_engine="gemini")
    assert hub.pick_engine(MEMBER, "openai") == "gemini"   # 대시보드에서 고른 엔진이 우선
    with pytest.raises(ValueError):
        prefs.put(MEMBER, preferred_engine="gpt")
    with pytest.raises(ValueError):
        prefs.put(MEMBER, preferred_engine="claude")
    prefs.put(MEMBER, enabled=False)
    assert not hub.available(MEMBER)
    prefs.put(MEMBER, enabled=True)
    st = hub.status(MEMBER)
    assert st["online"] and st["active_engine"] == "gemini" and st["engines"] == ["codex", "gemini"]
    hub.unregister(conn)
    assert not hub.available(MEMBER)


def test_worker_websocket_end_to_end_with_member_token(settings):
    """대시보드에서 워커 토큰 발급 → /ws/worker 접속(Bearer) → 팀원 요청 LLM 호출이 워커로 가고 결과가 돌아온다."""
    settings.lead_emails = (LEAD,)
    settings.require_cf_access = True  # Access 를 켜도 /ws/worker 는 개인 토큰으로 통과해야 한다
    engine = make_engine(settings)
    engine.ops.upsert_user(MEMBER, slack_user_id="U0KIM", display_name="김연구", role="member")
    app = create_app(engine)
    with TestClient(app) as c:
        tok = c.post("/api/me/worker/token", json={"label": "노트북"}).json()
        assert tok["token"].startswith("ezt_") and "--token " + tok["token"] in tok["command"]
        assert tok["server_url"] == "ws://127.0.0.1:8000/ws/worker"
        # 잘못된 토큰은 거부
        with pytest.raises(Exception):
            with c.websocket_connect("/ws/worker", headers={"Authorization": "Bearer ezt_wrong"}) as ws:
                ws.receive_json()
        tunnel = {"Authorization": f"Bearer {tok['token']}", "Cf-Ray": "abc", "Cf-Connecting-Ip": "1.2.3.4"}
        with c.websocket_connect("/ws/worker", headers=tunnel) as ws:
            ws.send_json({"type": "hello", "engines": ["claude", "codex", "gemini"], "default_engine": "claude",
                          "hostname": "PC-1"})
            welcome = ws.receive_json()
            assert welcome["type"] == "welcome" and welcome["email"] == LEAD
            st = c.get("/api/me/worker").json()
            # v0.92: hello 의 claude 는 서버가 걸러 낸다
            assert st["online"] and st["engines"] == ["codex", "gemini"] and st["active_engine"] == "codex"
            assert c.put("/api/me/worker", json={"preferred_engine": "gemini"}).json()["active_engine"] == "gemini"
            assert c.put("/api/me/worker", json={"preferred_engine": "claude"}).status_code == 400
            assert c.put("/api/me/worker", json={"preferred_engine": "codex"}).json()["active_engine"] == "codex"

            result: dict = {}

            def call() -> None:
                async def go():
                    with requester_scope(LEAD):
                        return await engine.workers.run(LEAD, system="sys", prompt="회로 검토해줘", provider="claude")
                fut = asyncio.run_coroutine_threadsafe(go(), app.state.loop)
                result["out"] = fut.result(20)

            # TestClient 의 이벤트 루프에서 hub.run 을 실행
            app.state.loop = c.portal.call(asyncio.get_running_loop)
            t = threading.Thread(target=call)
            t.start()
            job = ws.receive_json()
            while job["type"] != "job":
                job = ws.receive_json()
            assert job["engine"] == "codex" and job["prompt"] == "회로 검토해줘" and job["mcp_url"].endswith("/mcp")
            ws.send_json({"type": "event", "job_id": job["job_id"], "text": "분석 중"})
            ws.send_json({"type": "result", "job_id": job["job_id"], "engine": "codex", "text": "검토 결과: OK",
                          "duration_ms": 1200})
            t.join(20)
            text, usage = result["out"]
            assert text == "검토 결과: OK" and usage["provider"] == "worker" and usage["model"] == "codex-subscription"
        time.sleep(0.2)
        assert c.get("/api/me/worker").json()["online"] is False
        z = c.get("/api/me/worker/download")
        assert z.status_code == 200 and z.headers["content-type"] == "application/zip" and len(z.content) > 500


def test_worker_adapters_with_fake_cli(tmp_path):
    """가짜 codex / gemini 실행 파일로 어댑터 파싱 · stdin 전달 · 실패 처리 확인."""
    import importlib
    import importlib.util

    # 저장소 루트의 adapters(Slack) 패키지와 이름이 같아서 다른 이름으로 불러온다 (팀원 PC 에서는 worker 폴더만 쓴다)
    spec = importlib.util.spec_from_file_location("eztem_adapters", ROOT / "worker" / "adapters" / "__init__.py",
                                                  submodule_search_locations=[str(ROOT / "worker" / "adapters")])
    pkg = importlib.util.module_from_spec(spec)
    sys.modules["eztem_adapters"] = pkg
    spec.loader.exec_module(pkg)
    AdapterError = pkg.AdapterError
    CodexAdapter = importlib.import_module("eztem_adapters.codex_cli").CodexAdapter
    GeminiAdapter = importlib.import_module("eztem_adapters.gemini_cli").GeminiAdapter

    def fake(name: str, body: str) -> str:
        py = tmp_path / f"{name}.py"
        py.write_text(body, encoding="utf-8")
        if sys.platform == "win32":
            exe = tmp_path / f"{name}.cmd"
            exe.write_text(f'@"{sys.executable}" "{py}" %*\n', encoding="utf-8")
        else:
            exe = tmp_path / name
            exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n', encoding="utf-8")
            exe.chmod(0o755)
        return str(exe)

    # v0.92: Claude 어댑터는 비활성화 (「내 AI 연결」은 GPT · Gemini 전용)
    with pytest.raises(AdapterError):
        pkg.get_adapter("claude")
    assert not (ROOT / "worker" / "adapters" / "claude_cli.py").exists()
    events: list[str] = []

    async def on_ev(t: str) -> None:
        events.append(t)
    codex = fake("codex", "import sys\nargs = sys.argv\nsrc = sys.stdin.read()\n"
                 "p = args[args.index('-o') + 1]\nopen(p, 'w', encoding='utf-8').write('CODEX:' + str('<system_instructions>' in src))\n"
                 "print('working...')\n")
    assert asyncio.run(CodexAdapter(binary=codex).run("q", system="s", on_event=on_ev)) == "CODEX:True"
    assert "working..." in events
    gemini = fake("gemini", "import sys\nprint('GEM:' + sys.stdin.read().strip())\n")
    assert asyncio.run(GeminiAdapter(binary=gemini).run("안녕")) == "GEM:안녕"
    bad = fake("bad", "import sys\nsys.stderr.write('not logged in')\nsys.exit(3)\n")
    with pytest.raises(AdapterError, match="not logged in"):
        asyncio.run(GeminiAdapter(binary=bad).run("x"))
    slow = fake("slow", "import time\ntime.sleep(5)\n")
    with pytest.raises(AdapterError, match="초 안에"):
        asyncio.run(GeminiAdapter(binary=slow).run("x", timeout_s=0.5))
