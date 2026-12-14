"""Platform 1.8.0 / Connect 0.8.0: tray self-update package and user-requested GPT·Claude response checks."""
from hashlib import sha256
import re
import sqlite3

from fastapi.testclient import TestClient

from core.api_server import create_app
from core.versions import CONNECT
from .conftest import make_engine
from .test_connect import INFO, ME, PC, accounts, auth, claim, issue  # noqa: F401
from .test_v092 import KIM, KIM_H, LEE_H


def test_update_manifest_matches_downloaded_source(accounts):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    assert c.post(PC + "/update", headers=auth("rdc_wrong")).status_code == 401
    assert c.post(PC + "/update/file", headers=auth("rdc_wrong")).status_code == 401
    info = c.post(PC + "/update", headers=auth(token))
    assert info.headers["cache-control"] == "no-store"
    info = info.json()
    assert info["latest"] == CONNECT and info["email"] == KIM and info["package"] == "source"
    body = c.post(PC + "/update/file", headers=auth(token))
    assert body.headers["x-connect-version"] == CONNECT
    data = body.content
    assert len(data) == info["size"] and sha256(data).hexdigest() == info["sha256"]
    text = data.decode("utf-8")
    assert "__CONNECT_VERSION__" not in text and f'Version = "{CONNECT}"' in text
    assert "\r\n" in text and "\n" not in text.replace("\r\n", "")


def test_update_prefers_pinned_setup(settings, tmp_path, monkeypatch):
    from core import connect_devices as devices

    monkeypatch.setattr(devices, "ROOT", tmp_path)
    (tmp_path / "release").mkdir()
    exe = tmp_path / "release" / f"RD-AX-Connect-{CONNECT}-Setup.exe"
    exe.write_bytes(b"MZ-signed")
    monkeypatch.setenv("CONNECT_SETUP_SHA256", sha256(b"MZ-signed").hexdigest())
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    settings.require_cf_access = True
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, role="member")
    with TestClient(create_app(engine)) as c:
        token = claim(c, issue(c)).json()["token"]
        info = c.post(PC + "/update", headers=auth(token)).json()
        assert info["package"] == "setup" and info["size"] == len(b"MZ-signed")
        assert c.post(PC + "/update/file", headers=auth(token)).content == b"MZ-signed"


def _device(c, token):
    return next(d["id"] for d in c.get(ME, headers=KIM_H).json()["devices"])


def test_response_check_records_result_per_provider(accounts, settings):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = _device(c, token)
    url = ME + "/devices/" + device + "/check"
    assert c.post(url, headers=LEE_H, json={"provider": "codex"}).status_code == 404
    assert c.get(ME, headers=KIM_H).json()["checks"] == {}

    def pending():
        return c.post(PC + "/jobs", headers=auth(token), json=INFO).json()

    def act(item, action, answer=""):
        return c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": action, "answer": answer})

    assert c.post(url, headers=KIM_H, json={"provider": "codex"}).is_success
    assert c.post(url, headers=KIM_H, json={"provider": "claude"}).status_code == 409  # one request per PC
    item = pending()
    assert item["check"] is True and item["provider"] == "codex"
    code = re.search(r"RDAX-[0-9A-F]{6}", item["prompt"]).group(0)
    assert act(item, "start").is_success
    assert act(item, "complete", "확인 코드: " + code).is_success
    checks = c.get(ME, headers=KIM_H).json()["checks"]
    assert checks["codex"]["ok"] and checks["codex"]["hostname"] == INFO["hostname"]
    assert checks["codex"]["latency_ms"] is not None
    assert "checks" not in c.get(ME, headers=LEE_H).text or c.get(ME, headers=LEE_H).json()["checks"] == {}

    job = c.get(ME, headers=KIM_H).json()["devices"][0]["job"]
    assert c.delete(ME + "/devices/" + device + "/jobs/" + job["id"], headers=KIM_H).is_success
    assert c.post(url, headers=KIM_H, json={"provider": "claude"}).is_success
    item = pending()
    assert item["provider"] == "claude" and item["check"]
    assert act(item, "start").is_success
    assert act(item, "complete", "다른 답").is_success
    claude = c.get(ME, headers=KIM_H).json()["checks"]["claude"]
    assert not claude["ok"] and "다릅니다" in claude["detail"] and claude["latency_ms"] is None


def test_response_check_quota_does_not_switch_or_queue(accounts):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = _device(c, token)
    assert c.post(ME + "/devices/" + device + "/check", headers=KIM_H, json={"provider": "codex"}).is_success
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    for action in ("start", "quota"):
        res = c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": action})
        assert res.is_success and "job" not in res.json()
    assert "job" not in c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert c.get(ME, headers=KIM_H).json()["checks"]["codex"]["detail"] == "사용 한도에 도달했습니다."


def test_response_check_requires_current_online_connect(accounts, settings):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = _device(c, token)
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE connect_devices SET version='0.7.0' WHERE id=?", (device,))
    res = c.post(ME + "/devices/" + device + "/check", headers=KIM_H, json={"provider": "codex"})
    assert res.status_code == 409 and CONNECT in res.json()["detail"]
    with sqlite3.connect(settings.db_path) as db:
        db.execute("UPDATE connect_devices SET version=?, seen=0 WHERE id=?", (CONNECT, device))
    assert c.post(ME + "/devices/" + device + "/check", headers=KIM_H, json={"provider": "codex"}).status_code == 409
    policy = "/api/admin/providers/" + KIM + "/claude"
    assert c.put(policy, json={"allowed": False}).is_success
    assert c.post(ME + "/devices/" + device + "/check", headers=KIM_H, json={"provider": "claude"}).status_code == 403


def test_connect_source_has_updater_and_claude_check():
    src = open("connect/windows/Connect.cs", encoding="utf-8").read()
    assert "/api/worker/connect/update/file" in src and "Updater.ReadyEvent" in src
    assert '"--tray --updated"' in src and ".old" in src
    assert "--tools \\\"\\\" --strict-mcp-config --no-session-persistence" in src
    # No scheduled checks: the response check is only reached from a dashboard job — the approval dialog, or
    # (1.10.0) the automatic check right after a sign-in on this PC (AutoAllowed).
    assert src.count("VerifyJob(") == 3 and src.count("AutoAllowed(") == 2
