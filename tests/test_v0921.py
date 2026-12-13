"""v1.0.1 (v0.92.1 수정): Gemini 테스트 호출 실패 시 "256-color" 경고가 진짜 오류를 가리던 문제.

- gemini 실행 환경에 TERM=xterm-256color · COLORTERM=truecolor, 프로필 settings 에 ui.showCompatibilityWarnings=false
- 출력에서 경고·스택 잡음을 빼고 진짜 오류(stream-json 오류 이벤트 우선)를 뒤쪽 기준으로 보여 준다
- 알려진 오류(GCP 프로젝트 필요 등)는 한글 안내를 앞에 붙인다
- HOSTED_GEMINI_CLOUD_PROJECT → GOOGLE_CLOUD_PROJECT 로 gemini 에만 전달
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.hosted_cli import HostedCliError, gemini_error_hint, summarize_cli_error

from .test_v092 import KIM, ROOT, _fake, _manager

WARN = ("Warning: 256-color support not detected. Using a terminal with at least 256-color support is recommended "
        "for a better visual experience.")

# 실제 gemini-cli 0.73 이 refreshAuth 단계에서 ProjectIdRequiredError 로 죽을 때와 같은 모양 (경고가 맨 앞)
FAKE_GEMINI_FAIL = r'''
import json, os, sys
home = os.environ["HOME"]
with open(os.path.join(home, "env_exec.json"), "w", encoding="utf-8") as f:
    json.dump(dict(os.environ), f)
sys.stdin.read()
mode = open(os.path.join(home, "mode"), encoding="utf-8").read().strip() if os.path.exists(os.path.join(home, "mode")) else "project"
term = os.environ.get("TERM", "")
if "256color" not in term:
    sys.stderr.write("%(WARN)s\n")
if mode == "project":
    sys.stderr.write("Error: This account requires setting the GOOGLE_CLOUD_PROJECT or GOOGLE_CLOUD_PROJECT_ID env var. "
                     "See https://geminicli.com/docs/get-started/authentication/#set-gcp\n"
                     "    at setupUser (file:///gemini/bundle/chunk.js:334361:9)\n"
                     "    at async Config.refreshAuth (file:///gemini/bundle/chunk.js:1:1)\n")
    sys.exit(1)
if mode == "json":
    print(json.dumps({"type": "init", "session_id": "s1", "model": "auto"}))
    print(json.dumps({"type": "result", "status": "error",
                      "error": {"type": "Error", "message": "[API Error: Resource has been exhausted (e.g. check quota).]"}}))
    sys.stderr.write("    at Turn.run (file:///x.js:1:1) {\n  status: 429\n}\n")
    sys.exit(1)
sys.stderr.write("something odd happened\n")
sys.exit(1)
''' % {"WARN": WARN}


@pytest.fixture
def failing(tmp_path):
    bins = tmp_path / "bin"
    return {"codex": "", "gemini": _fake(bins, "gemini", FAKE_GEMINI_FAIL)}


def _connect(m, mode: str = "project") -> Path:
    path = m.prepare_profile(KIM, "gemini")
    (path / ".gemini" / "oauth_creds.json").write_text("{}", encoding="utf-8")
    (path / "mode").write_text(mode, encoding="utf-8")
    m.store.update(KIM, "gemini", status="connected")
    return path


def test_summarize_drops_warning_and_stack():
    out = f"{WARN}\nError: real problem here\n    at foo (x.js:1:1)\n    at bar (y.js:2:2)\n{{\n  status: 400\n}}\n"
    assert summarize_cli_error(out) == "Error: real problem here"
    js = json.dumps({"type": "result", "status": "error", "error": {"message": "API key not valid"}})
    assert summarize_cli_error(f"{WARN}\n{js}\n   at z (q.js:1:1)") == "API key not valid"
    assert summarize_cli_error(WARN) == ""
    long = "x" * 1000
    assert len(summarize_cli_error(f"Error: {long}")) == 300


def test_hints():
    assert "HOSTED_GEMINI_CLOUD_PROJECT" in gemini_error_hint("requires setting the GOOGLE_CLOUD_PROJECT env var")
    assert "한도" in gemini_error_hint("RESOURCE_EXHAUSTED quota")
    assert gemini_error_hint("something odd happened") == ""


def test_profile_and_env_quiet_color_warnings(tmp_path, failing):
    m = _manager(tmp_path, failing, gemini_cloud_project="my-gcp-123")
    path = m.prepare_profile(KIM, "gemini")
    settings = json.loads((path / ".gemini" / "settings.json").read_text(encoding="utf-8"))
    assert settings["ui"]["showCompatibilityWarnings"] is False
    assert settings["security"]["auth"]["selectedType"] == "oauth-personal"
    env = m.env_for("gemini", path)
    assert env["TERM"] == "xterm-256color" and env["COLORTERM"] == "truecolor" and env["NO_COLOR"] == "1"
    assert env["GOOGLE_CLOUD_PROJECT"] == "my-gcp-123"
    assert "GOOGLE_CLOUD_PROJECT" not in m.env_for("codex", m.profile_dir(KIM, "codex"))


def test_server_gcp_project_is_not_leaked_without_setting(tmp_path, failing, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "server-secret-project")
    m = _manager(tmp_path, failing)
    assert "GOOGLE_CLOUD_PROJECT" not in m.env_for("gemini", m.prepare_profile(KIM, "gemini"))


async def test_project_error_is_surfaced_with_hint(tmp_path, failing):
    m = _manager(tmp_path, failing)
    path = _connect(m, "project")
    with pytest.raises(HostedCliError) as ei:
        await m._exec(KIM, "gemini", "", "OK만")
    msg = str(ei.value)
    assert "256-color" not in msg and msg.startswith("gemini 종료 코드 1: ")
    assert "HOSTED_GEMINI_CLOUD_PROJECT" in msg and "GOOGLE_CLOUD_PROJECT or GOOGLE_CLOUD_PROJECT_ID" in msg
    assert "at setupUser" not in msg
    exec_env = json.loads((path / "env_exec.json").read_text(encoding="utf-8"))
    assert exec_env["TERM"] == "xterm-256color"
    res = await m.test(KIM, "gemini")
    assert not res["ok"] and "HOSTED_GEMINI_CLOUD_PROJECT" in res["message"]
    assert "256-color" not in m.store.get(KIM, "gemini")["last_error"]
    await m.shutdown()


async def test_stream_json_error_event_wins(tmp_path, failing):
    m = _manager(tmp_path, failing)
    _connect(m, "json")
    with pytest.raises(HostedCliError) as ei:
        await m._exec(KIM, "gemini", "", "OK만")
    msg = str(ei.value)
    assert "Resource has been exhausted" in msg and "한도" in msg and "status: 429" not in msg
    await m.shutdown()


async def test_unknown_error_shows_raw_tail(tmp_path, failing):
    m = _manager(tmp_path, failing)
    _connect(m, "other")
    with pytest.raises(HostedCliError) as ei:
        await m._exec(KIM, "gemini", "", "OK만")
    assert str(ei.value) == "gemini 종료 코드 1: something odd happened"
    await m.shutdown()


def test_config_and_version(tmp_path, monkeypatch):
    from core.api_server import VERSION
    from core.config import load_settings
    from core.hosted_cli import build_manager

    from core.versions import PLATFORM
    assert VERSION == PLATFORM
    assert "HOSTED_GEMINI_CLOUD_PROJECT=" in (ROOT / ".env.example").read_text(encoding="utf-8")
    monkeypatch.setenv("HOSTED_GEMINI_CLOUD_PROJECT", "team-gcp-1")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    settings = load_settings(tmp_path / "none.env", mock=True)
    assert settings.hosted_gemini_cloud_project == "team-gcp-1"
    (tmp_path / "data").mkdir(exist_ok=True)
    assert build_manager(settings).gemini_cloud_project == "team-gcp-1"
