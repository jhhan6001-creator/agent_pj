"""RD-AX Connect 0.1, isolated dashboard/PC protocol and legacy user preferences."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import sqlite3
from unittest.mock import AsyncMock
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.connect_devices import connect_origin
from core.versions import CONNECT
from .conftest import make_engine
from .test_v09 import ALICE, listener, setup_adapter
from .test_v092 import KIM, KIM_H, LEE, LEE_H, TUNNEL, _connect_codex, clis  # noqa: F401

ME = "/api/me/connect"
PC = "/api/worker/connect"
INFO = {"hostname": "LAB-01", "version": CONNECT}


@pytest.fixture
def accounts(settings):
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    settings.require_cf_access = True
    engine = make_engine(settings)
    for email in (KIM, LEE):
        engine.ops.upsert_user(email, role="member")
    with TestClient(create_app(engine)) as client:
        yield client, engine


def auth(token):
    return {**TUNNEL, "Authorization": "Bearer " + token}


def issue(c):
    res = c.post(ME + "/pair", headers=KIM_H, json={})
    assert res.headers["cache-control"] == "no-store"
    assert res.json()["expires_in"] == 300
    return res.json()["code"]


def claim(c, code):
    return c.post(PC + "/claim", headers=auth(code), json=INFO)


def test_device_package_and_permissions(accounts):
    c, e = accounts
    assert c.get(ME, headers=TUNNEL).status_code == 403
    assert c.post(ME + "/pair", headers={**TUNNEL, "Cf-Access-Authenticated-User-Email": "unknown@example.com"}).status_code == 403
    assert c.get(ME, headers=KIM_H).json()["server"] == "https://pc.example.test"
    assert connect_origin("ws://insecure.example/ws/worker") == ""
    assert connect_origin("ws://127.0.0.1:8000/ws/worker") == "http://127.0.0.1:8000"
    with ZipFile(BytesIO(c.get(ME + "/download", headers=KIM_H).content)) as z:
        assert sorted(z.namelist()) == ["Connect.cs", "Install.cmd", "server.txt"]
        assert z.read("server.txt") == b"https://pc.example.test"
        assert CONNECT.encode() in z.read("Connect.cs") and b"__CONNECT_VERSION__" not in z.read("Connect.cs")
        assert b"\r\n" in z.read("Install.cmd")
    e.ops.upsert_user(KIM, is_active=False)
    assert c.get(ME + "/download", headers=KIM_H).status_code == 403


def test_device_registration_race_and_remote_revoke(accounts, settings):
    c, _ = accounts
    first, code = issue(c), issue(c)
    assert claim(c, first).status_code == 401
    assert c.get(ME, headers=KIM_H).json()["pending"]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: claim(c, code), range(2)))
    assert sorted(r.status_code for r in results) == [200, 401]
    reply = next(r for r in results if r.status_code == 200)
    assert reply.headers["cache-control"] == "no-store"
    token = reply.json()["token"]
    assert reply.json()["email"] == KIM
    assert c.app.state.mcp_tokens.verify(token) is None
    assert c.post(PC + "/ping", headers=auth(code), json=INFO).status_code == 401
    assert c.post(PC + "/ping", headers=auth(token), json=INFO).json()["email"] == KIM
    user = c.get(ME, headers=KIM_H)
    assert not user.json()["pending"] and token not in user.text and "token_hash" not in user.text
    device, = user.json()["devices"]
    assert device["online"] and device["hostname"] == "LAB-01"
    assert c.get(ME, headers=LEE_H).json()["devices"] == []
    revoke = ME + "/devices/" + device["id"]
    assert c.delete(revoke, headers=LEE_H).status_code == 404
    with sqlite3.connect(settings.db_path) as db:
        assert db.execute("SELECT token_hash FROM connect_devices").fetchone()[0] != token
        db.execute("UPDATE connect_devices SET seen=0")
    assert not c.get(ME, headers=KIM_H).json()["devices"][0]["online"]
    assert c.delete(revoke, headers=KIM_H).status_code == 200
    assert c.post(PC + "/ping", headers=auth(token), json=INFO).status_code == 401


def test_cancel_expiry_device_disconnect_and_account_changes(accounts, settings):
    c, e = accounts
    code = issue(c)
    c.delete(ME + "/pair", headers=KIM_H)
    assert claim(c, code).status_code == 401
    code = issue(c)
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE connect_pairs SET expires=0")
    assert claim(c, code).status_code == 401
    token = claim(c, issue(c)).json()["token"]
    assert c.post(PC + "/disconnect", headers=auth(token)).json()["ok"]
    assert not c.get(ME, headers=KIM_H).json()["devices"]
    token = claim(c, issue(c)).json()["token"]
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE connect_devices SET expires=0")
    assert c.post(PC + "/ping", headers=auth(token), json=INFO).status_code == 401
    token = claim(c, issue(c)).json()["token"]
    code = issue(c)
    e.ops.upsert_user(KIM, is_active=False)
    assert claim(c, code).status_code == 401
    assert c.post(PC + "/ping", headers=auth(token), json=INFO).status_code == 401
    e.ops.upsert_user(KIM, is_active=True)
    assert claim(c, code).status_code == 401
    assert c.post(PC + "/ping", headers=auth(token), json=INFO).status_code == 401
    token = claim(c, issue(c)).json()["token"]
    e.ops.delete_user(KIM)
    e.ops.upsert_user(KIM, role="member")
    assert c.post(PC + "/ping", headers=auth(token), json=INFO).status_code == 401


def test_subscription_preference_round_trip(settings, clis):
    settings.hosted_codex_bin, settings.hosted_gemini_bin = clis["codex"], clis["gemini"]
    engine, adapter, slack = setup_adapter(settings)
    email = "alice@example.test"
    h = {**TUNNEL, "Cf-Access-Authenticated-User-Email": email}

    def home():
        asyncio.run(adapter.assistant.home(slack, ALICE))
        return slack.views_publish.await_args.kwargs["view"]["blocks"][0]

    with TestClient(create_app(engine)) as c:
        _connect_codex(engine.hosted_cli, email)
        engine.hosted_cli.prepare_profile(email, "gemini")
        engine.hosted_cli.store.update(email, "gemini", status="connected")
        assert c.put("/api/me/worker", json={"preferred_engine": "gemini"}, headers=h).status_code == 200
        assert home()["accessory"]["initial_option"]["value"] == "gemini"
        body = {"user": {"id": ALICE}, "actions": [{"selected_option": {"value": "codex"}}]}
        asyncio.run(listener(adapter, "set_model")(AsyncMock(), body, slack))
        assert c.get("/api/me/ai-connection", headers=h).json()["preferred_engine"] == "codex"
        assert c.put("/api/me/worker", json={"enabled": False}, headers=h).status_code == 200
        assert not engine.hosted_cli.available(email)
        assert not c.get("/api/me/ai-connection", headers=h).json()["active_label"]
        assert "구독 사용 꺼짐" in home()["text"]["text"]


def test_personal_jobs(accounts, settings):
    c, _ = accounts
    token, other = [claim(c, issue(c)).json()["token"] for _ in range(2)]
    device = next(d for d in c.get(ME, headers=KIM_H).json()["devices"]
                  if d["id"] in device_ids(settings, token))
    url = ME + "/devices/" + device["id"] + "/jobs"
    pc = PC + "/jobs"

    def submit(headers=KIM_H):
        return c.post(url, headers=headers, json={"prompt": "테스트"})

    assert submit(LEE_H).status_code == 404
    key = "/" + submit().json()["id"]
    assert submit().status_code == 409
    assert "job" not in c.post(pc, headers=auth(other)).json()
    assert c.post(pc, headers=auth(token)).json()["prompt"] == "테스트"

    def act(action, secret=token, answer=""):
        return c.post(pc + key, headers=auth(secret), json={"action": action, "answer": answer})

    assert act("start", other).status_code == 409
    assert act("complete", answer="early").status_code == 409
    assert act("start").is_success
    assert act("start").status_code == c.delete(url + key, headers=KIM_H).status_code == 409
    assert act("complete", answer="성공").is_success
    assert act("complete", answer="again").status_code == 409
    assert "성공" in c.get(ME, headers=KIM_H).text
    assert "성공" not in c.get(ME, headers=LEE_H).text
    assert c.delete(url + key, headers=KIM_H).is_success
    key = "/" + submit().json()["id"]
    assert c.delete(url + key, headers=KIM_H).is_success
    assert act("start").status_code == 409
    key = "/" + submit().json()["id"]
    assert act("decline").is_success
    assert act("start").status_code == 409
    c.delete(ME + "/devices/" + device["id"], headers=KIM_H)
    assert c.post(pc, headers=auth(token)).status_code == 401


def device_ids(settings, token):
    from core.connect_devices import digest
    with sqlite3.connect(settings.db_path) as db:
        return {r[0] for r in db.execute("SELECT id FROM connect_devices WHERE token_hash=?", (digest(token),))}


def test_setup_requires_pinned_build(settings, tmp_path, monkeypatch):
    from hashlib import sha256
    from core import connect_devices as devices

    monkeypatch.setattr(devices, "ROOT", tmp_path)
    release = tmp_path / "release"
    release.mkdir()
    file = release / f"RD-AX-Connect-{CONNECT}-Setup.exe"
    file.write_bytes(b"MZ-test")
    monkeypatch.setenv("CONNECT_SETUP_SHA256", sha256(file.read_bytes()).hexdigest())
    settings.require_cf_access = True
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM)
    with TestClient(create_app(engine)) as c:
        assert c.get(ME + "/setup", headers=KIM_H).content == b"MZ-test"
        assert c.get(ME + "/setup", headers=LEE_H).status_code == 403
        assert c.get(ME, headers=KIM_H).json()["setup"]
    file.write_bytes(b"MZ-changed")
    assert devices.approved_setup() is None


@pytest.mark.asyncio
async def test_ax_subscription_sequence(accounts, settings):
    from core.llm_clients import LLMClient, LLMError, requester_scope

    c, engine = accounts
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    url = ME + "/route?device=" + device
    assert c.put(url, headers=LEE_H).status_code == 404
    assert c.put(url, headers=KIM_H).is_success
    llm = LLMClient(settings)
    llm.connect_run = engine.llm.connect_run
    llm._text_once = AsyncMock(side_effect=AssertionError("unexpected API billing"))
    assert await llm.connect_run(LEE, "isolated") is None

    def pending():
        return c.post(PC + "/jobs", headers=auth(token), json=INFO).json()

    def act(item, action, answer=""):
        return c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": action, "answer": answer})

    with requester_scope(KIM):
        task = asyncio.create_task(llm.generate_text("gemini", "test", "system", "hello"))
        await asyncio.sleep(0)
        first = pending()
        assert first["provider"] == "codex" and "hello" in first["prompt"]
        assert act(first, "start").is_success
        assert act(first, "quota").is_success
        second = pending()
        assert second["provider"] == "claude" and first["job"] != second["job"]
        assert act(first, "complete", "stale").status_code == 409
        assert act(second, "start").is_success
        assert act(second, "complete", "approved").is_success
        text, usage = await asyncio.wait_for(task, 2)
        assert text == "approved" and usage["model"] == "claude"
        task = asyncio.create_task(llm.generate_text("openai", "test", "system", "hello"))
        await asyncio.sleep(0)
        assert pending()["provider"] == "claude"
        assert act(pending(), "decline").is_success
        with pytest.raises(LLMError):
            await asyncio.wait_for(task, 2)
        c.post(PC + "/disconnect", headers=auth(token))
        with pytest.raises(LLMError):
            await llm.generate_text("openai", "test", "system", "hello")
        assert c.put(ME + "/route", headers=KIM_H).is_success
        assert await llm.connect_run(KIM, "disabled") is None


def test_connect_model_preferences_api_persists_without_changing_route(accounts):
    c, _ = accounts
    claim(c, issue(c))
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    assert c.put(ME + "/route?device=" + device, headers=KIM_H).is_success

    current = c.get("/api/me/ai-connection", headers=KIM_H)
    assert current.status_code == 200
    assert current.json()["gpt_model"] == "gpt-5.5"
    assert current.json()["claude_effort"] == "medium"
    assert {row["id"] for row in current.json()["available_models"]["gpt"]} == {"gpt-5.5", "gpt-5.6"}

    saved = c.put(ME + "/route", headers=KIM_H, json={
        "gpt_model": "gpt-5.6", "gpt_effort": "high",
        "claude_model": "claude-opus-5-5", "claude_effort": "low",
    })
    assert saved.status_code == 200
    updated = c.get("/api/me/ai-connection", headers=KIM_H).json()
    assert (updated["gpt_model"], updated["gpt_effort"]) == ("gpt-5.6", "high")
    assert (updated["claude_model"], updated["claude_effort"]) == ("claude-opus-5-5", "low")
    assert c.get(ME, headers=KIM_H).json()["route"] == device
    assert c.put(ME + "/route", headers=KIM_H, json={"gpt_model": "arbitrary-model"}).status_code == 422
    assert c.put(ME + "/route", headers=KIM_H, json={"claude_effort": "xhigh"}).status_code == 422


def test_agent_telemetry_reports_provider_from_execution_events(accounts):
    from core.api_server import agent_telemetry_rows

    _, engine = accounts
    engine.telemetry.record_event({"run_id": "provider-run", "project_id": "provider-project",
        "agent_id": "hw_eng", "status": "passed", "provider": "openai", "model": "gpt-5.5", "is_test": False})
    activity = engine.telemetry.agent_activity(24)
    rows = agent_telemetry_rows(activity, {})
    engineering = next(row for row in rows if row["key"] == "engineering")
    assert (engineering["provider"], engineering["model"]) == ("openai", "gpt-5.5")
    assert engine.telemetry.run_provider_usage("provider-run") == {"providers": ["openai"], "models": ["gpt-5.5"]}


@pytest.mark.asyncio
async def test_connect_model_effort_reach_client_and_quota_fallback(accounts, settings):
    c, engine = accounts
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    assert c.put(ME + "/route?device=" + device, headers=KIM_H).is_success
    c.put(ME + "/route", headers=KIM_H, json={
        "gpt_model": "gpt-5.6", "gpt_effort": "high",
        "claude_model": "claude-opus-5-5", "claude_effort": "low",
    })

    def pending():
        return c.post(PC + "/jobs", headers=auth(token), json=INFO).json()

    def act(item, action, answer=""):
        return c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": action, "answer": answer})

    task = asyncio.create_task(engine.llm.connect_run(KIM, "model setting test"))
    await asyncio.sleep(0)
    first = pending()
    assert (first["provider"], first["model"], first["effort"]) == ("codex", "gpt-5.6", "high")
    assert act(first, "start").is_success
    assert act(first, "quota").is_success
    second = pending()
    assert (second["provider"], second["model"], second["effort"]) == ("claude", "claude-opus-5-5", "low")
    assert act(second, "start").is_success
    assert act(second, "complete", "approved").is_success
    assert await asyncio.wait_for(task, 2) == ("approved", "claude")


def test_claude_permission_and_failure(accounts):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    url = ME + "/devices/" + device + "/jobs"
    policy = "/api/admin/providers/" + KIM + "/claude"
    assert c.put(policy, json={"allowed": False}).is_success
    assert c.post(url, headers=KIM_H, json={"prompt": "q", "provider": "claude"}).status_code == 403
    assert c.put(policy, json={"allowed": True}).is_success
    key = c.post(url, headers=KIM_H, json={"prompt": "q"}).json()["id"]
    for action in ("start", "failed"):
        assert c.post(PC + "/jobs/" + key, headers=auth(token), json={"action": action}).is_success
    assert "job" not in c.post(PC + "/jobs", headers=auth(token)).json()


@pytest.mark.asyncio
async def test_slack_uses_selected_pc_and_checks_client(accounts):
    from adapters.slack_spark import SlackSpark
    from types import SimpleNamespace

    c, engine = accounts
    engine.ops.upsert_user(KIM, slack_user_id=ALICE)
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]["id"]
    assert c.put(ME + "/route?device=" + device, headers=KIM_H).is_success
    spark = SlackSpark(SimpleNamespace(engine=engine))
    spark.context = AsyncMock(return_value="summary")
    task = asyncio.create_task(spark.generate(user=ALICE, project_id="", instruction="hello"))
    await asyncio.sleep(0)
    assert c.post(PC + "/jobs", headers=auth(token)).status_code == 409
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["provider"] == "codex" and "hello" in item["prompt"]
    assert c.post(PC + "/ping", headers=auth(token), json=INFO).json()["job"] == item["job"]
    for action in ("start", "complete"):
        assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={
            "action": action, "answer": "done" if action == "complete" else ""}).is_success
    assert await asyncio.wait_for(task, 2) == ("done", "codex")
