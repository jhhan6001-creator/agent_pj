"""v0.4: 텔레메트리·이벤트 버스, 학습 규칙 주입, FastAPI 지휘통제실, HTTP MCP 토큰 인증, blackboard MCP."""
from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app, pipeline_graph, spec_diff
from core.event_bus import EventBus
from core.mcp_client import MCPGateway, port_open, server_url
from core.schemas import Actor, IncomingEvent, PoCCharter, SummaryCard
from core.telemetry import Telemetry, cost_usd, domains_for_agent
from mcp_servers.blackboard_server import BlackboardService
from mcp_servers.http_runner import build_http_app

from .conftest import make_engine

POC_MSG = "홈뷰티 RF 리프팅 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 8주"


def _event(project_id: str, msg: str = POC_MSG, thread: str = "cli_t1") -> IncomingEvent:
    return IncomingEvent(event_id=f"e_{time.time_ns()}", project_id=project_id, thread_id=thread, source="cli",
                         actor=Actor(id="u1", name="팀장", role="lead"), message=msg)


# ------------------------------------------------------------------ 텔레메트리
def test_cost_table():
    assert cost_usd("claude", "claude-sonnet-5-5", 1_000_000, 0) == pytest.approx(2.0)
    assert cost_usd("claude", "claude-opus-5-5", 0, 1_000_000) == pytest.approx(20.0)
    assert cost_usd("gemini", "gemini-3.1-pro-preview", 1_000_000, 1_000_000) == pytest.approx(14.0)
    assert cost_usd("claude", "mock:claude-sonnet-5-5", 10_000, 10_000) == 0.0
    assert cost_usd("python", "rules", 10, 10) == 0.0


def test_rules_lifecycle_and_prompt(tmp_path):
    t = Telemetry(tmp_path / "bb.db")
    r = t.add_rule("hw", "RF 전극 온도 42도 이하", "p1")
    assert r["status"] == "proposed" and t.rules_prompt() == ""  # v0.62: pending → proposed
    t.set_rule_status(r["rule_id"], "approved")
    t.add_rule("fw", "FW 는 워치독 필수", status="approved")
    hw_prompt = t.rules_prompt(domains_for_agent("hw_eng"))
    assert "42도" in hw_prompt and "워치독" not in hw_prompt
    assert "42도" not in t.rules_prompt(domains_for_agent("researcher"))
    assert "워치독" in t.rules_prompt(None)
    with pytest.raises(ValueError):
        t.add_rule("hw", "  ")
    t.close()


async def test_event_bus_broadcast_and_store(tmp_path):
    t = Telemetry(tmp_path / "bb.db")
    bus = EventBus(t)
    q = bus.subscribe()
    ev = await bus.publish({"run_id": "r1", "project_id": "p", "agent_id": "hw_eng", "status": "running",
                            "provider": "claude", "model": "claude-sonnet-5-5", "input_tokens": 1000, "output_tokens": 100})
    got = q.get_nowait()
    assert got["id"] == ev["id"] and got["cost_usd"] > 0
    bus.broadcast({"type": "progress", "message": "hi"})
    assert q.get_nowait()["type"] == "progress"
    assert t.list_events("p")[0]["status"] == "running"
    bus.unsubscribe(q)
    assert bus.subscriber_count == 0


# ------------------------------------------------------------------ 엔진 이벤트 발행
async def test_engine_publishes_pipeline_events(settings):
    engine = make_engine(settings)
    q = engine.events.subscribe()
    res = await engine.handle_event(_event("p1"))
    assert res.kind == "gate"
    run = engine.telemetry.latest_run("p1")
    assert run["status"] == "gate" and run["playbook_id"] == "pb_poc_proposal"
    assert engine.bb.get_project("p1").pending_human_gate["run_id"] == run["run_id"]
    events = engine.telemetry.list_events("p1", run_id=run["run_id"], limit=500)
    statuses = {(e["agent_id"], e["status"]) for e in events}
    assert ("router", "passed") in statuses and ("human_gate", "waiting") in statuses
    assert ("researcher", "running") in statuses and ("researcher", "passed") in statuses
    assert any(e["agent_id"] == "reviewer" for e in events)
    assert all(e["cost_usd"] == 0 for e in events)  # 모의 LLM 은 0달러
    kinds = set()
    while not q.empty():
        kinds.add(q.get_nowait()["type"])
    assert {"execution", "progress"} <= kinds

    graph = pipeline_graph(run, events)
    ids = {n["id"] for n in graph["nodes"]}
    assert {"router", "reviewer", "human_gate"} <= ids and len(graph["edges"]) >= 4
    assert next(n for n in graph["nodes"] if n["id"] == "human_gate")["data"]["status"] == "waiting"

    # 승인 → PPT 실행은 새 run, Router 는 '이어서' 로 표시
    res2 = await engine.resume_after_gate("p1")
    assert res2.kind == "completed"
    run2 = engine.telemetry.latest_run("p1")
    g2 = pipeline_graph(run2, engine.telemetry.list_events("p1", run_id=run2["run_id"]))
    assert next(n for n in g2["nodes"] if n["id"] == "router")["data"]["status"] == "passed"
    await engine.close()


async def test_rejected_review_publishes_rejected(settings):
    engine = make_engine(settings, reject_first=1)
    await engine.handle_event(_event("p2"))
    events = engine.telemetry.list_events("p2", limit=500)
    assert any(e["status"] == "rejected" and e["agent_id"] == "reviewer" for e in events)
    await engine.close()


async def test_approved_rules_injected_into_prompts(settings):
    engine = make_engine(settings)
    r = engine.telemetry.add_rule("hw", "RF 전극 표면 온도는 42℃ 이하", status="approved")
    assert "42℃" in engine.runner.system_prompt("hw_eng")
    assert "42℃" not in engine.runner.system_prompt("researcher")
    assert "42℃" in engine.reviewer.system_prompt()
    engine.telemetry.set_rule_status(r["rule_id"], "archived")
    assert "42℃" not in engine.runner.system_prompt("hw_eng")
    await engine.close()


async def test_rerun_task(settings):
    engine = make_engine(settings)
    await engine.handle_event(_event("p3"))
    run = engine.telemetry.latest_run("p3")
    task_id = run["plan"]["subtasks"][-1]["task_id"]
    res = await engine.rerun_task("p3", run["run_id"], task_id)
    assert res.kind == "completed" and len(res.artifacts) == 1
    await engine.close()


# ------------------------------------------------------------------ 스펙 비교
def test_spec_diff_statuses():
    charter = PoCCharter(proto_budget_krw=10_000_000, target_demo_weeks=8, success_kpis={"피부온도_℃": 42})
    cards = {
        "hw": SummaryCard(headline="h", key_findings=["a"], key_metrics={"est_proto_cost_krw": 15_000_000, "피부온도_℃": 42}),
        "me": SummaryCard(headline="m", key_findings=["a"], key_metrics={"시제품_비용": "1100만원"}),
        "prd": SummaryCard(headline="p", key_findings=["a"], key_metrics={"검증_주차": "9주", "참고": 3}),
    }
    d = spec_diff(charter, cards, {"hw": "HW Eng"})
    by = {(r["artifact_type"], r["metric"]): r["status"] for r in d["rows"]}
    assert by[("hw", "est_proto_cost_krw")] == "CONFLICT"
    assert by[("me", "시제품_비용")] == "WARNING"
    assert by[("prd", "검증_주차")] == "WARNING"
    assert by[("hw", "피부온도_℃")] == "OK"
    assert d["other_metrics"][0]["metric"] == "참고"


# ------------------------------------------------------------------ FastAPI
class FakeSlack:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.closed: list[str] = []
        self.results: list[str] = []

    def can_notify(self, project_id: str, thread_id: str) -> bool:
        return not thread_id.startswith(("cli", "web"))

    async def notify(self, project_id: str, thread_id: str, text: str) -> None:
        self.sent.append((project_id, thread_id, text))

    def progress_for(self, project_id: str, thread_id: str) -> Any:
        return None

    async def post_engine_result(self, project_id: str, thread_id: str, result: Any) -> None:
        self.results.append(result.kind)

    async def close_gate_message(self, project_id: str, gate: dict, label: str) -> None:
        self.closed.append(label)


def _wait(client: TestClient, pid: str, cond, timeout: float = 30) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        ps = {p["project_id"]: p for p in client.get("/api/projects").json()}
        if pid in ps and cond(ps[pid]):
            return ps[pid]
        time.sleep(0.2)
    raise AssertionError("timeout")


def test_api_end_to_end_with_slack_notify(settings):
    engine = make_engine(settings)
    slack = FakeSlack()
    app = create_app(engine, slack)
    with TestClient(app) as client:
        assert client.get("/api/health").json()["ok"]
        with client.websocket_connect("/ws/events") as ws:
            assert ws.receive_json()["type"] == "hello"
            # Slack 스레드에서 시작된 과제를 흉내 낸다
            r = client.post("/api/projects/C0123ABCD/command", json={"message": POC_MSG, "project_name": "RF"})
            assert r.status_code == 200
            # 감사·활동 기록의 도착 순서와 무관하게 이 지시의 실제 진행 이벤트까지 확인한다.
            events = []
            while True:
                event = ws.receive_json()
                if event.get("project_id") != "C0123ABCD":
                    continue
                events.append(event)
                if event["type"] in ("progress", "execution", "result"):
                    break
            assert events[-1]["type"] in ("progress", "execution")
            assert [e["action"] for e in events if e["type"] == "audit"] == ["지시"]
            activities = [e["activity"] for e in events if e["type"] == "team_activity"]
            assert [(a["source"], a["action_type"]) for a in activities] == [("dashboard", "command")]
        p = _wait(client, "C0123ABCD", lambda p: p["signal"] == "gate_waiting" and not p["busy"])
        assert p["gate_kind"] == "ppt_approval"
        # 웹 지시 스레드는 Slack 알림 대상이 아니므로, 게이트 스레드를 Slack 스레드로 바꿔서 승인 알림을 확인
        engine.set_gate_meta("C0123ABCD", thread_id="1733.0001", slack_ts="1733.0009")

        pipe = client.get("/api/projects/C0123ABCD/pipeline").json()
        assert pipe["run"]["status"] == "gate" and len(pipe["nodes"]) >= 5
        diff = client.get("/api/projects/C0123ABCD/spec-diff").json()
        assert diff["charter"]["proto_budget_krw"] == 20_000_000 and diff["rows"]

        r = client.post("/api/projects/C0123ABCD/gate/approve")
        # Platform 1.21: 응답 시점에는 전송 전이므로 slack_notified 는 거짓, 알림 기록은 queued
        assert r.status_code == 200 and r.json()["slack_notified"] is False
        notice_id = r.json()["slack_delivery"]["id"]
        assert r.json()["slack_delivery"]["status"] == "queued"
        _wait(client, "C0123ABCD", lambda p: p["signal"] == "ok" and not p["busy"])
        deadline = time.time() + 10
        while not slack.results and time.time() < deadline:
            time.sleep(0.1)
        assert [(pid, tid) for pid, tid, text in slack.sent if "대시보드에서 승인했습니다" in text] == [
            ("C0123ABCD", "1733.0001")
        ]
        assert slack.closed and slack.results == ["completed"]
        sent = client.get("/api/projects/C0123ABCD/notifications?status=sent").json()["items"]
        assert notice_id in [n["id"] for n in sent]

        arts = client.get("/api/projects/C0123ABCD/artifacts").json()
        assert arts["pptx"] and arts["pptx"]["url"].startswith("/static/workspace/")
        assert client.get(arts["pptx"]["url"]).status_code == 200
        assert client.get("/static/workspace/%2E%2E/%2E%2E/etc/passwd").status_code == 404
        assert client.get("/static/workspace/..%2F..%2Fetc%2Fpasswd").status_code == 404
        assert client.post("/api/projects/C0123ABCD/gate/approve").status_code == 409

        r = client.put("/api/projects/C0123ABCD/charter", json={"proto_budget_krw": 15_000_000})
        assert r.json()["changed"] == {"proto_budget_krw": 15_000_000}
        assert r.json()["slack_notified"] is True

        rule = client.post("/api/rules", json={"domain": "hw", "rule_text": "전극 42℃ 이하"}).json()
        assert client.post(f"/api/rules/{rule['rule_id']}/approve").json()["status"] == "approved"
        assert client.get("/api/rules?status=approved").json()[0]["rule_id"] == rule["rule_id"]
        assert client.post("/api/rules/nope/approve").status_code == 404

        costs = client.get("/api/telemetry/costs").json()
        assert costs["by_model"] and costs["total_cost_usd"] == 0
        assert client.get("/api/rag/documents").status_code == 200
        assert client.get("/api/projects/nope/spec-diff").status_code == 404
        assert client.get("/").status_code == 200


def test_api_web_command_does_not_notify_slack(settings):
    engine = make_engine(settings)
    slack = FakeSlack()
    with TestClient(create_app(engine, slack)) as client:
        client.post("/api/projects/webp/command", json={"message": POC_MSG})
        _wait(client, "webp", lambda p: p["signal"] == "gate_waiting" and not p["busy"])
        r = client.post("/api/projects/webp/gate/approve")
        assert r.json()["slack_notified"] is False
        _wait(client, "webp", lambda p: p["signal"] == "ok" and not p["busy"])
        assert slack.sent == []


# ------------------------------------------------------------------ HTTP MCP / blackboard
def test_lead_token_middleware():
    from mcp_servers import compute_excel_server

    app = build_http_app(compute_excel_server.mcp, "secret-1")
    with TestClient(app) as client:
        assert client.post("/mcp", json={}).status_code == 401
        assert client.post("/mcp", json={}, headers={"X-Lead-Token": "wrong"}).status_code == 401
        r = client.post("/mcp", headers={"X-Lead-Token": "secret-1", "Accept": "application/json, text/event-stream"},
                        json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                              "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "t", "version": "1"}}})
        assert r.status_code == 200


async def test_blackboard_service(settings):
    engine = make_engine(settings)
    await engine.handle_event(_event("bp1"))
    svc = BlackboardService(settings)
    projects = svc.list_active_projects()
    assert projects[0]["project_id"] == "bp1" and projects[0]["signal"] == "gate_waiting"
    rule = svc.propose_learned_rule("weird", "새 교훈", "bp1")
    assert rule["domain"] == "general" and rule["status"] == "proposed"
    assert svc.list_learned_rules("pending")[0]["rule_id"] == rule["rule_id"]  # 옛 이름도 받아 줌
    assert isinstance(svc.get_project_escalations("bp1"), list)
    await engine.close()


async def test_gateway_inprocess_blackboard_and_rag_docs(settings):
    from core.llm_clients import MockLLMClient

    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    res = await gw.call("blackboard", "propose_learned_rule", {"domain": "fw", "rule_text": "워치독 필수"})
    assert res["status"] == "proposed"
    assert await gw.list_documents() == []
    await gw.close()


def test_auto_transport_url_and_port(settings):
    settings.mcp_base_port = 18901
    assert server_url(settings, "blackboard") == "http://127.0.0.1:18905/mcp"
    assert port_open("127.0.0.1", 18901) is False
    gw = MCPGateway(settings, transport="auto")
    gw._client("compute")
    assert gw.server_transport["compute"] == "stdio"


def test_antigravity_config_merge(tmp_path, settings):
    import json

    from scripts.start_mcp_servers import write_antigravity_config

    settings.lead_mcp_token = "tok-123"
    path = tmp_path / "mcp_config.json"
    path.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
    write_antigravity_config(settings, path, merge=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "other" in data["mcpServers"]
    assert data["mcpServers"]["rd_blackboard"] == {"serverUrl": "http://127.0.0.1:8005/mcp",
                                                   "headers": {"X-Lead-Token": "tok-123"}}
    assert (tmp_path / "mcp_config.json.bak").exists()
