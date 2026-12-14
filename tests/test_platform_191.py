"""Platform 1.9.1 / Connect 0.9.1: Claude 코드 붙여넣기 로그인, Windows 기본 C# 5 컴파일러 호환."""
import re
from pathlib import Path

from .test_connect import INFO, ME, PC, accounts, auth, claim, issue  # noqa: F401
from .test_v092 import KIM_H, LEE_H

SOURCE = Path(__file__).resolve().parents[1] / "connect" / "windows" / "Connect.cs"


def _blocks(src: str, keyword: str):
    for m in re.finditer(rf"\b{keyword}\b", src):
        j = src.find("{", m.end())
        if not re.fullmatch(r"\s*(\([^)]*\))?\s*", src[m.end():j]):
            continue
        depth, k = 0, j
        while True:
            depth += {"{": 1, "}": -1}.get(src[k], 0)
            if depth == 0:
                break
            k += 1
        yield src.count("\n", 0, j) + 1, src[j:k]


def test_connect_source_has_no_await_in_catch_or_finally():
    """트레이 업데이트 · Install.cmd 는 Windows 기본 csc(C# 5)로 컴파일한다. C# 5 는 catch · finally 안 await 를
    허용하지 않는다(CS1985). 0.8.0 / 0.9.0 업데이트가 이 오류로 실패했다."""
    src = SOURCE.read_text(encoding="utf-8")
    src = re.sub(r'@"(?:[^"]|"")*"|"(?:\\.|[^"\\])*"', '""', src)
    src = re.sub(r"//[^\n]*", "", src)
    bad = [line for kw in ("catch", "finally") for line, body in _blocks(src, kw) if re.search(r"\bawait\b", body)]
    assert bad == [], f"await inside catch/finally near lines {bad}"
    for feature in (r'\$"', r"\?\.", r"\bnameof\(", r"\bwhen \("):
        assert not re.search(feature, src), feature


def _login(c):
    token = claim(c, issue(c)).json()["token"]
    device = next(d["id"] for d in c.get(ME, headers=KIM_H).json()["devices"])
    assert c.post(ME + "/devices/" + device + "/account", headers=KIM_H,
                  json={"provider": "claude", "action": "login"}).is_success
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["kind"] == "login"
    return token, device, item["job"]


def test_claude_code_paste_login_relays_code_once_and_never_shows_it(accounts):
    c, _ = accounts
    token, device, job = _login(c)
    step = PC + "/jobs/" + job + "/login"
    # 시작 전에는 주소를 받지 않는다
    assert c.post(step, headers=auth(token), json={"action": "url", "answer": "https://claude.ai/x"}).status_code == 409
    assert c.post(PC + "/jobs/" + job, headers=auth(token), json={"action": "start"}).is_success
    for bad in ("https://evil.test/claude.ai", "http://claude.ai/oauth", "https://claude.ai.evil.test/", "javascript:alert(1)"):
        assert c.post(step, headers=auth(token), json={"action": "url", "answer": bad}).status_code == 422
    url = "https://claude.ai/oauth/authorize?code=true&client_id=x&state=y"
    assert c.post(step, headers=auth(token), json={"action": "url", "answer": url}).is_success
    shown = c.get(ME, headers=KIM_H).json()["devices"][0]["job"]
    assert shown["login_url"] == url and not shown["code_sent"] and "login_code" not in shown
    # 아직 코드가 없으면 빈 값
    assert c.post(step, headers=auth(token), json={"action": "code"}).json()["code"] == ""
    submit = ME + "/devices/" + device + "/login-code"
    assert c.post(submit, headers=LEE_H, json={"job": job, "code": "abc#def123"}).status_code == 404
    assert c.post(submit, headers=KIM_H, json={"job": job, "code": "has space"}).status_code == 422
    assert c.post(submit, headers=KIM_H, json={"job": job, "code": "abc#def123"}).is_success
    assert c.post(submit, headers=KIM_H, json={"job": job, "code": "again#2222"}).status_code == 409
    me = c.get(ME, headers=KIM_H).json()
    assert "abc#def123" not in str(me) and me["devices"][0]["job"]["code_sent"]
    # PC는 한 번만 받는다
    assert c.post(step, headers=auth(token), json={"action": "code"}).json()["code"] == "abc#def123"
    assert c.post(step, headers=auth(token), json={"action": "code"}).json()["code"] == ""


def test_running_claude_login_can_be_cancelled(accounts):
    c, _ = accounts
    token, device, job = _login(c)
    assert c.post(PC + "/jobs/" + job, headers=auth(token), json={"action": "start"}).is_success
    assert c.delete(ME + "/devices/" + device + "/jobs/" + job, headers=KIM_H).is_success
    assert c.post(PC + "/jobs/" + job + "/login", headers=auth(token), json={"action": "code"}).status_code == 409
