"""Slack v0.9 흐름을 로컬 워커와 가짜 Slack API로 검증한다."""
from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pymupdf
import pytest

from adapters.slack_app import SlackAdapter
from adapters.slack_assistant import Draft
from core.api_server import create_app
from core.db_v085_migration import migrate as migrate_v085
from core.db_v09_migration import check, migrate
from core.worker_hub import WorkerConn
from worker.folder_bridge import DROP, IDEAS, MIRROR, PRIVATE, FolderBridge

from .conftest import make_engine

from core.bottlenecks import _today as _seoul_today  # 서버가 쓰는 오늘(서울)과 같은 날로 계산한다

CHANNEL = "C0EASYTEM09"
TEAM = "T0EASYTEM09"
ALICE = "U0ALICE09"
BOB = "U0BOB09"
ROOT_TS = "1796976000.123456"
REPLY_TS = "1796976001.123456"


class FakeStream:
    def __init__(self, slack, channel, thread_ts):
        self.slack = slack
        self.channel = channel
        self.thread_ts = thread_ts
        self.chunks = []

    async def append(self, *, markdown_text):
        self.chunks.append(markdown_text)
        self.slack.chunk_arrived.set()
        return {"ok": True}

    async def stop(self, *, markdown_text=None, blocks=None):
        if markdown_text:
            self.chunks.append(markdown_text)
        return await self.slack.chat_postMessage(
            channel=self.channel, thread_ts=self.thread_ts, text="".join(self.chunks), blocks=blocks,
        )


class FakeSlack:
    def __init__(self):
        self.posts = []
        self.streams = []
        self.chunk_arrived = asyncio.Event()
        self.uploads = []
        self.canvases_create = AsyncMock(return_value={"canvas_id": "F0CANVAS09"})
        self.canvases_access_set = AsyncMock()
        self.views_publish = AsyncMock()
        self.chat_postEphemeral = AsyncMock()
        self.chat_update = AsyncMock()

    async def chat_postMessage(self, **post):
        post["ts"] = f"1796976010.{len(self.posts):06d}"
        self.posts.append(post)
        return post

    def chat_stream(self, **args):
        self.streams.append(args)
        return FakeStream(self, args["channel"], args["thread_ts"])

    async def conversations_info(self, **_):
        return {"channel": {"name": "easytem_ax"}}

    async def users_info(self, *, user):
        return {"user": {"profile": {"real_name": {ALICE: "앨리스", BOB: "밥"}.get(user, user)}}}

    async def conversations_members(self, **_):
        return {"members": [ALICE, BOB]}

    async def files_getUploadURLExternal(self, **_):
        return {"file_id": "F0DROPPED09", "upload_url": "https://files.slack.com/upload"}

    async def files_completeUploadExternal(self, **kwargs):
        self.uploads.append(kwargs)
        return {"ok": True}


def setup_adapter(settings, *, mcp=False):
    settings.mcp_enabled = False
    settings.slack_main_channel_id = CHANNEL
    settings.slack_bot_token = "xoxb-test"
    settings.slack_app_token = "xapp-test"
    settings.lead_slack_user_ids = (ALICE,)
    engine = make_engine(settings)
    engine.ops.upsert_user("alice@example.test", slack_user_id=ALICE, role="lead")
    engine.ops.upsert_user("bob@example.test", slack_user_id=BOB, role="member")
    if mcp:
        engine.mcp = SimpleNamespace(
            search_knowledge=AsyncMock(return_value=[{"source_file": "team_rules.md", "text": "설계 기준"}]),
            ingest_document=AsyncMock(return_value={"summary": "테스트 PDF 요약", "chunks": 1}),
            close=AsyncMock(),
        )
    adapter = SlackAdapter(settings, engine)
    slack = FakeSlack()
    adapter.app._async_client = slack
    adapter.bot_user_id = "U0BOT09"
    adapter.team_id = TEAM
    return engine, adapter, slack


def listener(adapter, name):
    return next(item.ack_function for item in adapter.app._async_listeners if item.ack_function.__name__ == name)


def test_v09_migration_preserves_legacy_projects(tmp_path):
    db = tmp_path / "blackboard.db"
    migrate_v085(db)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO projects(project_id, data_json, updated_at) VALUES (?, '{}', '')",
            ("C0LEGACY99",),
        )
    result = migrate(db)
    assert result["from_version"] == 10 and result["changed"]
    assert Path(result["backup"]).is_file()
    assert check(db)["version"] == 11 and check(db)["missing_columns"] == []
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT project_id, main_channel_id, thread_ts, canvas_id FROM projects").fetchone() == (
            "C0LEGACY99", "", "", "",
        )
    assert not migrate(db)["changed"]


@pytest.mark.asyncio
async def test_thread_spark_and_cross_model_relay(settings, monkeypatch):
    engine, adapter, slack = setup_adapter(settings, mcp=True)
    pid = f"{CHANNEL}:{ROOT_TS}"
    await adapter._on_message({"channel": CHANNEL, "ts": ROOT_TS, "user": ALICE, "text": "RF 출력 개선"}, slack)
    await adapter._on_message({"channel": CHANNEL, "ts": REPLY_TS, "user": BOB, "text": "설계 변경 검토",
                               "thread_ts": ROOT_TS}, slack)
    assert not slack.posts
    assert engine.ax.lifecycle(pid) == "IDEA"
    assert not engine.bb.project_exists(CHANNEL)
    assert adapter.can_notify(pid, "web_idea") and adapter.slack_target(pid, REPLY_TS) == (CHANNEL, ROOT_TS)
    jobs = {}

    def connect(user, email, model, answer):
        async def send(job):
            jobs[user] = job
            engine.workers.on_message(conn, {"type": "chunk", "job_id": job["job_id"], "text": answer})
            await asyncio.wait_for(slack.chunk_arrived.wait(), 2)
            engine.workers.on_message(conn, {"type": "result", "job_id": job["job_id"], "text": answer})
        conn = WorkerConn(email=email, send=send, engines=[model])
        engine.workers.register(conn)

    connect(ALICE, "alice@example.test", "codex", "첫 번째 확장 아이디어")
    connect(BOB, "bob@example.test", "gemini", "두 번째 관점 검토")
    ack = AsyncMock()
    url = f"https://easytem.slack.com/archives/{CHANNEL}/p{REPLY_TS.replace('.', '')}"
    await listener(adapter, "spark_command")(
        ack, {"user_id": ALICE, "channel_id": CHANNEL, "team_id": TEAM, "text": f"<{url}> 실험안 추가"}, slack,
    )
    ack.assert_awaited_once()
    assert jobs[ALICE]["engine"] == "codex" and "팀" not in jobs[ALICE].get("private_file", "")
    assert "RF 출력 개선" in jobs[ALICE]["prompt"] and "team_rules.md" in jobs[ALICE]["prompt"]
    assert "앨리스 · GPT (Codex) 구독" in slack.posts[-1]["text"]
    slack.chunk_arrived.clear()
    await listener(adapter, "on_mention")(
        {"channel": CHANNEL, "ts": "1796976002.123456", "thread_ts": ROOT_TS,
         "user": BOB, "text": "<@U0BOT09> 반론검토"}, slack, {"team_id": TEAM},
    )
    assert jobs[BOB]["engine"] == "gemini" and "첫 번째 확장 아이디어" in jobs[BOB]["prompt"]
    assert slack.streams[-1]["recipient_user_id"] == BOB
    assert slack.posts[-1]["thread_ts"] == ROOT_TS and "밥 · Gemini 구독" in slack.posts[-1]["text"]
    assert len(engine.bb.list_artifacts(pid)) == 2
    assert (await engine.mcp.search_knowledge("check", pid))[0]["source_file"] == "team_rules.md"

    call = listener(adapter, "on_mention")
    from core.versions import CURRENT
    await call({"channel": CHANNEL, "ts": "1796976002.555555", "user": BOB,
                "text": "<@U0BOT09> 버전"}, slack, {"team_id": TEAM})
    info = slack.chat_postEphemeral.await_args.kwargs["text"]
    assert f"Platform v{CURRENT.platform_version} · AX Engine v{CURRENT.engine_version}" in info
    slack.chat_postEphemeral.reset_mock()
    promote_event = {"channel": CHANNEL, "thread_ts": ROOT_TS, "text": "<@U0BOT09> 정식과제 발의"}
    await call({**promote_event, "ts": "1796976003.123456", "user": BOB}, slack, {"team_id": TEAM})
    assert engine.ax.lifecycle(pid) == "IDEA"
    slack.chat_postEphemeral.assert_awaited_once()
    promote = engine.promote

    async def promote_only(*args, **kwargs):
        return await promote(*args, run_research=False, **kwargs)

    monkeypatch.setattr(engine, "promote", promote_only)
    await call({**promote_event, "ts": "1796976004.123456", "user": ALICE}, slack, {"team_id": TEAM})
    meta = engine.ax.project_meta(pid)
    assert meta["lifecycle_stage"] == "ACTIVE" and meta["project_code"].startswith("EZT-")
    assert meta["thread_ts"] == ROOT_TS and slack.posts[-1]["thread_ts"] == ROOT_TS
    await engine.close()
    assert engine.mcp.ingest_document.await_count == 2


@pytest.mark.asyncio
async def test_dropzone_pdf_and_authenticated_mirror(settings, tmp_path, monkeypatch):
    engine, adapter, slack = setup_adapter(settings, mcp=True)
    settings.require_cf_access = True
    app = create_app(engine, adapter)
    tokens = app.state.mcp_tokens
    alice = tokens.issue("alice@example.test", "eztem-worker Alice")["token"]
    bob = tokens.issue("bob@example.test", "eztem-worker Bob")["token"]
    outsider = tokens.issue("outsider@example.test", "eztem-worker Outside")["token"]
    uploads = []
    messages = []

    async def send(message):
        messages.append(message)
    engine.workers.register(WorkerConn(email="bob@example.test", send=send, bridge_root="Bob PC"))

    def upload(request):
        uploads.append(request.content)
        return httpx.Response(200)
    monkeypatch.setattr("adapters.slack_bridge.httpx", SimpleNamespace(
        AsyncClient=lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(upload), **kw),
        HTTPError=httpx.HTTPError,
    ))
    alice_bridge = FolderBridge(tmp_path / "alice", "ws://core.test/ws/worker", alice)
    bob_bridge = FolderBridge(tmp_path / "bob", "ws://core.test/ws/worker", bob)
    alice_bridge.setup()
    bob_bridge.setup()
    private = alice_bridge.root / PRIVATE / "메모.txt"
    private.write_text("개인 원본", encoding="utf-8")
    assert alice_bridge.read_private("메모.txt") == "개인 원본"
    try:
        (alice_bridge.drop / IDEAS / "linked_private").symlink_to(alice_bridge.private, target_is_directory=True)
    except OSError:
        pass
    with pytest.raises(ValueError):
        alice_bridge.read_private(f"../{DROP}/{IDEAS}/팀.pdf")
    with pymupdf.open() as document:
        document.new_page().insert_text((50, 100), "Team PDF")
        pdf = document.tobytes()
    (alice_bridge.drop / IDEAS / "팀.pdf").write_bytes(pdf)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://core.test") as http:
        assert (await http.get("/api/worker/download-mirror")).status_code == 401
        assert (await http.get("/api/worker/download-mirror", headers={"Authorization": f"Bearer {outsider}"})).status_code == 403
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=alice_bridge.headers) as http:
        state = {"drop": {}, "mirror": {}}
        await alice_bridge._upload(http, state)
        await engine.drain_background()
        await alice_bridge._upload(http, state)
        assert len(state["drop"]) == 1
        duplicate = await http.post("http://core.test/api/worker/upload-dropzone", params={
            "destination": IDEAS, "name": "팀.pdf", "sha256": hashlib.sha256(pdf).hexdigest(),
        }, content=pdf)
        assert duplicate.status_code == 200 and not duplicate.json()["pending"]
    assert uploads == [pdf] and len(slack.uploads) == 1
    assert messages == [{"type": "file_sync_available"}]
    assert engine.mcp.ingest_document.await_count == 1
    assert engine.mcp.ingest_document.await_args.args[1] == "project"
    assert "팀.pdf" in slack.posts[0]["text"] and "테스트 PDF 요약" in slack.posts[-1]["text"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), headers=bob_bridge.headers) as http:
        await bob_bridge._download(http, {"drop": {}, "mirror": {}})
    downloaded = list((bob_bridge.root / MIRROR).rglob("팀.pdf"))
    assert len(downloaded) == 1 and downloaded[0].read_bytes() == pdf
    assert not (downloaded[0].stat().st_mode & 0o222)
    assert not list(bob_bridge.root.rglob("메모.txt"))
    await engine.close()


@pytest.mark.asyncio
async def test_reaction_rules_calendar_canvas_and_private_share(settings):
    engine, adapter, slack = setup_adapter(settings)
    pid = f"{CHANNEL}:{ROOT_TS}"
    await adapter._on_message({"channel": CHANNEL, "ts": ROOT_TS, "user": ALICE,
                               "text": "외주 시편 도착 지연으로 조립 대기 중"}, slack)
    event = {"user": ALICE, "item": {"type": "message", "channel": CHANNEL, "ts": ROOT_TS}}

    for reaction in ["rotating_light", "rotating_light", "pushpin", "memo", "bulb"]:
        await adapter.assistant.reaction(slack, {**event, "reaction": reaction})
    rows = engine.bottlenecks.list(project_id=pid)
    assert len(rows) == 1 and rows[0]["category"] == "parts"
    assert engine.telemetry.list_rules(status="proposed")[0]["source_project_id"] == pid
    assert engine.ax.project_meta(pid)["canvas_id"] == "F0CANVAS09"
    slack.canvases_access_set.assert_awaited_once_with(canvas_id="F0CANVAS09", channel_ids=[CHANNEL], access_level="write")
    assert engine.bb.list_artifacts(pid)[0].summary.headline == "Slack 기술 제안"

    transport = httpx.ASGITransport(app=create_app(engine, adapter))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as api:
        result = await api.get("/api/calendar/events", params={
            "start": _seoul_today().replace(day=1).isoformat(), "end": _seoul_today().isoformat(), "layers": "bottleneck",
        })
        assert result.status_code == 200
        assert any(item["extendedProps"]["ref_id"] == rows[0]["id"] for item in result.json()["events"])

    adapter.assistant.drafts["draft"] = Draft(ALICE, "정리된 공유용 아이디어", "codex", time.monotonic() + 100)
    body = {"channel": {"id": "D0PRIVATE09"}, "message": {"ts": ROOT_TS}, "actions": [{"value": "draft"}]}
    share = listener(adapter, "share")
    await share(AsyncMock(), {**body, "user": {"id": BOB}}, slack)
    assert not any("정리된 공유용 아이디어" in post["text"] for post in slack.posts)
    await share(AsyncMock(), {**body, "user": {"id": ALICE}}, slack)
    published = [post for post in slack.posts if "정리된 공유용 아이디어" in post["text"]]
    assert len(published) == 1 and published[0]["channel"] == CHANNEL and not published[0].get("thread_ts")
    await engine.close()


@pytest.mark.asyncio
async def test_worker_private_reference_only_enters_its_model(tmp_path, monkeypatch):
    from worker.eztem_worker import Worker

    bridge = FolderBridge(tmp_path, "ws://core.test/ws/worker", "test-token")
    bridge.setup()
    original = "이 문장은 모델 입력에만 전달되며 원문을 그대로 Slack으로 보내면 안 됩니다." * 6
    (bridge.private / "lab.txt").write_text(original, encoding="utf-8")
    adapter = SimpleNamespace(run=AsyncMock(return_value="실험 조건과 비교한 요약"))
    monkeypatch.setattr("worker.eztem_worker.get_adapter", lambda *args: adapter)
    worker = Worker("ws://core.test/ws/worker", "test-token", bridge=bridge)
    worker.send = AsyncMock()
    job = {"job_id": "job_1", "engine": "codex", "prompt": "비교", "private_file": "lab.txt", "quiet": True}
    await worker.run_job(job)
    assert original in adapter.run.await_args.args[0]
    assert adapter.run.await_args.kwargs["inference_only"]
    worker.send.assert_awaited_once()
    assert worker.send.await_args.args[0]["text"] == "실험 조건과 비교한 요약"

    adapter.run.return_value = original
    worker.send.reset_mock()
    await worker.run_job(job)
    worker.send.assert_awaited_once()
    assert worker.send.await_args.args[0]["type"] == "error"
    assert original not in str(worker.send.await_args)
