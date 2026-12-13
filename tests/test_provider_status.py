"""Connect 0.4 공급자 연결 상태 점검(worker/provider_status.py)을 가짜 CLI 로 확인한다. 모델 호출·네트워크 없음."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("rdax_provider_status", ROOT / "worker" / "provider_status.py")
ps = importlib.util.module_from_spec(spec)
sys.modules["rdax_provider_status"] = ps
spec.loader.exec_module(ps)


def fake(tmp_path: Path, name: str, body: str) -> str:
    py = tmp_path / f"{name}.py"
    py.write_text(body, encoding="utf-8")
    if sys.platform == "win32":
        exe = tmp_path / f"{name}.cmd"
        exe.write_text(f'@"{sys.executable}" "{py}" %*\n', encoding="utf-8")
    else:
        exe = tmp_path / name
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    return str(exe)


CODEX_SIGNED_IN = r'''
import json, sys
if sys.argv[1:] == ["--version"]:
    print("codex-cli 0.177.0"); sys.exit(0)
if sys.argv[1:] == ["app-server"]:
    for line in sys.stdin:
        msg = json.loads(line)
        mid, m = msg.get("id"), msg.get("method")
        if m == "initialize":
            out = {"id": mid, "result": {"userAgent": "x"}}
        elif m == "account/read":
            assert msg["params"] == {"refreshToken": False}
            out = {"id": mid, "result": {"account": {"type": "chatgpt", "email": "someone@example.com", "planType": "plus"},
                                         "requiresOpenaiAuth": True}}
        elif m == "account/rateLimits/read":
            out = {"id": mid, "result": {"rateLimits": {"primary": {"usedPercent": 12, "windowDurationMins": 300, "resetsAt": 1800000000},
                                                         "secondary": None}}}
        else:
            continue
        print(json.dumps(out), flush=True)
    sys.exit(0)
sys.exit(2)
'''

CODEX_SIGNED_OUT = r'''
import json, sys
if sys.argv[1:] == ["--version"]:
    print("codex-cli 0.177.0"); sys.exit(0)
if sys.argv[1:] == ["app-server"]:
    for line in sys.stdin:
        msg = json.loads(line)
        if msg.get("method") == "initialize":
            print(json.dumps({"id": msg["id"], "result": {}}), flush=True)
        elif msg.get("method") == "account/read":
            print(json.dumps({"id": msg["id"], "result": {"account": None, "requiresOpenaiAuth": True}}), flush=True)
        elif msg.get("method") == "account/rateLimits/read":
            print(json.dumps({"id": msg["id"], "error": {"message": "not signed in"}}), flush=True)
    sys.exit(0)
'''

CODEX_OLD = r'''
import sys
if sys.argv[1:] == ["--version"]:
    print("codex-cli 0.100.0"); sys.exit(0)
if sys.argv[1:] == ["app-server"]:
    sys.exit(2)  # app-server 가 없는 오래된 CLI
if sys.argv[1:] == ["login", "status"]:
    print("Logged in using ChatGPT"); sys.exit(0)
'''


def which_for(mapping: dict[str, str]):
    return lambda name: mapping.get(name)


def test_codex_signed_in_reads_plan_and_limits_without_email(tmp_path):
    codex = fake(tmp_path, "codex", CODEX_SIGNED_IN)
    st = ps.check_provider("codex", which=which_for({"codex": codex}), timeout=20)
    assert st["installed"] is True and st["version"] == "0.177.0"
    assert st["auth"] == {"state": "signed_in", "method": "subscription"}
    assert st["plan"] == {"value": "plus", "source": "official"}
    assert st["limits"] == [{"window_minutes": 300, "used_percent": 12, "resets_at": "2027-01-15T08:00:00+00:00",
                             "source": "official"}]
    assert st["error_code"] is None and st["check_kind"] == "passive"
    assert "example.com" not in json.dumps(st)


def test_codex_signed_out(tmp_path):
    codex = fake(tmp_path, "codex", CODEX_SIGNED_OUT)
    st = ps.check_provider("codex", which=which_for({"codex": codex}), timeout=20)
    assert st["auth"]["state"] == "signed_out" and st["error_code"] == "signed_out"
    assert "로그인" in st["message"]


def test_codex_falls_back_to_login_status(tmp_path):
    codex = fake(tmp_path, "codex", CODEX_OLD)
    st = ps.check_provider("codex", which=which_for({"codex": codex}), timeout=20)
    assert st["auth"] == {"state": "signed_in", "method": "subscription"}
    assert st["plan"]["source"] == "unknown"


def test_claude_auth_status_json(tmp_path):
    signed_in = fake(tmp_path, "claude", "import json,sys\n"
                     "if sys.argv[1:]==['--version']: print('2.1.346 (Claude Code)'); sys.exit(0)\n"
                     "print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'email': 'a@b.co'})); sys.exit(0)\n")
    st = ps.check_provider("claude", which=which_for({"claude": signed_in}))
    assert st["version"] == "2.1.346" and st["auth"] == {"state": "signed_in", "method": "subscription"}
    assert "a@b.co" not in json.dumps(st)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    signed_out = fake(out_dir, "claude", "import json,sys\n"
                      "if sys.argv[1:]==['--version']: print('2.1.346 (Claude Code)'); sys.exit(0)\n"
                      "print(json.dumps({'loggedIn': False, 'authMethod': 'none'})); sys.exit(1)\n")
    st = ps.check_provider("claude", which=which_for({"claude": signed_out}))
    assert st["auth"]["state"] == "signed_out" and st["error_code"] == "signed_out"


def test_not_installed_not_allowed_and_no_status_command(tmp_path, monkeypatch):
    st = ps.check_provider("antigravity", which=which_for({}))
    assert st["installed"] is False and st["error_code"] == "not_installed" and "설치" in st["message"]
    st = ps.check_provider("codex", allowed=False, which=which_for({}))
    assert st["error_code"] == "not_allowed" and st["installed"] is None
    agy = fake(tmp_path, "agy", "print('1.5.22')\n")
    st = ps.check_provider("antigravity", which=which_for({"agy": agy}))
    assert st["installed"] is True and st["auth"]["state"] == "unknown" and st["error_code"] is None
    assert "자동으로 확인할 수 없습니다" in st["message"]
    for k in ("GOOGLE_CLOUD_PROJECT", "GOOGLE_GENAI_USE_VERTEXAI", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    gem = fake(tmp_path, "gemini", "print('0.40.0')\n")
    st = ps.check_provider("gemini_cli", which=which_for({"gemini": gem}))
    # 계정을 확인한 것이 아니므로 오류로 단정하지 않고 안내만 한다 (2026-12-14 Windows 실측 피드백)
    assert st["error_code"] is None and st["auth"]["state"] == "unknown" and "개인 Google 계정" in st["message"]
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "synthetic-project")
    st = ps.check_provider("gemini_cli", which=which_for({"gemini": gem}))
    assert st["error_code"] is None and "개인 Google 계정" not in st["message"]


def test_scrub_and_install_source():
    assert ps.epoch_to_iso(1799480047) == "2027-01-09T07:34:07+00:00" and ps.epoch_to_iso(None) is None
    assert ps.scrub("failed for someone@example.com token=abcdefghijkl") == "failed for [email] token=[hidden]"
    assert ps.install_source(r"C:\Users\u\AppData\Roaming\npm\codex.cmd") == "npm"
    assert ps.install_source(r"C:\Users\u\AppData\Local\Programs\OpenAI\Codex\bin\codex.exe") == "official_installer"


def test_check_all_covers_every_provider():
    rows = ps.check_all(which=which_for({}))
    assert [r["provider"] for r in rows] == list(ps.PROVIDERS)
