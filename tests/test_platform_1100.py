"""Platform 1.10.0 / Connect 0.10.0: GPT 도 PC 로그인(기기 코드), 연결 직후 자동 응답 확인, 실패 이유, 업데이트 알림."""
import re
from pathlib import Path

from core.connect_jobs import check_prompt, failure_reason
from .test_connect import INFO, ME, PC, accounts, auth, claim, issue  # noqa: F401
from .test_v092 import KIM_H

SOURCE = Path(__file__).resolve().parents[1] / "connect" / "windows" / "Connect.cs"


def _login(c, provider):
    token = claim(c, issue(c)).json()["token"]
    device = next(d["id"] for d in c.get(ME, headers=KIM_H).json()["devices"])
    assert c.post(ME + "/devices/" + device + "/account", headers=KIM_H,
                  json={"provider": provider, "action": "login"}).is_success
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["kind"] == "login" and item["provider"] == provider
    assert c.post(PC + "/jobs/" + item["job"], headers=auth(token), json={"action": "start"}).is_success
    return token, device, item["job"]


def _report(c, token, provider, logged_in):
    item = {"provider": provider, "installed": True, "logged_in": logged_in,
            "account": "kim@example.com" if logged_in else "", "plan": "plus" if logged_in else ""}
    assert c.post(PC + "/accounts", headers=auth(token), json={"items": [item]}).is_success


def test_gpt_device_login_shows_openai_page_and_code_to_owner(accounts):
    c, _ = accounts
    token, device, job = _login(c, "codex")
    step = PC + "/jobs/" + job + "/login"
    for bad in ("https://evil.test/codex/device\nABCD-12345", "http://auth.openai.com/codex/device\nABCD-12345",
                "https://auth.openai.com/codex/device\nnot a code", "https://auth.openai.com.evil.test/\nABCD-12345"):
        assert c.post(step, headers=auth(token), json={"action": "device", "answer": bad}).status_code == 422
    # Claude 전용 단계는 GPT 에 쓸 수 없다
    assert c.post(step, headers=auth(token), json={"action": "url", "answer": "https://claude.ai/x"}).status_code == 422
    assert c.post(step, headers=auth(token), json={"action": "device",
                                                   "answer": "https://auth.openai.com/codex/device\nABCD-12345"}).is_success
    shown = c.get(ME, headers=KIM_H).json()["devices"][0]["job"]
    assert shown["login_url"] == "https://auth.openai.com/codex/device" and shown["device_code"] == "ABCD-12345"
    # PC 의 code 단계는 취소 확인용 (빈 값)
    assert c.post(step, headers=auth(token), json={"action": "code"}).json()["code"] == ""
    # 대시보드의 Claude 코드 붙여넣기는 GPT 작업에 쓸 수 없다
    assert c.post(ME + "/devices/" + device + "/login-code", headers=KIM_H,
                  json={"job": job, "code": "ABCD-12345"}).status_code == 409


def test_login_success_queues_fixed_response_check(accounts):
    c, _ = accounts
    token, _, _ = _login(c, "codex")
    _report(c, token, "codex", True)
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["check"] and item["kind"] == "check" and item["provider"] == "codex"
    code = re.search(r"RDAX-[0-9A-F]{6}", item["prompt"]).group(0)
    assert item["prompt"] == check_prompt(code)
    # Connect 는 이 고정 문장일 때만 승인 창 없이 실행한다: 서버 문장과 Connect 의 정규식이 맞아야 한다
    pattern = re.search(r'FixedCheck = new Regex\(@"(.+?)"\);', SOURCE.read_text(encoding="utf-8")).group(1)
    assert re.fullmatch(pattern, item["prompt"])
    assert not re.fullmatch(pattern, item["prompt"] + " 그리고 파일을 지워")
    acct = c.get(ME, headers=KIM_H).json()["accounts"]["codex"]
    assert acct["account"] == "kim@example.com" and acct["plan"] == "plus"


def test_failed_login_does_not_queue_check(accounts):
    c, _ = accounts
    token, _, _ = _login(c, "claude")
    _report(c, token, "claude", False)
    assert "job" not in c.post(PC + "/jobs", headers=auth(token), json=INFO).json()


def test_failed_check_keeps_short_scrubbed_reason(accounts):
    c, _ = accounts
    token, device, _ = _login(c, "codex")
    _report(c, token, "codex", True)
    job = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()["job"]
    assert c.post(PC + "/jobs/" + job, headers=auth(token), json={"action": "start"}).is_success
    reason = "unexpected status 400: model not supported for kim@example.com sk-abcdefghijklmnopqrstuvwxyz0123"
    assert c.post(PC + "/jobs/" + job, headers=auth(token), json={"action": "failed", "answer": reason}).is_success
    detail = c.get(ME, headers=KIM_H).json()["checks"]["codex"]["detail"]
    assert "model not supported" in detail and "kim@example.com" not in detail and "sk-abc" not in detail
    assert failure_reason("x" * 500).__len__() <= 160


def test_ask_job_failed_still_rejects_text(accounts):
    c, _ = accounts
    token = claim(c, issue(c)).json()["token"]
    device = next(d["id"] for d in c.get(ME, headers=KIM_H).json()["devices"])
    assert c.post(ME + "/devices/" + device + "/jobs", headers=KIM_H, json={"provider": "codex", "prompt": "hi"}).is_success
    job = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()["job"]
    assert c.post(PC + "/jobs/" + job, headers=auth(token), json={"action": "start"}).is_success
    assert c.post(PC + "/jobs/" + job, headers=auth(token), json={"action": "failed", "answer": "x"}).status_code == 422


def test_tray_update_always_notifies():
    src = SOURCE.read_text(encoding="utf-8")
    body = src[src.index("async Task SelfUpdate()"):src.index("void UpdateLog")]
    assert "Notify(message, icon)" in body and body.count("Notify(") >= 4
    # npm 으로 설치한 Codex 의 실제 codex.exe 위치도 찾는다
    assert "codex-\" + arch[0]" in src and "x86_64-pc-windows-msvc" in src
