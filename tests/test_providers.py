import pytest

from core.worker_hub import WorkerConn, WorkerError, WorkerPrefs
from .test_connect import accounts, auth, claim, issue, ME, PC
from .test_v092 import KIM, KIM_H, LEE, LEE_H

ADMIN = "/api/admin/providers"
POLICY = ADMIN + "/" + KIM + "/codex"


def test_reports_are_device_scoped_and_minimal(accounts, monkeypatch):
    c, engine = accounts
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]
    assert c.get(ADMIN, headers=KIM_H).status_code == 403
    assert c.put(POLICY, headers=LEE_H, json={"allowed": False}).status_code == 403
    assert c.put(ADMIN + "/" + KIM + "/unknown", json={"allowed": True}).status_code == 422
    assert c.put(ADMIN + "/nobody@example.com/codex", json={"allowed": False}).status_code == 404
    report = {"provider": "codex", "status": "authenticated"}
    monkeypatch.delenv("CONNECT_STATUS_ENABLED", raising=False)
    assert c.post(PC + "/report", headers=auth(token), json=report).status_code == 404
    monkeypatch.setenv("CONNECT_STATUS_ENABLED", "true")
    assert c.post(PC + "/report", headers=auth(token), json=report).is_success
    assert c.get(ME + "/providers", headers=KIM_H).json()["summary"]["usable"] == 1
    for bad in [{"provider": "gemini"}, {"provider": "agy"}, {"account": "private"}, {"status": "arbitrary"}]:
        assert c.post(PC + "/report", headers=auth(token), json={**report, **bad}).status_code == 422
    assert c.post(PC + "/report", headers=auth("wrong"), json=report).status_code == 401
    engine.hosted_cli.store.update(KIM, "codex", status="connected", account_hint="private-hint")
    jobs = ME + "/devices/" + device["id"] + "/jobs"
    assert c.post(jobs, headers=KIM_H, json={"prompt": "private-question"}).is_success
    result = c.get(ADMIN)
    assert result.headers["cache-control"] == "no-store"
    assert all(s not in result.text for s in [token, device["id"], "private-hint", "private-question"])
    members = {u["email"]: u for u in result.json()["members"]}
    assert members[KIM]["devices"][0]["reports"]["codex"]["status"] == "authenticated"
    assert not members[LEE]["devices"]
    c.delete(ME + "/devices/" + device["id"], headers=KIM_H)
    assert "authenticated" not in c.get(ADMIN).text


def test_policy_blocks_pending_and_new_jobs(accounts, settings):
    c, engine = accounts
    token = claim(c, issue(c)).json()["token"]
    device = c.get(ME, headers=KIM_H).json()["devices"][0]
    url = ME + "/devices/" + device["id"] + "/jobs"
    key = c.post(url, headers=KIM_H, json={"prompt": "question"}).json()["id"]
    assert c.put(POLICY, json={"allowed": False}).is_success
    assert not c.get(ME, headers=KIM_H).json()["codex_allowed"]
    assert c.post(url, headers=KIM_H, json={"prompt": "question"}).status_code == 403
    assert c.post(PC + "/jobs", headers=auth(token)).status_code == 403
    job = PC + "/jobs/" + key
    assert c.post(job, headers=auth(token), json={"action": "start"}).status_code == 403
    assert c.post("/api/me/ai-auth/start", headers=KIM_H, json={"engine": "codex"}).status_code == 403
    assert c.post("/api/me/ai-auth/codex/test", headers=KIM_H).status_code == 403
    prefs = WorkerPrefs(settings.db_path)
    assert not prefs.allowed(KIM, "codex") and prefs.allowed(LEE, "codex") and prefs.allowed(KIM, "gemini")
    prefs.close()
    assert c.put(POLICY, json={"allowed": True}).is_success
    assert c.post(job, headers=auth(token), json={"action": "start"}).is_success
    assert c.post(job, headers=auth(token), json={"action": "withheld"}).is_success
    user = next(u for u in c.get(ADMIN).json()["members"] if u["email"] == KIM)
    assert user["devices"][0]["last_success"]


@pytest.mark.asyncio
async def test_blocked_worker_cannot_use_private_file_fallback(accounts, monkeypatch):
    c, engine = accounts
    hub = engine.workers
    hosted = engine.hosted_cli
    monkeypatch.setattr(hosted, "server_engines", lambda: ["codex", "gemini"])
    hosted.store.update(KIM, "codex", status="connected")
    hub.register(WorkerConn(KIM, None, engines=["codex"], default_engine="codex", bridge_root="test"))
    assert hosted.pick_engine(KIM) == "codex"
    assert c.put(POLICY, json={"allowed": False}).is_success
    assert not hosted.pick_engine(KIM) and not hub.pick_engine(KIM, "")
    hub.register(WorkerConn(KIM, None, engines=["gemini"]))
    assert hub.pick_engine(KIM, "") == "gemini"
    with pytest.raises(WorkerError):
        await hub.run(KIM, system="", prompt="test", private_file="example")
