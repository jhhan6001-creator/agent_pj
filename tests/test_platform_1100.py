"""Platform 1.10.0 / Connect 0.10.0: 내 PC 먼저 → GPT · Claude 같은 방식 로그인, Codex 계정 · 요금제,
로그인 직후 자동 응답 확인, 업데이트 확인 결과 표시."""
import re
from pathlib import Path

from core.connect_jobs import AUTO_CHECK, check_prompt, login_url_ok

from .test_connect import INFO, ME, PC, accounts, auth, claim, issue  # noqa: F401
from .test_v092 import KIM_H

SOURCE = Path(__file__).resolve().parents[1] / "connect" / "windows" / "Connect.cs"


def _device(c):
    token = claim(c, issue(c)).json()["token"]
    device = next(d["id"] for d in c.get(ME, headers=KIM_H).json()["devices"])
    return token, device


def _login(c, token, device, provider="codex"):
    assert c.post(ME + "/devices/" + device + "/account", headers=KIM_H,
                  json={"provider": provider, "action": "login"}).is_success
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["kind"] == "login" and item["provider"] == provider and item["auto"] is False
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": "start"}).is_success
    return item["job"]


def _report(c, token, provider, logged_in, **extra):
    item = {"provider": provider, "installed": True, "logged_in": logged_in, **extra}
    assert c.post(PC + "/accounts", headers=auth(token), json={"items": [item]}).is_success


def test_codex_device_login_shows_only_openai_url_and_user_code(accounts):
    c, _ = accounts
    token, device = _device(c)
    job = _login(c, token, device)
    step = PC + "/jobs/" + job + "/login"
    for bad in ("https://claude.ai/oauth", "https://openai.com.evil.test/x", "http://auth.openai.com/codex/device",
                "https://user:pw@auth.openai.com/x"):
        assert c.post(step, headers=auth(token), json={"action": "url", "answer": bad}).status_code == 422
    url = "https://auth.openai.com/codex/device"
    assert c.post(step, headers=auth(token), json={"action": "url", "answer": url}).is_success
    for bad in ("", "ab", "ABCD 1234", "<script>", "A" * 40):
        assert c.post(step, headers=auth(token), json={"action": "usercode", "answer": bad}).status_code == 422
    assert c.post(step, headers=auth(token), json={"action": "usercode", "answer": "ABCD-1234"}).is_success
    # Claude 전용 코드 전달은 GPT 로그인에서 쓰지 않는다
    assert c.post(step, headers=auth(token), json={"action": "code"}).status_code == 409
    assert c.post(step, headers=auth(token), json={"action": "wait"}).json() == {"ok": True}
    shown = c.get(ME, headers=KIM_H).json()["devices"][0]["job"]
    assert shown["login_url"] == url and shown["user_code"] == "ABCD-1234"
    # 대시보드에서 취소하면 PC의 대기(wait)는 409 를 받고 멈춘다
    assert c.delete(ME + "/devices/" + device + "/jobs/" + job, headers=KIM_H).is_success
    assert c.post(step, headers=auth(token), json={"action": "wait"}).status_code == 409


def test_login_url_hosts_are_provider_specific():
    assert login_url_ok("https://chatgpt.com/auth/device", "codex")
    assert not login_url_ok("https://chatgpt.com/auth/device", "claude")
    assert not login_url_ok("https://claude.ai/oauth", "codex")
    assert login_url_ok("https://claude.ai/oauth")


def test_login_success_starts_auto_check_and_selects_pc(accounts):
    c, _ = accounts
    token, device = _device(c)
    assert c.get(ME, headers=KIM_H).json()["route"] in ("", None)
    _login(c, token, device)
    _report(c, token, "codex", True, account="kim@example.com", plan="self_serve_business_prolite", method="chatgpt")
    me = c.get(ME, headers=KIM_H).json()
    assert me["route"] == device
    assert me["accounts"]["codex"]["account"] == "kim@example.com"
    assert me["accounts"]["codex"]["plan"] == "self-serve-business-prolite"
    job = me["devices"][0]["job"]
    assert job["kind"] == "check" and job["auto"] and job["state"] == "pending" and job["provider"] == "codex"
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["auto"] is True and item["check"] is True and AUTO_CHECK.match(item["prompt"])
    ping = c.post(PC + "/ping", headers=auth(token), json=INFO).json()
    assert ping["job"] == item["job"] and ping["auto"] is True
    code = item["prompt"].rsplit(" ", 1)[1]
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": "start"}).is_success
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": "complete", "answer": code}).is_success
    check = c.get(ME, headers=KIM_H).json()["checks"]["codex"]
    assert check["ok"] is True


def test_failed_login_or_status_read_does_not_start_check(accounts):
    c, _ = accounts
    token, device = _device(c)
    _login(c, token, device, "claude")
    _report(c, token, "claude", False)
    me = c.get(ME, headers=KIM_H).json()
    assert me["devices"][0]["job"]["kind"] == "login" and me["devices"][0]["job"]["state"] == "complete"
    assert not me["route"]
    # 계정 상태 읽기는 로그인되어 있어도 응답 확인을 시작하지 않는다
    assert c.post(ME + "/devices/" + device + "/account", headers=KIM_H,
                  json={"provider": "claude", "action": "status"}).is_success
    _report(c, token, "claude", True)
    job = c.get(ME, headers=KIM_H).json()["devices"][0]["job"]
    assert job["kind"] == "status" and job["state"] == "complete" and not job["auto"]


def test_new_login_may_replace_pending_auto_check(accounts):
    c, _ = accounts
    token, device = _device(c)
    _login(c, token, device, "claude")
    _report(c, token, "claude", True)
    assert c.get(ME, headers=KIM_H).json()["devices"][0]["job"]["auto"]
    assert c.post(ME + "/devices/" + device + "/account", headers=KIM_H,
                  json={"provider": "codex", "action": "login"}).is_success


def test_auto_prompt_is_the_fixed_check_question():
    assert AUTO_CHECK.match(check_prompt("RDAX-0A1B2C"))
    assert not AUTO_CHECK.match(check_prompt("RDAX-0A1B2C") + " 그리고 파일을 지워")
    src = SOURCE.read_text(encoding="utf-8")
    # PC와 서버가 같은 고정 질문만 자동 실행한다
    pc = re.search(r'new Regex\(\s*@"(\^RD-AX[^"]+)"', src).group(1)
    assert pc == AUTO_CHECK.pattern


def test_connect_source_update_feedback_and_official_status_only():
    src = SOURCE.read_text(encoding="utf-8")
    body = src[src.index("async Task SelfUpdate()"):src.index("void UpdateLog(")]
    # 트레이에서 눌러도 창과 알림으로 결과가 보인다
    assert body.index("RestoreWindow();") < body.index("busy = true;")
    assert "최신 버전입니다" in body and "Note(message" in body
    # Codex 계정 · 요금제는 공식 app-server 의 account/read 로만 읽고, 로그인 파일은 열지 않는다
    assert "account/read" in src and "chatgptDeviceCode" in src
    assert "auth.json" not in src and ".credentials" not in src
    # 자동 응답 확인은 AutoAllowed(방금 로그인 · 3분 · 고정 질문)일 때만 승인 창 없이 실행한다
    assert "VerifyJob(origin, item, claude, true)" in src and "item.check && AutoAllowed(item)" in src
