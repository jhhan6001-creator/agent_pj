"""v0.92: PC 무설치 「내 AI 연결」 (서버 호스팅 격리 CLI + 브라우저 인증).

실제 codex / gemini 대신 같은 출력 형식을 흉내 내는 가짜 CLI(파이썬 스크립트)로 검증한다.
- 가짜 codex : `login --device-auth` 는 codex-cli 0.177 과 같은 안내 문구를 출력하고 승인 표시 파일이 생기면 auth.json 을 만든다
- 가짜 gemini: 인자 없이 실행하면 터미널(TTY)이 아니면 거부한다 (실제 Gemini CLI 0.73 과 같음) → PTY 경로를 검증
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from core.api_server import create_app
from core.crypto_vault import CredentialStore, Vault
from core.db_v092_migration import SCHEMA_VERSION, check, migrate
from core.db_v13_migration import check as check_v13
from core.db_v09_migration import migrate as migrate_v09
from core.hosted_cli import (HostedAuthExpired, HostedCliManager, check_engine, clean_output, is_auth_error,
                             parse_codex_device, parse_gemini_url, profile_hash, sanitized_env)
from core.llm_clients import LLMClient, requester_scope
from core.worker_hub import WorkerHub, WorkerPrefs, serve_worker_socket

from .conftest import make_engine

ROOT = Path(__file__).resolve().parent.parent
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
KIM = "kim@example.com"
LEE = "lee@example.com"
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}
LEE_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEE}
SERVER_SECRETS = {"OPENAI_API_KEY": "sk-server-openai", "GEMINI_API_KEY": "AIza-server-gemini",
                  "ANTHROPIC_API_KEY": "sk-ant-server", "GOOGLE_API_KEY": "AIza-server-google",
                  "OPENROUTER_API_KEY": "sk-or-server", "SLACK_BOT_TOKEN": "xoxb-server", "SLACK_APP_TOKEN": "xapp-server",
                  "CREDENTIAL_MASTER_KEY": "o2xlCsgQwlWNWMtIlfgywdV7v6OPKokCABsjFvY6Dog=", "EZTEM_TOKEN": "ezt_server", "GOOGLE_GENAI_USE_VERTEXAI": "true"}
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="PTY 경로는 POSIX 에서 검증 (Windows 는 pywinpty)")


# ------------------------------------------------------------------ 가짜 CLI
def _jwt(email: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJub25lIn0.{body}.sig"


FAKE_CODEX = r'''
import json, os, sys, time
home = os.environ["CODEX_HOME"]
args = sys.argv[1:]
def dump(name):
    with open(os.path.join(home, name), "w", encoding="utf-8") as f:
        json.dump(dict(os.environ), f)
if args[:2] == ["login", "--device-auth"]:
    dump("env_login.json")
    if os.path.exists(os.path.join(home, "..", "no_device_code")):
        print("Starting local login server on http://localhost:1455.\nIf your browser did not open, navigate to this URL:\n\n"
              "https://auth.openai.com/oauth/authorize?response_type=code&client_id=app_x&redirect_uri=http%%3A%%2F%%2Flocalhost%%3A1455", flush=True)
        time.sleep(30)
        sys.exit(1)
    print("Welcome to Codex [v0.177.1]\n\x1b[2mOpenAI's command-line coding agent\x1b[0m\n", flush=True)
    print("Follow these steps to sign in with ChatGPT using device code authorization:\n", flush=True)
    print("1. Open this link in your browser and sign in to your account\n   \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n", flush=True)
    print("2. Enter this one-time code \x1b[90m(expires in 15 minutes)\x1b[0m\n   \x1b[94mWXYZ-12345\x1b[0m\n", flush=True)
    for _ in range(600):
        if os.path.exists(os.path.join(home, "approve")):
            with open(os.path.join(home, "auth.json"), "w", encoding="utf-8") as f:
                json.dump({"auth_mode": "chatgpt", "tokens": {"id_token": "%(JWT)s"}}, f)
            print("Successfully logged in.", flush=True)
            sys.exit(0)
        if os.path.exists(os.path.join(home, "deny")):
            print("Error logging in: device code expired", flush=True)
            sys.exit(1)
        time.sleep(0.05)
    sys.exit(2)
if args[:2] == ["login", "status"]:
    ok = os.path.exists(os.path.join(home, "auth.json"))
    print("Logged in using ChatGPT" if ok else "Not logged in")
    sys.exit(0 if ok else 1)
if args and args[0] == "exec":
    dump("env_exec.json")
    with open(os.path.join(home, "argv_exec.json"), "w", encoding="utf-8") as f:
        json.dump(args, f)
    src = sys.stdin.read()
    if os.path.exists(os.path.join(home, "expire")) or not os.path.exists(os.path.join(home, "auth.json")):
        print("ERROR: unexpected status 401 Unauthorized: Your refresh token has expired. Please log in again.")
        sys.exit(1)
    if os.path.exists(os.path.join(home, "slow")):
        time.sleep(1.0)
    out = args[args.index("-o") + 1]
    with open(out, "w", encoding="utf-8") as f:
        f.write(os.environ.get("FAKE_REPLY") or ("OK" if "OK만" in src else "GPT:" + src[-40:]))
    print("codex working...")
    sys.exit(0)
sys.exit(9)
''' % {"JWT": _jwt("kim.member@gmail.com")}

FAKE_GEMINI = r'''
import json, os, sys, time
home = os.environ["HOME"]
gdir = os.path.join(home, ".gemini")
args = sys.argv[1:]
def dump(name):
    with open(os.path.join(home, name), "w", encoding="utf-8") as f:
        json.dump(dict(os.environ), f)
if "-p" in args:
    dump("env_exec.json")
    with open(os.path.join(home, "argv_exec.json"), "w", encoding="utf-8") as f:
        json.dump(args, f)
    src = sys.stdin.read()
    if os.path.exists(os.path.join(home, "expire")) or not os.path.exists(os.path.join(gdir, "oauth_creds.json")):
        sys.stderr.write("Manual authorization is required but the current session is non-interactive.\n")
        sys.exit(41)
    reply = "OK" if "OK만" in src else "GEM:" + src[-30:]
    print(json.dumps({"type": "init", "session_id": "s1"}))
    for i in range(0, len(reply), 3):
        print(json.dumps({"type": "message", "role": "assistant", "content": reply[i:i + 3], "delta": True}))
    print(json.dumps({"type": "result", "status": "success"}))
    sys.exit(0)
dump("env_login.json")
if not sys.stdin.isatty():
    print("Error: The --prompt-interactive flag cannot be used when input is piped from stdin.")
    sys.exit(42)
settings = json.load(open(os.path.join(gdir, "settings.json"), encoding="utf-8"))
assert settings["security"]["auth"]["selectedType"] == "oauth-personal"
assert os.environ.get("NO_BROWSER") == "true"
while True:
    print("\x1b[?1049hPlease visit the following URL to authorize the application:\n\n"
          "https://accounts.google.com/o/oauth2/v2/auth?redirect_uri=https%3A%2F%2Fcodeassist.google.com%2Fauthcode"
          "&access_type=offline&code_challenge_method=S256&state=abc123&client_id=fake.apps.googleusercontent.com\n", flush=True)
    code = input("Enter the authorization code: ").strip()
    if code == "GOODCODE":
        with open(os.path.join(gdir, "oauth_creds.json"), "w", encoding="utf-8") as f:
            json.dump({"access_token": "ya29.x", "refresh_token": "1//r"}, f)
        with open(os.path.join(gdir, "google_accounts.json"), "w", encoding="utf-8") as f:
            json.dump({"active": "kim.member@gmail.com", "old": []}, f)
        print("Authentication succeeded", flush=True)
        time.sleep(60)
        sys.exit(0)
    print("Failed to authenticate with authorization code:invalid_grant", flush=True)
    print("Failed to authenticate with user code. Retrying...", flush=True)
'''


def _fake(tmp: Path, name: str, body: str) -> str:
    tmp.mkdir(parents=True, exist_ok=True)
    py = tmp / f"{name}.py"
    py.write_text(body, encoding="utf-8")
    if sys.platform == "win32":
        exe = tmp / f"{name}.cmd"
        exe.write_text(f'@"{sys.executable}" "{py}" %*\n', encoding="utf-8")
    else:
        exe = tmp / name
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    return str(exe)


@pytest.fixture
def clis(tmp_path):
    bins = tmp_path / "bin"
    return {"codex": _fake(bins, "codex", FAKE_CODEX), "gemini": _fake(bins, "gemini", FAKE_GEMINI)}


@pytest.fixture
def secrets_env(monkeypatch):
    for k, v in SERVER_SECRETS.items():
        monkeypatch.setenv(k, v)


def _manager(tmp_path: Path, clis: dict, **kw) -> HostedCliManager:
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    return HostedCliManager(data_dir=data, db_path=data / "bb.db", binaries=clis, prefs=kw.pop("prefs", None), **kw)


async def _wait(m: HostedCliManager, email: str, sid: str, statuses: tuple[str, ...], timeout: float = 15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        s = m.session_for(email, sid)
        if s.status in statuses:
            return s
        await asyncio.sleep(0.05)
    raise AssertionError(f"상태 {statuses} 대기 시간 초과: {m.session_for(email, sid).status} {m.session_for(email, sid).output[-300:]}")


def _connect_codex(m: HostedCliManager, email: str) -> Path:
    """테스트용: 로그인된 codex 프로필을 바로 만든다."""
    path = m.prepare_profile(email, "codex")
    (path / "auth.json").write_text(json.dumps({"tokens": {"id_token": _jwt(email)}}), encoding="utf-8")
    m.store.update(email, "codex", status="connected")
    return path


# ------------------------------------------------------------------ 1. 마이그레이션
def test_v091_db_migrates_to_v092(tmp_path):
    db = tmp_path / "blackboard.db"
    sqlite3.connect(db).close()
    migrate_v09(db, backup=False)  # v0.91 = user_version 11
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS projects (project_id TEXT PRIMARY KEY, data_json TEXT, updated_at TEXT)")
        conn.execute("INSERT INTO projects(project_id, data_json, updated_at) VALUES ('p1', '{}', 'now')")
        conn.execute("INSERT INTO worker_prefs VALUES ('a@x.com', 'claude', 1, 'now'), ('b@x.com', 'codex', 1, 'now')")
        conn.execute("INSERT INTO user_llm_credentials(user_email, provider, encrypted_api_key, key_last4, preferred_model, "
                     "is_active, created_at, updated_at) VALUES ('a@x.com', 'anthropic', 'enc', '...1234', '', 1, 'n', 'n'),"
                     " ('a@x.com', 'openai', 'enc', '...5678', '', 1, 'n', 'n')")
    assert check(db)["version"] == 11
    res = migrate(db)
    assert res["changed"] and res["from_version"] == 11 and res["to_version"] == SCHEMA_VERSION == 12
    assert res["backup"] and Path(res["backup"]).exists() and "before_v0.92" in res["backup"]
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 12
        cols = {r[1] for r in conn.execute("PRAGMA table_info(user_cli_profiles)")}
        assert {"user_email", "engine", "profile_hash", "status", "account_hint", "last_verified_at", "last_used_at",
                "last_error", "updated_at"} <= cols
        prefs = dict(conn.execute("SELECT user_email, preferred_engine FROM worker_prefs").fetchall())
        assert prefs == {"a@x.com": "", "b@x.com": "codex"}
        creds = dict(conn.execute("SELECT provider, is_active FROM user_llm_credentials").fetchall())
        assert creds == {"anthropic": 0, "openai": 1}  # 행은 지우지 않고 비활성화만
        with pytest.raises(sqlite3.IntegrityError):  # engine CHECK 제약 = codex / gemini 만
            conn.execute("INSERT INTO user_cli_profiles(user_email, engine, profile_hash, updated_at) "
                         "VALUES ('a@x.com', 'claude', 'h', 'n')")
    assert migrate(db)["changed"] is False
    assert check(db)["missing_tables"] == []
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "migrate_v092.py"), "--check"], capture_output=True,
                       text=True, encoding="utf-8", env={**os.environ, "DATA_DIR": str(tmp_path), "RD_AX_ENV": "test"})
    assert r.returncode == 0, r.stderr


def test_engine_startup_runs_v092_migration(settings):
    engine = make_engine(settings)
    latest = check_v13(settings.db_path)
    assert latest["version"] == 13 and latest["missing_columns"] == []
    assert engine.llm.hosted_cli is engine.hosted_cli if hasattr(engine.llm, "hosted_cli") else True


# ------------------------------------------------------------------ 2. 순수 함수 (파서 · 시크릿 위생)
def test_parsers_handle_real_and_variant_formats():
    real = ("Welcome to Codex\n\x1b[1mFollow these steps to sign in with ChatGPT using device code authorization:\x1b[0m\n\n"
            "1. Open this link in your browser and sign in to your account\n   \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n\n"
            "2. Enter this one-time code \x1b[90m(expires in 15 minutes)\x1b[0m\n   \x1b[94mABCD-EFGHJ\x1b[0m\n")
    assert parse_codex_device(real) == ("https://auth.openai.com/codex/device", "ABCD-EFGHJ")
    assert parse_codex_device("Visit https://auth.openai.com/activate?x=1. Your user code: Q7RT-8KLM") == (
        "https://auth.openai.com/activate?x=1", "Q7RT-8KLM")
    assert parse_codex_device("Preparing device code login…") == ("", "")
    wrapped = ("Please visit the following URL to authorize the application:\n\n"
               "https://accounts.google.com/o/oauth2/v2/auth?redirect_uri=https%3A%2F%2Fcode\r\nassist.google.com&state=s1\n\n"
               "Enter the authorization code: ")
    assert parse_gemini_url(wrapped) == "https://accounts.google.com/o/oauth2/v2/auth?redirect_uri=https%3A%2F%2Fcodeassist.google.com&state=s1"
    assert parse_gemini_url("\x1b[2Khttps://accounts.google.com/o/oauth2/auth?a=1&state=z") == "https://accounts.google.com/o/oauth2/auth?a=1&state=z"
    assert parse_gemini_url("no url") == ""
    assert clean_output("\x1b[31mred\x1b[0m\r\n") == "red\n"
    assert is_auth_error("Error: 401 Unauthorized") and is_auth_error("Manual authorization is required")
    assert not is_auth_error("rate limit exceeded")
    with pytest.raises(ValueError, match="Claude"):
        check_engine("claude")
    with pytest.raises(ValueError):
        check_engine("anthropic")
    assert check_engine(" Codex ") == "codex"
    assert profile_hash("Kim@Example.com") == profile_hash("kim@example.com") and len(profile_hash(KIM)) == 16


def test_sanitized_env_drops_every_server_secret(monkeypatch):
    base = {**SERVER_SECRETS, "PATH": "/usr/bin", "HTTPS_PROXY": "http://proxy:8080", "CODEX_HOME": "/srv/shared",
            "MY_SERVICE_TOKEN": "t", "CF_ACCESS_AUD": "aud", "SOME_PASSWORD": "p", "LANG": "ko_KR.UTF-8"}
    env = sanitized_env({"CODEX_HOME": "/profile"}, base=base)
    for k in (*SERVER_SECRETS, "MY_SERVICE_TOKEN", "CF_ACCESS_AUD", "SOME_PASSWORD"):
        assert k not in env, k
    assert env["CODEX_HOME"] == "/profile" and env["PATH"] == "/usr/bin" and env["HTTPS_PROXY"] and env["NO_COLOR"] == "1"


# ------------------------------------------------------------------ 3. 프로필 격리
def test_profiles_are_isolated_per_member_and_reject_links(tmp_path, clis):
    m = _manager(tmp_path, clis)
    a = m.prepare_profile(KIM, "codex")
    b = m.prepare_profile(LEE, "codex")
    g = m.prepare_profile(KIM, "gemini")
    root = (tmp_path / "data" / "cli_profiles").resolve()
    assert a != b and a.parent == g.parent and a.parent.name == profile_hash(KIM)
    assert KIM not in str(a) and "kim" not in a.parent.name  # 이메일 원문을 폴더명으로 쓰지 않는다
    assert a.resolve().is_relative_to(root) and b.resolve().is_relative_to(root)
    assert 'cli_auth_credentials_store = "file"' in (a / "config.toml").read_text(encoding="utf-8")
    gs = json.loads((g / ".gemini" / "settings.json").read_text(encoding="utf-8"))
    assert gs["security"]["auth"]["selectedType"] == "oauth-personal"
    # 사용자가 config.toml 을 바꿔도 file 저장소로 다시 강제
    (a / "config.toml").write_text('cli_auth_credentials_store = "keyring"\nmodel = "gpt-5.5"\n', encoding="utf-8")
    m.prepare_profile(KIM, "codex")
    text = (a / "config.toml").read_text(encoding="utf-8")
    assert 'cli_auth_credentials_store = "file"' in text and "keyring" not in text and 'model = "gpt-5.5"' in text
    env_a, env_b = m.env_for("codex", a), m.env_for("codex", b)
    assert env_a["CODEX_HOME"] != env_b["CODEX_HOME"]
    env_g = m.env_for("gemini", g)
    assert env_g["GEMINI_CLI_HOME"] == env_g["HOME"] == env_g["USERPROFILE"] == str(g) and env_g["NO_BROWSER"] == "true"
    if sys.platform != "win32":
        evil = tmp_path / "outside"
        evil.mkdir()
        link_user = root / profile_hash("evil@example.com")
        link_user.symlink_to(evil, target_is_directory=True)
        with pytest.raises(ValueError):
            m.profile_dir("evil@example.com", "codex")
    with pytest.raises(ValueError):
        m.profile_dir("", "codex")
    with pytest.raises(ValueError):
        m.profile_dir(KIM, "claude")


# ------------------------------------------------------------------ 4. Codex device_poll
async def test_codex_device_flow_connects_and_isolates_env(tmp_path, clis, secrets_env):
    m = _manager(tmp_path, clis)
    assert m.server_engines() == ["codex", "gemini"]
    out = await m.start_auth(KIM, "codex")
    assert out["flow"] == "device_poll" and out["status"] == "awaiting_user", out
    assert out["verification_url"] == "https://auth.openai.com/codex/device" and out["user_code"] == "WXYZ-12345"
    assert 0 < out["expires_in_s"] <= 600 and len(out["session_id"]) == 32
    path = m.profile_dir(KIM, "codex")
    (path / "approve").write_text("1")  # 팀원이 브라우저에서 승인
    s = await _wait(m, KIM, out["session_id"], ("connected", "failed"))
    assert s.status == "connected", s.message
    row = m.store.get(KIM, "codex")
    assert row["status"] == "connected" and row["last_verified_at"] and row["account_hint"] == "ki***@gmail.com"
    assert row["profile_hash"] == profile_hash(KIM)
    login_env = json.loads((path / "env_login.json").read_text(encoding="utf-8"))
    for k in SERVER_SECRETS:
        assert k not in login_env, k
    assert login_env["CODEX_HOME"] == str(path)
    # 추론: 도구 차단 플래그 + 서버 키 제거
    text, usage = await m.run(KIM, system="규칙", prompt="회로 검토", provider="claude")
    assert text.startswith("GPT:") and "회로 검토" in text
    assert usage == {**usage, "provider": "hosted_cli", "model": "codex-subscription", "input_tokens": 0,
                     "output_tokens": 0, "via": "hosted_cli", "billed_to": KIM}
    argv = json.loads((path / "argv_exec.json").read_text(encoding="utf-8"))
    for flag in ("--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "shell_tool", "unified_exec", "apps"):
        assert flag in argv
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    exec_env = json.loads((path / "env_exec.json").read_text(encoding="utf-8"))
    for k in SERVER_SECRETS:
        assert k not in exec_env, k
    assert m.store.get(KIM, "codex")["last_used_at"]
    await m.shutdown()


async def test_codex_denied_and_replaced_sessions(tmp_path, clis):
    m = _manager(tmp_path, clis)
    first = await m.start_auth(KIM, "codex")
    proc = m.sessions[first["session_id"]].proc
    second = await m.start_auth(KIM, "codex")  # 같은 엔진 새 세션 → 기존 대기 프로세스 종료
    assert m.sessions[first["session_id"]].status == "cancelled"
    await asyncio.sleep(0.3)
    assert proc.returncode is not None
    (m.profile_dir(KIM, "codex") / "deny").write_text("1")
    s = await _wait(m, KIM, second["session_id"], ("failed",))
    assert "다시" in s.message and m.store.get(KIM, "codex")["status"] != "connected"
    await m.shutdown()


async def test_codex_without_device_code_setting_fails_with_guide(tmp_path, clis):
    m = _manager(tmp_path, clis)
    (m.root / profile_hash(KIM)).mkdir(parents=True)
    (m.root / profile_hash(KIM) / "no_device_code").write_text("1")
    out = await m.start_auth(KIM, "codex")
    assert out["status"] == "failed" and "기기 코드" in out["message"]
    await asyncio.sleep(0.3)
    assert m.sessions[out["session_id"]].proc.returncode is not None
    await m.shutdown()


async def test_shutdown_kills_pending_auth_processes(tmp_path, clis):
    m = _manager(tmp_path, clis)
    out = await m.start_auth(KIM, "codex")
    proc = m.sessions[out["session_id"]].proc
    assert proc.returncode is None
    await m.shutdown()
    await asyncio.sleep(0.3)
    assert proc.returncode is not None and m.sessions[out["session_id"]].status == "cancelled"


# ------------------------------------------------------------------ 5. Gemini code_submit (PTY)
@posix_only
async def test_gemini_code_flow_via_pty(tmp_path, clis, secrets_env):
    m = _manager(tmp_path, clis)
    out = await m.start_auth(KIM, "gemini")
    assert out["flow"] == "code_submit" and out["status"] == "awaiting_code", out
    assert out["verification_url"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "state=abc123" in out["verification_url"] and out["user_code"] == ""
    # 잘못된 코드 → failed + 한글 안내
    await m.submit_code(KIM, out["session_id"], "WRONG")
    s = await _wait(m, KIM, out["session_id"], ("failed", "connected"))
    assert s.status == "failed" and "인증 코드" in s.message
    with pytest.raises(ValueError):
        await m.submit_code(KIM, out["session_id"], "GOODCODE")  # 끝난 세션
    # 다시 연결 → 올바른 코드
    out = await m.start_auth(KIM, "gemini")
    with pytest.raises(ValueError):
        await m.submit_code(KIM, out["session_id"], "bad code\nrm -rf")  # 공백·줄바꿈 거부
    await m.submit_code(KIM, out["session_id"], "  GOODCODE  ")
    s = await _wait(m, KIM, out["session_id"], ("connected", "failed"))
    assert s.status == "connected", s.message
    row = m.store.get(KIM, "gemini")
    assert row["status"] == "connected" and row["account_hint"] == "ki***@gmail.com" and row["last_verified_at"]
    path = m.profile_dir(KIM, "gemini")
    login_env = json.loads((path / "env_login.json").read_text(encoding="utf-8"))
    exec_env = json.loads((path / "env_exec.json").read_text(encoding="utf-8"))
    for env in (login_env, exec_env):
        for k in SERVER_SECRETS:
            assert k not in env, k
        assert env["GEMINI_CLI_HOME"] == env["HOME"] == env["USERPROFILE"] == str(path)
    argv = json.loads((path / "argv_exec.json").read_text(encoding="utf-8"))
    assert "--skip-trust" in argv
    assert argv[argv.index("--extensions") + 1] == "none" and "__eztem_no_mcp__" in argv
    assert argv[argv.index("--approval-mode") + 1] == "default"
    text, usage = await m.run(KIM, system="", prompt="요약해줘", provider="gemini")
    assert text.startswith("GEM:") and usage["model"] == "gemini-subscription"
    await m.shutdown()


# ------------------------------------------------------------------ 6. 소유권 · API · Claude 차단
def _api_engine(settings, clis):
    settings.lead_emails = ("lead@example.com",)
    settings.hosted_codex_bin, settings.hosted_gemini_bin = clis["codex"], clis["gemini"]
    engine = make_engine(settings)
    for email in (KIM, LEE):
        engine.ops.upsert_user(email, slack_user_id="U" + email[:3].upper(), display_name=email[:3], role="member")
    return engine


def test_api_auth_sessions_ownership_claude_manual_only_and_disconnect(settings, clis, secrets_env):
    engine = _api_engine(settings, clis)
    with TestClient(create_app(engine)) as c:
        st = c.get("/api/me/ai-connection", headers=KIM_H).json()
        assert st["server_engines"] == ["codex", "gemini"] and [p["engine"] for p in st["profiles"]] == ["codex", "gemini"]
        assert all(p["status"] == "disconnected" for p in st["profiles"]) and st["preferred_engine"] == ""
        assert st["routing"][0].startswith("1순위 내 AI 구독")
        # Claude model preferences are exposed for manual Claude Web use; personal CLI auth remains blocked.
        assert "claude" in st["available_models"]
        assert {p["engine"] for p in st["profiles"]} == {"codex", "gemini"}
        # Claude 차단
        r = c.post("/api/me/ai-auth/start", json={"engine": "claude"}, headers=KIM_H)
        assert r.status_code == 400 and "Claude" in r.json()["detail"]
        assert c.put("/api/me/worker", json={"preferred_engine": "claude"}, headers=KIM_H).status_code == 400
        assert c.put("/api/me/llm", json={"provider": "anthropic", "api_key": "sk-ant-x"}, headers=KIM_H).status_code == 400
        assert c.put("/api/me/llm", json={"provider": "claude", "api_key": "sk-ant-x"}, headers=KIM_H).status_code == 400
        r = c.put("/api/me/llm", json={"provider": "openrouter", "api_key": "sk-or-x",
                                       "preferred_model": "anthropic/claude-sonnet-4"}, headers=KIM_H)
        assert r.status_code == 400
        assert c.put("/api/me/llm", json={"provider": "openrouter", "api_key": "sk-or-x",
                                          "preferred_model": "openai/gpt-5"}, headers=KIM_H).status_code == 200
        provs = [p["id"] for p in c.get("/api/me/llm", headers=KIM_H).json()["providers"]]
        assert provs == ["openai", "gemini", "openrouter"]
        snippets = [s["client"] for s in c.get("/api/me/mcp", headers=KIM_H).json()["snippets"]]
        assert snippets == ["codex", "gemini_cli", "antigravity"]
        # 미설치 엔진 → 400
        engine.hosted_cli._bin_override["gemini"] = str(Path(clis["gemini"]).parent / "nope")
        assert c.post("/api/me/ai-auth/start", json={"engine": "gemini"}, headers=KIM_H).status_code == 400
        assert c.get("/api/me/ai-connection", headers=KIM_H).json()["server_engines"] == ["codex"]
        engine.hosted_cli._bin_override["gemini"] = clis["gemini"]
        # Codex 인증 시작 (김) → 이 (타인) 조회/제출/취소 403
        out = c.post("/api/me/ai-auth/start", json={"engine": "codex"}, headers=KIM_H).json()
        sid = out["session_id"]
        assert out["status"] == "awaiting_user" and out["user_code"] == "WXYZ-12345"
        assert c.get(f"/api/me/ai-auth/sessions/{sid}", headers=LEE_H).status_code == 403
        assert c.post(f"/api/me/ai-auth/sessions/{sid}/submit-code", json={"code": "x"}, headers=LEE_H).status_code == 403
        assert c.delete(f"/api/me/ai-auth/sessions/{sid}", headers=LEE_H).status_code == 403
        assert c.get("/api/me/ai-auth/sessions/nope", headers=KIM_H).status_code == 404
        assert c.post(f"/api/me/ai-auth/sessions/{sid}/submit-code", json={"code": "x"}, headers=KIM_H).status_code == 400
        assert c.get(f"/api/me/ai-auth/sessions/{sid}", headers=KIM_H).json()["status"] == "awaiting_user"
        (engine.hosted_cli.profile_dir(KIM, "codex") / "approve").write_text("1")
        for _ in range(200):
            s = c.get(f"/api/me/ai-auth/sessions/{sid}", headers=KIM_H).json()
            if s["status"] in ("connected", "failed"):
                break
            time.sleep(0.05)
        assert s["status"] == "connected", s
        st = c.get("/api/me/ai-connection", headers=KIM_H).json()
        assert st["active_engine"] == "codex" and st["profiles"][0]["status"] == "connected"
        assert c.get("/api/me/ai-connection", headers=LEE_H).json()["profiles"][0]["status"] == "disconnected"
        assert c.get("/api/me/worker", headers=KIM_H).json()["hosted"]["active_label"] == "GPT"
        # 연결 테스트 (모의 LLM 모드에서는 실제 호출 없이 통과)
        assert c.post("/api/me/ai-auth/codex/test", headers=KIM_H).json()["ok"] is True
        assert c.post("/api/me/ai-auth/claude/test", headers=KIM_H).status_code == 400
        # 이(LEE)의 Gemini 인증을 김이 취소할 수 없다 (취소는 본인만)
        lee = c.post("/api/me/ai-auth/start", json={"engine": "codex"}, headers=LEE_H).json()
        assert c.delete(f"/api/me/ai-auth/sessions/{lee['session_id']}", headers=KIM_H).status_code == 403
        assert c.delete(f"/api/me/ai-auth/sessions/{lee['session_id']}", headers=LEE_H).json()["status"] == "cancelled"
        # 연결 해제 → 프로필 폴더 삭제 + disconnected
        path = engine.hosted_cli.profile_dir(KIM, "codex")
        assert (path / "auth.json").exists()
        assert c.delete("/api/me/ai-auth/claude", headers=KIM_H).status_code == 400
        r = c.delete("/api/me/ai-auth/codex", headers=KIM_H).json()
        assert r["ok"] and r["status"] == "disconnected" and not path.exists()
        assert engine.hosted_cli.store.get(KIM, "codex")["status"] == "disconnected"
        assert c.get("/api/me/ai-connection", headers=KIM_H).json()["active_engine"] == ""
        # 기본 구독 선택
        assert c.put("/api/me/worker", json={"preferred_engine": "gemini"}, headers=KIM_H).status_code == 200
        assert c.get("/api/me/ai-connection", headers=KIM_H).json()["preferred_engine"] == "gemini"


def test_byok_vault_blocks_anthropic(tmp_path, settings):
    settings.ensure_dirs()
    store = CredentialStore(settings.db_path, Vault("", key_dir=tmp_path / "secrets"))
    with pytest.raises(ValueError, match="Anthropic"):
        store.upsert(KIM, "anthropic", "sk-ant-x")
    with pytest.raises(ValueError):
        store.upsert(KIM, "openrouter", "sk-or-x", preferred_model="anthropic/claude-sonnet-4")
    with pytest.raises(ValueError):
        store.upsert(KIM, "openrouter", "sk-or-x", preferred_model="claude-opus")
    store.upsert(KIM, "openrouter", "sk-or-x", preferred_model="google/gemini-2.5-pro")
    # 예전(v0.91) 에 들어간 anthropic 행 · Claude 선호 모델은 active_keys 에서 무시
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute("INSERT INTO user_llm_credentials(user_email, provider, encrypted_api_key, key_last4, preferred_model, "
                     "is_active, created_at, updated_at) VALUES (?, 'anthropic', ?, '...', '', 1, 'n', 'n')",
                     (KIM, store.vault.encrypt("sk-ant-old")))
        conn.execute("UPDATE user_llm_credentials SET preferred_model = 'anthropic/claude-x' WHERE provider = 'openrouter'")
    store._cache.clear()
    keys = store.active_keys(KIM)
    assert [k["provider"] for k in keys] == ["openrouter"] and keys[0]["preferred_model"] == ""
    assert "anthropic" not in store.summary().get(KIM, [])
    assert store.delete(KIM, "anthropic")  # 예전 Claude 키 정리는 허용


async def test_worker_hello_filters_claude(tmp_path):
    hub = WorkerHub(prefs=WorkerPrefs(tmp_path / "bb.db"))

    class FakeWS:
        def __init__(self):
            self.inbox = [{"type": "hello", "engines": ["claude", "codex", "gemini"], "default_engine": "claude"},
                          {"type": "hello", "engines": ["claude"]}]
            self.sent = []
            self.seen: list[list[str]] = []

        async def receive_json(self):
            if self.inbox:
                return self.inbox.pop(0)
            self.seen.append(list(hub.connections(KIM)[0].engines))
            raise RuntimeError("disconnect")

        async def send_json(self, obj):
            self.sent.append(obj)
            if obj["type"] == "welcome":
                self.seen.append(list(hub.connections(KIM)[0].engines) if hub.connections(KIM) else [])

        async def close(self, code=1000):
            pass

    ws = FakeWS()
    orig_register = hub.register
    registered = []
    hub.register = lambda conn: (registered.append((list(conn.engines), conn.default_engine)), orig_register(conn))[1]
    await serve_worker_socket(ws, hub, KIM)
    assert registered == [(["codex", "gemini"], "")]
    assert ws.seen[-1] == []  # 두 번째 hello 의 claude 도 걸러진다
    with pytest.raises(ValueError, match="Claude"):
        hub.prefs.put(KIM, preferred_engine="claude")


def test_legacy_worker_cli_and_slack_home_have_no_claude():
    import importlib.util

    spec = importlib.util.spec_from_file_location("eztem_adapters92", ROOT / "worker" / "adapters" / "__init__.py",
                                                  submodule_search_locations=[str(ROOT / "worker" / "adapters")])
    pkg = importlib.util.module_from_spec(spec)
    sys.modules["eztem_adapters92"] = pkg
    spec.loader.exec_module(pkg)
    base = sys.modules["eztem_adapters92.base"]
    assert base.ENGINES == ("codex", "gemini")
    with pytest.raises(pkg.AdapterError):
        pkg.get_adapter("claude")
    from worker import eztem_worker
    with pytest.raises(SystemExit):
        eztem_worker.main(["--test", "claude"])
    from core.worker_hub import ENGINE_LABELS, ENGINE_SHORT, ENGINES
    assert ENGINES == ("codex", "gemini") and "claude" not in ENGINE_LABELS and "claude" not in ENGINE_SHORT
    src = (ROOT / "adapters" / "slack_assistant.py").read_text(encoding="utf-8")
    assert "내 AI 구독 (GPT · Gemini)" in src
    page = (ROOT / "dashboard" / "src" / "pages" / "MyAiConnectionPage.tsx").read_text(encoding="utf-8")
    assert "claude-code" not in page and "@anthropic-ai" not in page and "<details" in page
    settings_page = (ROOT / "dashboard" / "src" / "pages" / "MyModelSettings.tsx").read_text(encoding="utf-8")
    assert 'provider: "openai"' in settings_page and "anthropic/claude" not in settings_page


# ------------------------------------------------------------------ 7. 3단계 라우팅 (팀 공용 키 유지)
class _Out(BaseModel):
    answer: str


class _Creds:
    def __init__(self, keys):
        self.keys = keys

    def active_keys(self, email):
        return self.keys.get(email, [])


def _team_client(settings, calls):
    settings.api_keys = {"claude": "team-claude", "openai": "team-openai", "gemini": ""}
    settings.llm_retry_base_s, settings.llm_max_retries = 0.0, 0

    class C(LLMClient):
        async def _text_once(self, provider, model, system_prompt, user_prompt, temperature=0.3, api_key=None):
            calls.append((provider, model, api_key or "team"))
            return f"{provider}-answer", {"provider": provider, "model": model, "input_tokens": 3, "output_tokens": 2}
    return C(settings)


async def test_three_tier_routing_hosted_then_byok_then_team(tmp_path, clis, settings, secrets_env):
    calls: list = []
    client = _team_client(settings, calls)
    prefs = WorkerPrefs(tmp_path / "prefs.db")
    m = _manager(tmp_path, clis, prefs=prefs)
    client.hosted_cli = m
    path = _connect_codex(m, KIM)
    events: list[dict] = []
    m.broadcast = events.append
    # 1순위: 호스팅 구독 — 에이전트가 claude 를 요청해도 연결된 codex 로 실행, 비용 0
    with requester_scope(KIM):
        text, usage = await client.generate_text("claude", "claude-sonnet-5-5", "sys", "PoC 검토")
    assert text.startswith("GPT:") and usage["via"] == "hosted_cli" and usage["provider"] == "hosted_cli"
    assert usage["billed_to"] == KIM and usage["model"] == "codex-subscription" and calls == []
    from core.telemetry import cost_usd
    assert cost_usd(usage["provider"], usage["model"], 1000, 1000) == 0.0
    assert any(e.get("message", "").startswith("[내 GPT 구독] 분석 완료") for e in events)
    # 구조화 출력도 호스팅 CLI 로
    os.environ["FAKE_REPLY"] = '{"answer": "ok"}'
    try:
        with requester_scope(KIM):
            out, usage = await client.generate_structured("openai", "gpt-5.5", "sys", "q", _Out)
    finally:
        os.environ.pop("FAKE_REPLY")
    assert out.answer == "ok" and usage["via"] == "hosted_cli"
    # 시스템 백그라운드 작업은 호스팅 CLI 를 거치지 않는다
    from core.llm_clients import system_scope
    with requester_scope(KIM), system_scope():
        _, usage = await client.generate_text("claude", "m", "s", "u")
    assert usage["billed_to"] == "team"
    calls.clear()
    # 꺼 두면(1순위 미사용) 바로 2/3순위
    prefs.put(KIM, enabled=False)
    with requester_scope(KIM):
        _, usage = await client.generate_text("openai", "gpt-5.5", "s", "u")
    assert usage["billed_to"] == "team"
    prefs.put(KIM, enabled=True)
    calls.clear()
    # 만료 → status expired + 2순위 개인 키(OpenAI) 로 폴백
    (path / "expire").write_text("1")
    client.credentials = _Creds({KIM: [{"provider": "openai", "engine_provider": "openai", "api_key": "k-kim",
                                        "preferred_model": ""}]})
    with requester_scope(KIM):
        text, usage = await client.generate_text("openai", "gpt-5.5", "s", "u")
    assert m.store.get(KIM, "codex")["status"] == "expired" and m.status(KIM)["expired"] == ["codex"]
    assert usage["billed_to"] == KIM and usage["byok"] == "openai" and calls == [("openai", "gpt-5.5", "k-kim")]
    assert not m.available(KIM)  # 만료된 프로필은 더 이상 1순위로 고르지 않는다
    calls.clear()
    # 2순위 개인 anthropic 키는 무시 → claude 요청은 3순위 팀 공용 claude 키 (기존 그대로)
    client.credentials = _Creds({KIM: [{"provider": "anthropic", "engine_provider": "claude", "api_key": "k-ant",
                                        "preferred_model": ""}]})
    with requester_scope(KIM):
        text, usage = await client.generate_text("claude", "claude-sonnet-5-5", "s", "u")
    assert text == "claude-answer" and usage["billed_to"] == "team" and calls == [("claude", "claude-sonnet-5-5", "team")]
    calls.clear()
    # OpenRouter 개인 키 + claude 요청 → 팀 기본 GPT 모델(openai/…)로 매핑
    client.credentials = _Creds({KIM: [{"provider": "openrouter", "engine_provider": "openrouter", "api_key": "k-or",
                                        "preferred_model": ""}]})

    async def fake_or(self, model, system_prompt, parts, response_schema, api_key):
        calls.append(("openrouter", model, api_key))
        return "or-answer", {"provider": "openrouter", "model": model, "input_tokens": 1, "output_tokens": 1}
    orig = LLMClient._openrouter_once
    LLMClient._openrouter_once = fake_or  # type: ignore[method-assign]
    try:
        with requester_scope(KIM):
            _, usage = await client.generate_text("claude", "claude-sonnet-5-5", "s", "u")
    finally:
        LLMClient._openrouter_once = orig  # type: ignore[method-assign]
    assert calls and calls[0][0] == "openrouter" and calls[0][1] == f"openai/{settings.models['openai']}"
    assert "claude" not in calls[0][1] and usage["byok"] == "openrouter"
    calls.clear()
    # 호스팅·개인 키 모두 없음 → 3순위 팀 공용 키 (claude 포함) 정상
    client.credentials = None
    with requester_scope(LEE):
        text, usage = await client.generate_text("claude", "claude-sonnet-5-5", "s", "u")
    assert text == "claude-answer" and usage["billed_to"] == "team" and calls == [("claude", "claude-sonnet-5-5", "team")]
    await m.shutdown()


async def test_pick_engine_prefers_choice_then_provider(tmp_path, clis):
    prefs = WorkerPrefs(tmp_path / "prefs.db")
    m = _manager(tmp_path, clis, prefs=prefs)
    assert m.pick_engine(KIM, "openai") is None and not m.available(KIM)
    _connect_codex(m, KIM)
    m.prepare_profile(KIM, "gemini")
    m.store.update(KIM, "gemini", status="connected")
    assert m.pick_engine(KIM, "gemini") == "gemini" and m.pick_engine(KIM, "openai") == "codex"
    assert m.pick_engine(KIM, "claude") == "codex"  # claude → 연결된 엔진 중 첫 번째
    prefs.put(KIM, preferred_engine="gemini")
    assert m.pick_engine(KIM, "openai") == "gemini"
    m._bin_override["gemini"] = str(tmp_path / "missing")  # 서버에서 CLI 가 사라지면 고르지 않는다
    assert m.pick_engine(KIM, "openai") == "codex"


async def test_concurrency_limits(tmp_path, clis):
    m = _manager(tmp_path, clis, max_per_user=1, max_total=6)
    path = _connect_codex(m, KIM)
    (path / "slow").write_text("1")
    t0 = time.monotonic()
    await asyncio.gather(m.run(KIM, system="", prompt="a", quiet=True), m.run(KIM, system="", prompt="b", quiet=True))
    assert time.monotonic() - t0 >= 1.9  # 사용자당 1개 → 순서대로
    user_sem, total_sem = m._sems(KIM)
    assert total_sem._value == 6 and user_sem._value == 1


async def test_disconnect_kills_running_and_wipes_profile(tmp_path, clis):
    m = _manager(tmp_path, clis)
    path = _connect_codex(m, KIM)
    (path / "slow").write_text("1")
    task = asyncio.create_task(m.run(KIM, system="", prompt="long", quiet=True))
    await asyncio.sleep(0.4)
    out = await m.disconnect(KIM, "codex")
    with pytest.raises(Exception):
        await task
    assert out["ok"] and not path.exists() and m.store.get(KIM, "codex")["status"] == "disconnected"
    with pytest.raises(HostedAuthExpired):
        await m._exec(KIM, "codex", "", "x")


def test_doctor_reports_hosted_cli(tmp_path, monkeypatch, clis):
    from scripts import doctor

    env = tmp_path / ".env"
    env.write_text(f"DATA_DIR={tmp_path / 'data'}\nHOSTED_CODEX_BIN={clis['codex']}\nHOSTED_GEMINI_BIN={tmp_path / 'none'}\n",
                   encoding="utf-8")
    for k in ("HOSTED_CODEX_BIN", "HOSTED_GEMINI_BIN", "DATA_DIR"):
        monkeypatch.delenv(k, raising=False)
    d = doctor.Doctor(str(env), quick=True)
    d.check_hosted_cli()
    names = {r.name: r for r in d.results}
    assert names["GPT (codex CLI)"].status == doctor.OK
    assert names["Gemini (gemini CLI)"].status == doctor.WARN and "npm i -g @google/gemini-cli" in names["Gemini (gemini CLI)"].fix
    assert names["팀원 프로필 폴더"].status == doctor.OK


def test_version_092():
    from core.api_server import VERSION
    import tomllib

    assert VERSION == tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert (ROOT / "docs" / "v0_92_PC_확인_가이드.md").exists()
    assert 'pywinpty' in (ROOT / "requirements.txt").read_text(encoding="utf-8")
