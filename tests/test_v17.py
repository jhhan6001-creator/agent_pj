import asyncio
import sqlite3
import time
from contextlib import closing

import pytest

from core.connect_jobs import Jobs
from core.event_bus import EventBus
from mcp_servers.rag_server import RagService
from scripts.migrate_v17_reindex import migrate
from scripts.backup import run_backup
from scripts.restore_rehearsal import rehearse
from .test_connect import accounts, auth, claim, issue, ME, PC, KIM_H


def test_restart_and_oversized_answer(accounts, settings):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    job = c.post(ME + "/devices/" + device + "/jobs", headers=KIM_H, json={"prompt":"test"}).json()["id"]
    assert Jobs(settings.db_path).status(device)["id"] == job
    path = PC + "/jobs/" + job
    for body in [{"action":"start"}, {"action":"complete","answer":"x"*8001}]:
        assert c.post(path, headers=auth(token), json=body).is_success
    assert Jobs(settings.db_path).status(device)["state"] == "truncated_response"
    url = ME + "/devices/" + device + "/jobs"
    body = {"prompt":"test", "retry_id":job}
    assert c.post(url, headers=KIM_H, json=body).json()["id"] != job
    assert c.post(url, headers=KIM_H, json=body).status_code == 409
    with closing(sqlite3.connect(settings.db_path)) as db, db:
        db.execute("UPDATE connect_jobs SET expires_at=0")
    assert Jobs(settings.db_path).status(device) is None


def test_resync():
    bus = EventBus()
    queue = bus.subscribe()
    for i in range(501):
        bus.broadcast({"type":"project", "n":i})
    assert queue.get_nowait()["type"] == "resync_required"
    assert queue.get_nowait()["n"] == 500


@pytest.mark.asyncio
async def test_offline_reindex_and_restore(accounts, settings, tmp_path):
    src = tmp_path / "note.md"
    src.write_text("synthetic cooling design " * 50)
    service = RagService(settings)
    try:
        await service.ingest_document(str(src), "project", "cooling-17")
    finally:
        service.close()
    settings.embedding_dim = 384
    report = await migrate(settings, apply=True)
    assert report["documents"] == 1 and report["chunks"] > 0
    service = RagService(settings)
    try:
        assert await service.search_knowledge("cooling design", "cooling-17", include_test=True)
    finally:
        service.close()
    settings.backup_dir = tmp_path / "copies"
    from pathlib import Path
    assert rehearse(Path(run_backup(settings)["target"]))["vectors"]


def test_spark_retry_scope():
    from types import SimpleNamespace
    from adapters.slack_spark import SlackSpark
    spark = SlackSpark(SimpleNamespace(engine=None))
    args = {"user": "U", "channel": "C", "instruction": "test"}
    spark.retries["key"] = args
    assert spark.take_retry("key", "C", "other") is None
    assert spark.take_retry("key", "other", "U") is None
    assert spark.take_retry("key", "C", "U") == args
    assert spark.take_retry("key", "C", "U") is None


def test_retire_provider(accounts, settings):
    from core.db_v17_migration import retire_provider
    with closing(sqlite3.connect(settings.db_path)) as db, db:
        db.execute("INSERT INTO subscription_blocks VALUES ('legacy@example.org','gemini')")
    assert retire_provider(settings.db_path)["subscription_blocks"] == 1
    assert retire_provider(settings.db_path)["subscription_blocks"] == 0


@pytest.mark.asyncio
async def test_waiting_position(accounts):
    from .test_connect import KIM
    c, engine = accounts
    claim(c, issue(c))
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    assert c.put(ME + "/route?device=" + device, headers=KIM_H).is_success
    run = engine.llm.connect_run
    positions = asyncio.Queue()
    tasks = [asyncio.create_task(run(KIM, "test", quick=True, on_wait=positions.put)) for _ in range(3)]
    try:
        assert await asyncio.wait_for(positions.get(), 2) == 1
        assert await asyncio.wait_for(positions.get(), 2) == 2
        assert c.get(ME, headers=KIM_H).json()["devices"][0]["waiting"] == 2
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    assert c.get(ME, headers=KIM_H).json()["devices"][0]["waiting"] == 0
