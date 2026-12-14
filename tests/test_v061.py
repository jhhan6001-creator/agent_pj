"""v0.61: 안정화(SQLite WAL·재시도, Qdrant 단일 점유, PPT COM 락, 파일명 정제, LLM 재시도·타임아웃, 비용 차단기)
+ 사용편의(작업 중단/재시도, doctor, backup)."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.blackboard import Blackboard, safe_upload_name
from core.config import Settings
from core.db_utils import connect, db_transaction, journal_mode, retry_locked
from core.engine import Engine, EngineResult, friendly_error
from core.llm_clients import LLMClient, LLMError, MockLLMClient
from core.mcp_client import ANTIGRAVITY_NAMES, PORT_OFFSETS, SERVERS, server_port
from core.ppt_lock import PptLockTimeout, ppt_com_lock
from core.schemas import AgentOutputLLM, NamedValue, SummaryCardLLM
from core.telemetry import Telemetry

from .conftest import make_engine
from .test_v04 import POC_MSG, _event

ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ 2.2 SQLite WAL + busy_timeout + 재시도
def test_connect_applies_pragmas(tmp_path):
    conn = connect(tmp_path / "x.db")
    assert journal_mode(conn) == "wal"
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    conn.close()
    for cls in (Blackboard,):
        bb = cls(tmp_path / "bb.db", tmp_path / "ws")
        assert journal_mode(bb._conn) == "wal" and bb._conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        bb.close()
    t = Telemetry(tmp_path / "bb.db")
    assert t._conn.execute("PRAGMA synchronous").fetchone()[0] == 1
    t.close()


def test_retry_locked_backs_off_then_succeeds(monkeypatch):
    import core.db_utils as dbu

    monkeypatch.setattr(dbu, "RETRY_BASE_S", 0.0)
    calls = {"n": 0}

    @retry_locked
    def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"

    assert flaky() == "ok" and calls["n"] == 3

    @retry_locked
    def always() -> None:
        calls["n"] += 1
        raise sqlite3.OperationalError("database is locked")

    calls["n"] = 0
    with pytest.raises(sqlite3.OperationalError):
        always()
    assert calls["n"] == 4  # 1회 + 재시도 3회

    @retry_locked
    def other() -> None:
        calls["n"] += 1
        raise sqlite3.OperationalError("no such table: x")

    calls["n"] = 0
    with pytest.raises(sqlite3.OperationalError):
        other()
    assert calls["n"] == 1  # 잠금 오류가 아니면 재시도 안 함


def test_db_transaction_commit_and_rollback(tmp_path):
    conn = connect(tmp_path / "t.db")
    conn.execute("CREATE TABLE t (v INTEGER)")
    conn.commit()
    lock = threading.RLock()
    with db_transaction(conn, lock):
        conn.execute("INSERT INTO t VALUES (1)")
    with pytest.raises(RuntimeError):
        with db_transaction(conn, lock):
            conn.execute("INSERT INTO t VALUES (2)")
            raise RuntimeError("boom")
    assert [r[0] for r in conn.execute("SELECT v FROM t")] == [1]
    conn.close()


def test_concurrent_writers_from_many_connections(tmp_path):
    """본체 + MCP 서버처럼 여러 연결이 동시에 써도 database is locked 없이 모두 기록된다."""
    db = tmp_path / "bb.db"
    Telemetry(db).close()
    errors: list[BaseException] = []

    def writer(i: int) -> None:
        t = Telemetry(db)
        try:
            for k in range(40):
                t.record_event({"run_id": f"r{i}", "project_id": "p", "agent_id": "a", "status": "running",
                                "message": f"{i}-{k}"})
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            t.close()

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(6)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors
    t = Telemetry(db)
    assert len(t.list_events("p", limit=1000)) == 240
    t.close()


# ------------------------------------------------------------------ 2.1 rag_admin → rag_server 통합 / 포트
def test_ports_renumbered_and_rag_admin_merged():
    assert "rag_admin" not in SERVERS and "rd_rag_admin" not in ANTIGRAVITY_NAMES.values()
    s = Settings()
    ports = {name: server_port(s, name) for name in SERVERS}
    assert ports == {"rag": 8001, "ppt": 8002, "web": 8003, "compute": 8004, "blackboard": 8005,
                     "curator": 8006, "meeting": 8007, "lab": 8008}
    assert sorted(PORT_OFFSETS.values()) == list(range(8))
    assert not (ROOT / "mcp_servers" / "rag_admin_server.py").exists()
    example = json.loads((ROOT / ".agents" / "mcp_config.example.json").read_text(encoding="utf-8"))
    assert "rd_rag_admin" not in example["mcpServers"]
    assert example["mcpServers"]["rd_lab_data"]["serverUrl"].endswith(":8008/mcp")


def test_antigravity_writer_drops_retired_rag_admin(tmp_path):
    from scripts.start_mcp_servers import write_antigravity_config

    path = tmp_path / "mcp_config.json"
    path.write_text(json.dumps({"mcpServers": {"rd_rag_admin": {"serverUrl": "http://127.0.0.1:8007/mcp"},
                                               "other_tool": {"command": "x"}}}), encoding="utf-8")
    write_antigravity_config(Settings(), path, merge=True)
    servers = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]
    assert "rd_rag_admin" not in servers and "other_tool" in servers
    assert servers["rd_meeting_milestone"]["serverUrl"].endswith(":8007/mcp")


async def test_rag_server_exposes_cleanup_tools(settings, tmp_path):
    from core.mcp_client import MCPGateway

    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        doc = tmp_path / "IEC60335_spec.md"
        doc.write_text("# 규격\n\n표피 접촉 온도 상한", encoding="utf-8")
        await gw.ingest_document(str(doc), "company", "GLOBAL")
        stats = await gw.call("rag", "get_rag_category_stats", {})
        assert stats["total"]["docs"] == 1 and stats["sync"]["documents"] == 1
        docs = (await gw.call("rag", "list_rag_documents", {"tier": "company"}))["items"]  # v0.62 Envelope
        doc_id = docs[0]["doc_id"]
        assert (await gw.call("rag", "set_document_category", {"doc_id": doc_id, "category": "paper"}))["category"] == "paper"
        res = await gw.call("rag", "quarantine_or_delete_document", {"doc_id": doc_id, "action": "delete_permanent"})
        assert res["deleted_chunks"] >= 1
    finally:
        await gw.close()


# ------------------------------------------------------------------ 2.3 PowerPoint COM 전역 락
def test_ppt_lock_serializes_threads(tmp_path):
    active = {"n": 0, "max": 0}
    guard = threading.Lock()

    def job() -> None:
        with ppt_com_lock(tmp_path, timeout=10):
            with guard:
                active["n"] += 1
                active["max"] = max(active["max"], active["n"])
            time.sleep(0.05)
            with guard:
                active["n"] -= 1

    threads = [threading.Thread(target=job) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert active["max"] == 1


def test_ppt_lock_is_cross_process(tmp_path):
    code = (
        "import sys, time; sys.path.insert(0, sys.argv[1]);"
        "from pathlib import Path; from core.ppt_lock import ppt_com_lock;"
        "cm = ppt_com_lock(Path(sys.argv[2])); cm.__enter__(); print('locked', flush=True); time.sleep(3)"
    )
    proc = subprocess.Popen([sys.executable, "-c", code, str(ROOT), str(tmp_path)], stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "locked"
        with pytest.raises(PptLockTimeout):
            with ppt_com_lock(tmp_path, timeout=0.6):
                pass
    finally:
        proc.wait(timeout=10)
    with ppt_com_lock(tmp_path, timeout=2):  # 다른 프로세스가 끝나면 바로 얻는다
        pass


def test_com_session_always_uninitializes():
    from core.ppt_lock import com_session

    class FakeCom:
        def __init__(self):
            self.calls: list[str] = []

        def CoInitialize(self):  # noqa: N802
            self.calls.append("init")

        def CoUninitialize(self):  # noqa: N802
            self.calls.append("uninit")

    com = FakeCom()
    with pytest.raises(RuntimeError):
        with com_session(com):
            raise RuntimeError("PowerPoint 오류")
    assert com.calls == ["init", "uninit"]


# ------------------------------------------------------------------ 2.4 한글·특수문자 파일명
def test_safe_upload_name():
    name = safe_upload_name("RF 리프팅 (최종) v2 #3.PDF")
    prefix, rest = name.split("_", 1)
    assert len(prefix) == 8 and rest == "RF_리프팅_최종_v2_3.pdf"
    assert safe_upload_name("../../etc\\passwd").split("_", 1)[1] == "passwd"
    assert safe_upload_name('a<b>:"c|?*.pptx').endswith("a_b_c.pptx")
    assert safe_upload_name("").split("_", 1)[1] == "file"
    assert len(safe_upload_name("가" * 300 + ".pdf")) <= 80


def test_upload_original_name_kept_in_db(settings):
    engine = make_engine(settings)
    engine.ops.record_upload(stored_name="ab12cd34_회의록.pdf", original_name="회의록 (최종).pdf", project_id="C1")
    assert engine.ops.original_name("ab12cd34_회의록.pdf") == "회의록 (최종).pdf"
    assert engine.ops.original_name("unknown.pdf") == "unknown.pdf"


# ------------------------------------------------------------------ 2.5 LLM 재시도 · 타임아웃
def _out() -> AgentOutputLLM:
    return AgentOutputLLM(report_markdown="# r\n" + "내용 " * 60,
                          summary=SummaryCardLLM(headline="h", key_findings=["a"], key_metrics=[NamedValue(name="x", value="1")]))


class _SlowClient(LLMClient):
    def __init__(self, settings: Settings, slow_times: int):
        super().__init__(settings)
        self.slow_times = slow_times
        self.calls: list[str] = []

    async def _structured_once(self, provider, model, system_prompt, user_prompt, response_schema):
        self.calls.append(provider)
        if self.slow_times > 0:
            self.slow_times -= 1
            await asyncio.sleep(5)
        return _out(), {"provider": provider, "model": model, "input_tokens": 1, "output_tokens": 1}


async def test_llm_timeout_is_retried():
    s = Settings(api_keys={"claude": "k", "gemini": "", "openai": ""}, llm_retry_base_s=0.0, llm_max_retries=3,
                 llm_timeout_s=0.05)
    c = _SlowClient(s, slow_times=2)
    started = time.monotonic()
    _, usage = await c.generate_structured("claude", "claude-x", "s", "u", AgentOutputLLM)
    assert c.calls == ["claude"] * 3 and usage["provider"] == "claude"
    assert time.monotonic() - started < 2


async def test_llm_timeout_exhausted_raises_llm_error():
    s = Settings(api_keys={"claude": "k", "gemini": "", "openai": ""}, llm_retry_base_s=0.0, llm_max_retries=1,
                 llm_timeout_s=0.02)
    c = _SlowClient(s, slow_times=10)
    with pytest.raises(LLMError, match="timeout|시간"):
        await c.generate_structured("claude", "claude-x", "s", "u", AgentOutputLLM)
    assert c.calls == ["claude", "claude"]


def test_backoff_schedule_is_2_4_8():
    from tenacity import wait_exponential

    w = wait_exponential(multiplier=2.0, exp_base=2, max=60)

    class _S:
        def __init__(self, n):
            self.attempt_number = n

    assert [w(_S(n)) for n in (1, 2, 3)] == [2, 4, 8]


def test_friendly_error_messages():
    assert friendly_error("gemini 503 UNAVAILABLE overloaded") == "Gemini API 일시 지연(서버 과부하)"
    assert "시간 초과" in friendly_error("structured 호출이 90초 안에 끝나지 않았습니다 (timeout) gemini")
    assert "크레딧" in friendly_error("openai insufficient_quota")
    assert "429" in friendly_error("claude rate limit 429")
    assert friendly_error("rag.search_knowledge 호출 실패: x") == "도구 서버(MCP) 연결 실패"


# ------------------------------------------------------------------ 2.5 일일 비용 차단기
async def test_daily_cost_breaker_blocks_and_alerts_once(settings):
    settings.daily_cost_limit_usd = 1.0
    engine = make_engine(settings)
    alerts: list[tuple[str, str, str]] = []

    async def alert(pid: str, tid: str, text: str) -> None:
        alerts.append((pid, tid, text))

    engine.alert_fn = alert
    res = await engine.handle_event(_event("pA", "RF 기전 기술 조사 해줘"))
    assert res.kind == "completed"  # 모의 LLM 은 비용 0
    engine.telemetry.record_event({"run_id": "r0", "project_id": "pX", "agent_id": "a", "status": "passed",
                                   "provider": "claude", "model": "claude-sonnet-5-5", "cost_usd": 1.5})
    assert engine.telemetry.today_cost_usd() == pytest.approx(1.5)
    q = engine.events.subscribe()
    res = await engine.handle_event(_event("pA", "RF 기전 기술 조사 다시 해줘"))
    assert res.kind == "blocked" and "DAILY_COST_LIMIT_USD" in res.message
    res2 = await engine.handle_event(_event("pB", "다른 과제 조사"))
    assert res2.kind == "blocked"
    await asyncio.sleep(0.05)
    assert len(alerts) == 1 and "$1.50" in alerts[0][2]  # DM 은 하루 1번
    assert any(e.get("type") == "cost_limit" for e in [q.get_nowait() for _ in range(q.qsize())])
    # 어제 비용은 오늘 한도에 포함되지 않는다
    t = engine.telemetry
    with t._lock, t._conn:
        t._conn.execute("UPDATE execution_events SET created_at = ? WHERE run_id = 'r0'",
                        ((datetime.now().astimezone() - timedelta(days=1, hours=1)).isoformat(),))
    assert t.today_cost_usd() == 0.0
    assert (await engine.handle_event(_event("pA", "RF 기전 기술 조사 해줘"))).kind == "completed"
    settings.daily_cost_limit_usd = 0  # 0 = 끔
    assert engine.budget_block("pA") is None
    await engine.close()


# ------------------------------------------------------------------ 3.1 작업 중단 / 이 단계부터 재시도
async def test_cancel_running_dag_then_retry_resumes(settings):
    engine = Engine(settings, llm=MockLLMClient(delay=0.15))
    task = asyncio.create_task(engine.handle_event(_event("pC", POC_MSG)))
    for _ in range(200):
        await asyncio.sleep(0.02)
        if engine.active_run("pC"):
            break
    run_id = engine.active_run("pC")
    assert run_id
    await asyncio.sleep(0.4)
    assert engine.cancel("pC")["ok"]
    res = await task
    assert res.kind == "cancelled" and res.run_id == run_id
    assert engine.telemetry.get_run(run_id)["status"] == "cancelled"
    assert engine.active_run("pC") is None and not engine.is_busy("pC")
    assert not engine.cancel("pC")["ok"]
    statuses = {e["task_id"]: e["status"] for e in engine.telemetry.list_events("pC", run_id=run_id) if e["task_id"]}
    assert "cancelled" in statuses.values()

    engine.llm.delay = 0.0
    res2 = await engine.retry_run("pC", run_id)
    assert res2.kind in ("gate", "completed")
    assert engine.telemetry.latest_run("pC")["run_id"] != run_id
    await engine.close()


async def test_failed_step_has_friendly_message_and_retry_reuses_done_steps(settings):
    engine = make_engine(settings)
    original = engine.runner.run
    calls: list[str] = []
    fail = {"strategist": 1}

    async def flaky(agent_id, *a, **kw):
        calls.append(agent_id)
        if fail.get(agent_id):
            fail[agent_id] -= 1
            raise LLMError("모든 제공사 호출 실패 (마지막 오류: gemini 503 UNAVAILABLE)")
        return await original(agent_id, *a, **kw)

    engine.runner.run = flaky
    res = await engine.handle_event(_event("pD", POC_MSG))
    assert res.kind == "error" and res.run_id and "이 단계부터 재시도" in res.message
    assert "Gemini API 일시 지연" in res.message and res.failed_step
    first_calls = list(calls)
    calls.clear()
    res2 = await engine.retry_run("pD", res.run_id)
    assert res2.kind == "gate"
    # 실패 전에 통과한 단계(researcher)는 다시 부르지 않고, 실패한 단계(strategist)부터 이어서 실행
    assert first_calls == ["researcher", "strategist"]
    assert calls[0] == "strategist" and "researcher" not in calls
    await engine.close()


def test_api_cancel_and_retry_endpoints(settings):
    engine = make_engine(settings)
    app = create_app(engine)
    with TestClient(app) as client:
        assert client.post("/api/projects/pX/cancel").status_code == 409
        assert client.post("/api/projects/pX/runs/nope/retry").status_code == 404
        engine.bb.get_project("pX")
        assert "active_run_id" in client.get("/api/projects").json()[0]


# ------------------------------------------------------------------ Slack: 중단 버튼 · 재시도 버튼 · 팀장 DM
class _Client:
    def __init__(self):
        self.posts: list[dict[str, Any]] = []
        self.updates: list[dict[str, Any]] = []

    async def chat_postMessage(self, **kw):
        self.posts.append(kw)
        return {"ts": f"9.{len(self.posts)}"}

    async def chat_update(self, **kw):
        self.updates.append(kw)
        return {"ok": True}

    async def users_info(self, user):
        return {"user": {"name": user}}

    async def files_upload_v2(self, **kw):  # Engine 2.4 부터 회로도 SVG/PNG 도 올린다
        self.uploads = getattr(self, "uploads", []) + [kw]
        return {"ok": True, "files": []}

    async def conversations_info(self, channel):
        return {"channel": {"name": "rf"}}


async def test_slack_progress_has_stop_button_and_retry_flow(settings):
    from adapters.slack_app import SlackAdapter, progress_blocks, retry_blocks

    settings.slack_bot_token, settings.slack_app_token = "xoxb-test", "xapp-test"
    engine = make_engine(settings)
    adapter = SlackAdapter(settings, engine=engine)
    client = _Client()
    prog = adapter._progress(client, "C0RF", "1.0")
    await prog("🔄 [Router] 요청 분석 중...")
    assert client.posts[0]["blocks"][1]["elements"][0]["action_id"] == "run_cancel"
    await prog.close()
    assert len(client.updates[-1]["blocks"]) == 1  # 끝나면 버튼 제거
    assert len(progress_blocks("x", "C", "1", running=False)) == 1

    err = EngineResult("error", "❌ 실패", "C0RF", "1.0", run_id="run_1")
    rb = retry_blocks(err)
    assert rb[0]["elements"][0]["action_id"] == "run_retry"
    assert json.loads(rb[0]["elements"][0]["value"])["run_id"] == "run_1"
    assert retry_blocks(EngineResult("completed", "ok", "C0RF", run_id="r")) == []

    async def ack(**kw):
        pass

    # 실행 중인 작업이 없을 때 중단 버튼
    value = json.dumps({"project_id": "C0RF", "thread_id": "1.0"})
    await adapter._run_cancel(ack, {"actions": [{"value": value}], "channel": {"id": "C0RF"}, "user": {"id": "U1"}}, client)
    assert "실행 중인 에이전트 작업이 없습니다" in client.posts[-1]["text"]

    # 실패 → 재시도 버튼
    original = engine.runner.run
    fail = {"researcher": 1}

    async def flaky(agent_id, *a, **kw):
        if fail.get(agent_id):
            fail[agent_id] -= 1
            raise LLMError("timeout gemini")
        return await original(agent_id, *a, **kw)

    engine.runner.run = flaky
    res = await engine.handle_event(_event("C0RF", "RF 기전 기술 조사 해줘", thread="1.0"))
    assert res.kind == "error"
    await adapter.post_result(client, "C0RF", "1.0", res)
    assert client.posts[-1]["blocks"][0]["elements"][0]["action_id"] == "run_retry"
    rv = client.posts[-1]["blocks"][0]["elements"][0]["value"]
    await adapter._run_retry(ack, {"actions": [{"value": rv}], "channel": {"id": "C0RF"}, "user": {"id": "U1"},
                                   "message": {"ts": "9.9"}}, client)
    assert any("완료" in (p.get("text") or "") for p in client.posts[-3:])
    await engine.close()


async def test_slack_alert_leads_dm(settings):
    from adapters.slack_app import SlackAdapter

    settings.slack_bot_token, settings.slack_app_token = "xoxb-test", "xapp-test"
    settings.lead_slack_user_ids = ("ULEAD1",)
    engine = make_engine(settings)
    engine.ops.upsert_user("boss@example.com", slack_user_id="ULEAD2", role="lead")
    adapter = SlackAdapter(settings, engine=engine)
    assert engine.alert_fn == adapter.alert_leads
    sent: list[dict[str, Any]] = []

    class C:
        async def chat_postMessage(self, **kw):
            sent.append(kw)

    adapter.app._async_client = C()  # type: ignore[attr-defined]
    await adapter.alert_leads("C0RF", "1.0", "⛔ 비용")
    assert [s["channel"] for s in sent] == ["ULEAD1", "ULEAD2"]
    await engine.close()


# ------------------------------------------------------------------ 3.3 일일 백업
def test_backup_vacuum_into_and_prune(settings, tmp_path):
    from scripts.backup import list_backups, prune, run_backup

    settings.backup_dir = tmp_path / "bk"
    engine = make_engine(settings)
    engine.bb.get_project("C0RF", "RF 리프팅")
    engine.telemetry.record_event({"run_id": "r", "project_id": "C0RF", "agent_id": "a", "status": "passed"})
    qdir = Path(settings.qdrant_path) / "collection" / "rd"
    qdir.mkdir(parents=True)
    q = sqlite3.connect(qdir / "storage.sqlite")
    q.execute("CREATE TABLE points (id TEXT)")
    q.execute("INSERT INTO points VALUES ('p1')")
    q.commit()
    q.close()
    (Path(settings.qdrant_path) / ".lock").write_text("x", encoding="utf-8")
    (settings.workspace_dir / "C0RF" / "inputs").mkdir(parents=True)
    (settings.workspace_dir / "C0RF" / "inputs" / "회의록.md").write_text("한글", encoding="utf-8")

    res = run_backup(settings)  # 본체가 DB 를 연 상태에서도 VACUUM INTO 로 스냅샷
    target = Path(res["target"])
    assert target.name.startswith("rd-ax_") and target.exists()
    with sqlite3.connect(target / "blackboard.db") as b:
        assert b.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 1
        assert b.execute("SELECT COUNT(*) FROM execution_events").fetchone()[0] == 1
    with sqlite3.connect(target / "qdrant_local" / "collection" / "rd" / "storage.sqlite") as b:
        assert b.execute("SELECT id FROM points").fetchone()[0] == "p1"
    assert not (target / "qdrant_local" / ".lock").exists()
    assert (target / "workspace" / "C0RF" / "inputs" / "회의록.md").read_text(encoding="utf-8") == "한글"
    assert json.loads((target / "backup_manifest.json").read_text(encoding="utf-8"))["items"]["blackboard.db"]["method"] \
        == "VACUUM INTO"
    second = Path(run_backup(settings)["target"])  # 같은 날 두 번째는 시각이 붙는다
    assert second != target and second.exists()

    old = settings.backup_dir / "rd-ax_2020-01-01"
    old.mkdir()
    assert prune(settings.backup_dir, 14) == ["rd-ax_2020-01-01"] and not old.exists()
    assert len(list_backups(settings.backup_dir)) == 2


# ------------------------------------------------------------------ 3.2 자가 진단
def test_doctor_runs_and_reports(tmp_path, monkeypatch):
    from scripts import doctor

    for key in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN",
                "LEAD_MCP_TOKEN", "BACKUP_DIR", "DATA_DIR", "WORKSPACE_DIR", "DASHBOARD_PORT", "MCP_BASE_PORT"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text("\n".join([
        "GEMINI_API_KEY=g", "ANTHROPIC_API_KEY=a", "OPENAI_API_KEY=o",
        "SLACK_BOT_TOKEN=xoxb-1", "SLACK_APP_TOKEN=xapp-1", "LEAD_MCP_TOKEN=very-secret-token",
        f"DATA_DIR={tmp_path / 'data'}", f"WORKSPACE_DIR={tmp_path / 'ws'}", f"BACKUP_DIR={tmp_path / 'bk'}",
        "DASHBOARD_PORT=18000", "MCP_BASE_PORT=18001",
    ]), encoding="utf-8")
    Blackboard(tmp_path / "data" / "blackboard.db", tmp_path / "ws").close()
    d = doctor.Doctor(str(env), quick=True)
    results = d.run()
    by = {r.name: r for r in results}
    assert by["Python 버전"].status == "OK" and by["필수 패키지"].status == "OK"
    assert by["LLM API 키"].status == "OK" and by["Slack 토큰"].status == "OK" and by["LEAD_MCP_TOKEN"].status == "OK"
    assert by["SQLite WAL"].status == "OK" and by["qdrant_local 쓰기"].status == "OK"
    assert by["workspace 한글 파일명"].status == "OK"
    assert any(n.startswith("포트 18001~18008") and r.status == "OK" for n, r in by.items())
    assert not [r for r in results if r.status == "FAIL"]
    assert doctor.print_report(results) == 0
