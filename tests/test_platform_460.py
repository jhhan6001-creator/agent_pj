"""Three local subscriptions, flags, installation boundaries and routing."""
import asyncio
from contextlib import closing

import pytest

from core.ai_prefs import AiPrefs
from core.connect_jobs import Jobs, login_url_ok
from core.db_utils import connect
from .test_connect import accounts, auth, INFO, KIM, KIM_H, LEE_H, ME, PC  # noqa: F401
from .test_platform_1100 import _device, _report


def allow(c, monkeypatch, install=True):
    url = "/api/admin/providers/" + KIM + "/agy"
    monkeypatch.setenv("RDAX_AGY_TERMS_CONFIRMED", "1")
    assert c.put(url, json={"allowed": True, "install": install}).is_success


def test_install_owner_policy_and_auto_login(accounts, monkeypatch):
    c, _ = accounts
    token, device = _device(c)
    url = ME + "/devices/" + device + "/install"
    body = {"provider": "agy"}
    assert not c.get(ME, headers=KIM_H).json()["agy_allowed"]
    monkeypatch.delenv("RDAX_AGY_TERMS_CONFIRMED", raising=False)
    assert c.put("/api/admin/providers/" + KIM + "/agy", json={"allowed": True}).status_code == 409
    assert c.post(url, headers=KIM_H, json=body).status_code == 403
    allow(c, monkeypatch, install=False)
    assert c.post(url, headers=KIM_H, json=body).status_code == 403
    allow(c, monkeypatch)
    assert c.post(url, headers=LEE_H, json={"provider": "claude"}).status_code == 404
    for invalid in [{"provider": "shell"}, {**body, "command": "bad"}, {**body, "url": "bad"}, {}]:
        assert c.post(url, headers=KIM_H, json=invalid).status_code == 400
    assert c.post(url + "?remote=true", headers=KIM_H, json=body).is_success
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["kind"] == "install" and item["provider"] == "agy" and item["prompt"] == ""
    assert item["install_allowed"]["agy"] and "command" not in item
    for action in ("start", "complete"):
        assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": action}).is_success
    login = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert login["kind"] == "login" and login["remote"] and login["job"] != item["job"]
    step = PC + "/jobs/" + login["job"]
    assert c.post(step, headers=auth(token), json={"action": "start"}).is_success
    step += "/login"
    assert c.post(step, headers=auth(token), json={"action": "url", "answer": "https://accounts.google.com/oauth"}).is_success
    secret = "private-login-code"
    code = {"job": login["job"], "code": secret}
    assert c.post(ME + "/devices/" + device + "/login-code", headers=KIM_H, json=code).is_success
    assert secret not in c.get(ME, headers=KIM_H).text
    for expected in (secret, ""):
        assert c.post(step, headers=auth(token), json={"action": "code"}).json()["code"] == expected
    _report(c, token, "agy", True, models=[{"id": "gemini-flash"}, {"id": "claude"}],
            usage=[dict(group="Gemini", window="5h", remaining=0.65, resets_at="")])
    check = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert check["provider"] == "agy" and check["auto"] and check["check"]
    st = c.get(ME, headers=KIM_H).json()
    assert st["devices"][0]["accounts"]["agy"]["usage"][0]["remaining"] == 0.65
    assert [m["id"] for m in st["model_options"]["models"]["agy"]] == ["", "gemini-flash"]


@pytest.mark.parametrize("url", ["https://accounts.google.com.example.org", "http://accounts.google.com",
                                 "https://accounts.google.com@evil.test", "https://accounts.google.com:abc",
                                 "https://evil.test@accounts.google.com", "https://accounts.google.com/\n"])
def test_google_origin(url):
    assert not login_url_ok(url, "agy")


def test_order_migration_and_low_usage(accounts, monkeypatch):
    c, engine = accounts
    token, device = _device(c)
    allow(c, monkeypatch)
    with closing(connect(engine.settings.db_path)) as conn, conn:
        conn.execute("ALTER TABLE ai_priority DROP COLUMN order_json")
        conn.execute("INSERT INTO ai_priority VALUES (?,?)", (KIM, "claude"))
    jobs = Jobs()
    jobs.ai = AiPrefs(engine.settings.db_path)
    assert jobs.ai.priority(KIM) == ["claude", "codex", "agy"]
    assert c.put(ME + "/priority", headers=KIM_H, json={"provider": "agy", "order": ["agy"]*3}).status_code == 422
    order = ["agy", "codex", "claude"]
    assert c.put(ME + "/priority", headers=KIM_H, json={"provider": "agy", "order": order}).json() == order
    _report(c, token, "codex", True)
    _report(c, token, "agy", True, usage=[dict(group="Gemini", window="weekly", remaining=0.07)])
    prefs = engine.workers.prefs
    assert jobs.preferred(device, prefs, KIM, family="gemini") == "codex"
    _report(c, token, "agy", True)
    assert jobs.preferred(device, prefs, KIM, family="gemini") == "agy"
    assert jobs.preferred(device, prefs, KIM, family="openai") == "codex"
    jobs.cooldown[(device, "agy")] = 10**12
    assert jobs.preferred(device, prefs, KIM) == "codex"


@pytest.mark.asyncio
async def test_personal_thumbnail_job_stays_on_allowed_gemini_device(accounts, monkeypatch):
    import base64

    c, engine = accounts
    token, device = _device(c)
    allow(c, monkeypatch)
    _report(c, token, "agy", True)
    _report(c, token, "codex", True)
    assert c.put(ME + "/route?device=" + device + "&ax_consent=true", headers=KIM_H).is_success
    assert engine.connect_thumbnail_available(KIM)
    request = asyncio.create_task(engine.connect_thumbnail_run(KIM, "test_project", "sample prompt", b"preset"))
    await asyncio.sleep(0)
    job = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert job["provider"] == "agy" and job["kind"] == "project_thumbnail"
    assert base64.b64decode(job["reference_webp"]) == b"preset"
    path = PC + "/jobs/" + job["job"]
    assert c.post(path, headers=auth(token), json={"action": "start"}).is_success
    assert c.post(path, headers=auth(token), json={"action": "complete", "answer": "text"}).status_code == 422
    assert c.post(path, headers=auth(token), json={"action": "complete", "image": "###"}).status_code == 422
    image = base64.b64encode(b"fixture image").decode()
    assert c.post(path, headers=auth("rdc_wrong"), json={"action": "complete", "image": image}).status_code == 401
    assert c.post(path, headers=auth(token), json={"action": "complete", "image": image}).is_success
    assert await asyncio.wait_for(request, 3) == b"fixture image"
    assert not c.post(PC + "/jobs", headers=auth(token), json=INFO).json().get("job")


@pytest.mark.asyncio
async def test_gemini_approval_overrides_device(accounts, monkeypatch):
    c, engine = accounts
    token, device = _device(c)
    allow(c, monkeypatch)
    _report(c, token, "agy", True)
    assert c.put(ME + "/route?device=" + device + "&ax_consent=true", headers=KIM_H).is_success
    run = engine.llm.connect_run
    assert run.available_families(KIM) == {"gemini"}
    updates = []
    monkeypatch.setattr(engine.events, "broadcast", updates.append)
    for ask in (None, True, False):
        if ask is not None:
            assert c.put(ME + "/devices/" + device + "/approval?ask=" + str(ask).lower(),
                         headers=KIM_H, json={"provider": "agy"}).is_success
            assert updates[-1] == {"type": "settings_changed", "kind": "connect", "owner": KIM}
        consent = not ask
        task = asyncio.create_task(run(KIM, "hi", family="gemini"))
        await asyncio.sleep(0)
        job = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
        assert job["ax_consent"] is consent
        for action, answer in [("start", ""), ("complete", "answer")]:
            assert c.post(PC + "/jobs/" + job["job"], headers=auth(token),
                          json={"action": action, "answer": answer}).is_success
        assert await asyncio.wait_for(task, 3) == ("answer", "agy")
