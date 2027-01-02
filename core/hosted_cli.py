"""v0.92 서버 호스팅 「내 AI 연결」 — 팀원 PC 무설치 · 브라우저 로그인 · 팀원별 격리 CLI 프로필.

관리자가 팀 서버 PC 에 `codex` · `gemini` CLI 를 한 번만 설치하면, 팀원은 대시보드에서 브라우저 로그인만으로
본인 ChatGPT(Codex) · Google Gemini 개인 구독을 연결한다. 「내 AI 연결」 영역은 GPT · Gemini 전용이다 (Claude 차단).

프로필 격리 (팀원마다 완전히 분리)
  <data_dir>/cli_profiles/<sha256(email.lower())[:16]>/codex/   ← CODEX_HOME (config.toml: file 저장소 강제 → auth.json)
  <data_dir>/cli_profiles/<sha256(email.lower())[:16]>/gemini/  ← GEMINI_CLI_HOME = HOME = USERPROFILE (.gemini/)

시크릿 위생
  CLI 서브프로세스 환경에서는 서버의 API 키·토큰(OPENAI_API_KEY, GEMINI_API_KEY, ANTHROPIC_API_KEY, SLACK_*,
  CREDENTIAL_MASTER_KEY ...)을 모두 지운다. 지우지 않으면 CLI 가 팀원 구독 대신 팀 공용 키로 과금될 수 있다.

인증 흐름
  Codex  (flow=device_poll) : `codex login --device-auth` 출력에서 인증 주소 + 1회용 코드 → 팀원이 브라우저에서 입력
                              → 프로세스 종료 코드 0 → `codex login status` 로 최종 확인 → connected
  Gemini (flow=code_submit) : `gemini` 를 가상 터미널(PTY)로 띄워 (NO_BROWSER=true) Google 로그인 주소를 받는다
                              → 팀원이 받은 인증 코드를 대시보드에 붙여넣기 → 그 코드를 CLI 입력으로 전달
                              → oauth_creds.json 생성 + `gemini -p` 초경량 'OK' 테스트 → connected
  * Gemini CLI 는 터미널이 아닌 입력(파이프)에서는 로그인 코드 입력을 거부하므로 PTY 가 필요하다
    (Windows: pywinpty / 그 외: 표준 pty 모듈).
  * CLI 출력 형식은 버전마다 바뀔 수 있어 주소·코드 파싱은 여러 패턴을 순서대로 시도한다.
"""
from __future__ import annotations

import asyncio
import base64
import codecs
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from .db_utils import connect as db_connect, retry_locked
from .db_v092_migration import migrate

log = logging.getLogger("rdax.hosted_cli")

ALLOWED_ENGINES = ("codex", "gemini")
ENGINE_LABELS = {"codex": "ChatGPT / GPT (Codex 구독)", "gemini": "Google Workspace · Code Assist Standard/Enterprise 계정 전용 · 개인 계정은 내 PC의 Antigravity로 연결"}
ENGINE_SHORT = {"codex": "GPT", "gemini": "Gemini"}
FLOWS = {"codex": "device_poll", "gemini": "code_submit"}
# 팀 엔진이 요청한 제공사 → 같은 회사 구독 CLI (Claude 요청은 연결된 GPT/Gemini 로 매핑)
PROVIDER_ENGINE = {"openai": "codex", "gemini": "gemini"}
AUTH_TTL_S = 600.0
READY_TIMEOUT_S = 30.0
TEST_PROMPT = "연결 테스트입니다. OK만 답하세요."
GEMINI_INSTRUCTION = "아래 입력(stdin)의 지시를 그대로 수행하고 결과만 출력하세요. 파일을 만들거나 도구를 쓰지 마세요."
PTY_COLS = 2000  # 긴 OAuth 주소가 줄바꿈되지 않게

# 서버 시크릿 — 호스팅 CLI 서브프로세스에 절대 넘기지 않는다
SECRET_ENV_KEYS = (
    "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "CODEX_API_KEY",
    "EZTEM_TOKEN", "CREDENTIAL_MASTER_KEY", "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_SIGNING_SECRET",
    "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION",
    "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID", "ANTHROPIC_BASE_URL", "CF_ACCESS_AUD",
    "CF_ACCESS_TEAM_DOMAIN", "GITHUB_TOKEN", "GH_TOKEN",
)
_SECRET_ENV_RE = re.compile(
    r"(API_KEY|APIKEY|_TOKEN|TOKEN_|SECRET|PASSWORD|PASSWD|MASTER_KEY|PRIVATE_KEY|CREDENTIALS?)$|"
    r"^(ANTHROPIC|OPENAI|OPENROUTER|CLAUDE|GEMINI|GOOGLE_GENAI|VERTEX|AZURE_OPENAI|SLACK|CF_ACCESS|CODEX)_", re.I)

AUTH_ERROR_PATTERNS = (
    "not logged in", "login required", "log in again", "login again", "sign in again", "please log in",
    "please login", "codex login", "manual authorization is required", "invalid_grant", "unauthorized",
    "unauthenticated", "token expired", "token has expired", "expired token", "refresh token", "refresh_token",
    "reauthenticate", "re-authenticate", "authentication required", "authentication failed", "401",
    "credentials have expired", "no credentials",
)

# CLI 가 stderr 로 내는 잡음 (진짜 오류를 가리지 않게 걸러 낸다)
_NOISE_PREFIXES = ("warning:", "loaded cached credentials", "data collection", "[routing]", "deprecat",
                   "(node:", "(use `node --trace", "error generating content via api. full report available")
_STACK_RE = re.compile(r"^\s*(at\s+\S|[{}\[\]],?\s*$|status:\s*\d+\s*$|\^+\s*$)")
# 알려진 Gemini 오류 → 한글 안내 (앞에서부터 먼저 맞는 것)
GEMINI_ERROR_HINTS = (
    (("google_cloud_project",), "이 Google 계정(회사·학교 Workspace 계정 등)은 GCP 프로젝트 ID 가 필요합니다. "
                                "서버 .env 의 HOSTED_GEMINI_CLOUD_PROJECT 에 프로젝트 ID 를 넣고 서버를 재시작하거나, 개인 Gmail 계정으로 다시 연결하세요."),
    (("ineligibletier", "not eligible", "ineligible"), "이 Google 계정은 Gemini CLI 를 쓸 수 있는 등급이 아닙니다. "
                                                      "개인 Gmail(또는 Google AI Pro 구독) 계정으로 다시 연결하세요."),
    (("resource_exhausted", "quota", "429", "rate limit"), "Gemini 사용량 한도에 걸렸습니다. 잠시 후 [연결 테스트]를 다시 눌러 주세요."),
    (("not running in a trusted directory",), "Gemini 폴더 신뢰 확인에서 막혔습니다. 서버를 최신 버전으로 업데이트하세요."),
    (("permission_denied", "403"), "Google 이 이 계정의 Gemini 호출을 거부했습니다(권한 없음). 계정의 Gemini 사용 권한을 확인하세요."),
    (("model not found", "not_found", "404"), "선택된 Gemini 모델을 이 계정에서 쓸 수 없습니다."),
    (("enotfound", "econnrefused", "etimedout", "econnreset", "fetch failed", "unable to get local issuer",
      "self-signed certificate", "network"), "서버 PC 에서 Google 서버로 연결하지 못했습니다(네트워크·프록시·방화벽 확인)."),
)

_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_URL_CHARS = r"[^\s'\"<>`\]\)]+"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class HostedCliError(RuntimeError):
    pass


class HostedAuthExpired(HostedCliError):
    """구독 로그인이 만료됨 → status='expired' 로 표시하고 2순위(개인 키) → 3순위(팀 키)로 폴백."""


# =============================================================================
# 순수 함수 (테스트 가능)
# =============================================================================
def check_engine(engine: str) -> str:
    e = (engine or "").strip().lower()
    if e not in ALLOWED_ENGINES:
        if e in ("claude", "anthropic", "claude-code", "claude_code"):
            raise ValueError("「내 AI 연결」은 GPT(Codex) · Gemini 만 지원합니다. Claude 는 연결할 수 없습니다.")
        raise ValueError(f"엔진은 {', '.join(ALLOWED_ENGINES)} 중 하나입니다.")
    return e


def profile_hash(email: str) -> str:
    e = (email or "").strip().lower()
    if not e:
        raise ValueError("로그인한 팀원만 내 AI 를 연결할 수 있습니다.")
    return hashlib.sha256(e.encode("utf-8")).hexdigest()[:16]


def clean_output(text: str) -> str:
    """ANSI 색·커서 제어 문자를 지우고 줄바꿈을 정리한다."""
    t = _ANSI_RE.sub("", (text or "").replace("\r\n", "\n"))
    return t.replace("\r", "\n")


def _is_noise(line: str) -> bool:
    s = line.strip()
    return not s or s.lower().startswith(_NOISE_PREFIXES) or bool(_STACK_RE.match(s))


def _json_error(line: str) -> str:
    """stream-json / json 출력의 오류 이벤트에서 메시지만 꺼낸다."""
    s = line.strip()
    if not s.startswith("{"):
        return ""
    try:
        ev = json.loads(s)
    except ValueError:
        return ""
    if not isinstance(ev, dict):
        return ""
    err = ev.get("error")
    failed = (ev.get("type") == "result" and ev.get("status") not in (None, "success")) or ev.get("type") == "error"
    if failed or err:
        if isinstance(err, dict):
            return str(err.get("message") or err.get("type") or "").strip()
        if isinstance(err, str):
            return err.strip()
        return str(ev.get("message") or "").strip()
    return ""


def summarize_cli_error(out: str, limit: int = 300) -> str:
    """CLI 출력(stdout+stderr)에서 경고·스택 잡음을 빼고 진짜 오류만 짧게 (뒤쪽 우선)."""
    text = clean_output(out)
    errors = [m for m in (_json_error(ln) for ln in text.splitlines()) if m]
    if errors:
        return errors[-1][:limit]
    lines = [ln.strip() for ln in text.splitlines() if not _is_noise(ln) and not ln.strip().startswith("{\"type\"")]
    picked = [ln for ln in lines if re.search(r"error|fail|denied|requires|invalid|exception", ln, re.I)] or lines
    joined = " / ".join(picked[-3:])
    return joined[-limit:] if len(joined) > limit else joined


def gemini_error_hint(text: str) -> str:
    low = (text or "").lower()
    for keys, hint in GEMINI_ERROR_HINTS:
        if any(k in low for k in keys):
            return hint
    return ""


def sanitized_env(extra: Optional[dict[str, str]] = None, base: Optional[dict[str, str]] = None) -> dict[str, str]:
    """서버 환경에서 시크릿/API 키를 모두 지운 서브프로세스 환경."""
    env = dict(os.environ if base is None else base)
    for key in SECRET_ENV_KEYS:
        env.pop(key, None)
    for key in list(env):
        if _SECRET_ENV_RE.search(key):
            env.pop(key, None)
    env.update({"NO_COLOR": "1", "FORCE_COLOR": "0", "TERM": env.get("TERM") or "xterm"})
    if extra:
        env.update(extra)
    return env


def parse_codex_device(text: str) -> tuple[str, str]:
    """`codex login --device-auth` 출력 → (인증 주소, 1회용 코드). 못 찾으면 ''.

    codex-cli 0.177 기준 출력:
        1. Open this link in your browser and sign in to your account
           https://auth.openai.com/codex/device
        2. Enter this one-time code (expires in 15 minutes)
           ABCD-12345
    """
    t = clean_output(text)
    url = ""
    for pat in (r"https://auth\.openai\.com/" + _URL_CHARS, r"https://[^\s'\"<>]*(?:device|activate)" + _URL_CHARS[:-1] + "*",
                r"https://(?:[\w-]+\.)*(?:openai|chatgpt)\.com/" + _URL_CHARS):
        m = re.search(pat, t, re.I)
        if m:
            url = m.group(0).rstrip(".,;:")
            break
    no_urls = re.sub(r"https?://\S+", " ", t)
    lower = no_urls.lower()
    code = ""
    for marker in ("one-time code", "one time code", "user code", "device code", "enter this code", "code"):
        idx = lower.find(marker)
        if idx >= 0:
            m = re.search(r"(?<![A-Za-z0-9])([A-Z0-9]{3,}(?:-[A-Z0-9]{3,})+)(?![A-Za-z0-9])", no_urls[idx:])
            if m:
                code = m.group(1)
                break
    if not code:
        m = re.search(r"(?<![A-Za-z0-9-])([A-Z0-9]{4}-[A-Z0-9]{4,5})(?![A-Za-z0-9-])", no_urls)
        code = m.group(1) if m else ""
    return url, code


def parse_gemini_url(text: str) -> str:
    """Gemini CLI (NO_BROWSER) 출력 → Google OAuth 주소. 줄바꿈으로 잘린 주소도 이어 붙인다."""
    t = clean_output(text)
    start = t.find("https://accounts.google.com")
    if start < 0:
        m = re.search(r"https://[\w.-]*google\.com/o/oauth2" + _URL_CHARS, t)
        return m.group(0) if m else ""
    end_markers = [t.find(m, start) for m in ("Enter the authorization code", "authorization code:", "\n\n")]
    end = min([e for e in end_markers if e > start] or [len(t)])
    joined = re.sub(r"\s+", "", t[start:end])
    m = re.match(r"https://accounts\.google\.com/" + _URL_CHARS, joined)
    return m.group(0) if m else ""


def is_auth_error(text: str) -> bool:
    low = (text or "").lower()
    return any(p in low for p in AUTH_ERROR_PATTERNS)


def mask_email(email: str) -> str:
    e = (email or "").strip()
    if "@" not in e:
        return ""
    user, domain = e.split("@", 1)
    return f"{user[:2]}***@{domain}"


def _jwt_payload(token: str) -> dict[str, Any]:
    try:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except Exception:  # noqa: BLE001
        return {}


def _kill_tree(pid: Optional[int], *, group: bool) -> None:
    if not pid:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=10,
                           creationflags=0x08000000)
        elif group:
            import signal

            os.killpg(pid, signal.SIGKILL)
    except Exception:  # noqa: BLE001  이미 끝난 프로세스 등
        pass


def find_binary(engine: str, override: str = "") -> str:
    """서버 PC 의 codex / gemini 실행 파일. HOSTED_*_BIN → PATH → (Windows) %APPDATA%\\npm 순서."""
    engine = check_engine(engine)
    if override:
        return override if Path(override).is_file() else (shutil.which(override) or "")
    found = shutil.which(engine)
    if not found and sys.platform == "win32":  # 작업 스케줄러 PATH 에 npm 전역 폴더가 빠진 경우
        appdata = os.environ.get("APPDATA", "")
        cand = Path(appdata) / "npm" / f"{engine}.cmd" if appdata else None
        found = str(cand) if cand and cand.is_file() else ""
    return found or ""


def _win_argv(argv: list[str]) -> list[str]:
    """Windows 의 npm 전역 CLI 는 codex.cmd / gemini.cmd → cmd.exe /c 로 실행 (인자는 고정값만 넘긴다)."""
    if sys.platform == "win32" and argv and argv[0].lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c", *argv]
    return argv


# =============================================================================
# 프로세스 핸들 (이벤트 루프 종류와 무관하게 스레드로 읽는다 — Windows SelectorEventLoop 에서도 동작)
# =============================================================================
class CliProc:
    """출력 조각을 asyncio.Queue 로 넘기는 공통 핸들. 조각이 None 이면 출력 끝."""

    pty = False

    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.queue: asyncio.Queue[Optional[str]] = asyncio.Queue()
        self.pid: Optional[int] = None
        self.killed = False

    def _emit(self, text: Optional[str]) -> None:
        try:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, text)
        except RuntimeError:  # 루프 종료됨
            pass

    async def write(self, text: str) -> None:
        raise NotImplementedError

    async def close_stdin(self) -> None:
        return None

    async def wait(self) -> int:
        raise NotImplementedError

    def kill(self) -> None:
        raise NotImplementedError

    @property
    def returncode(self) -> Optional[int]:
        raise NotImplementedError


class PipeProc(CliProc):
    def __init__(self, argv: list[str], *, env: dict[str, str], cwd: str):
        super().__init__()
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        else:
            kwargs["start_new_session"] = True
        self.proc = subprocess.Popen(_win_argv(argv), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, env=env, cwd=cwd or None, **kwargs)
        self.pid = self.proc.pid
        threading.Thread(target=self._reader, daemon=True, name=f"hosted-cli-{self.pid}").start()

    def _reader(self) -> None:
        dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        out = self.proc.stdout
        assert out is not None
        try:
            while True:
                chunk = out.read1(4096) if hasattr(out, "read1") else out.read(4096)
                if not chunk:
                    break
                self._emit(dec.decode(chunk))
        except (OSError, ValueError):
            pass
        tail = dec.decode(b"", final=True)
        if tail:
            self._emit(tail)
        self._emit(None)

    async def write(self, text: str) -> None:
        def go() -> None:
            assert self.proc.stdin is not None
            self.proc.stdin.write(text.encode("utf-8"))
            self.proc.stdin.flush()
        await self.loop.run_in_executor(None, go)

    async def close_stdin(self) -> None:
        try:
            if self.proc.stdin and not self.proc.stdin.closed:
                await self.loop.run_in_executor(None, self.proc.stdin.close)
        except OSError:
            pass

    async def wait(self) -> int:
        return await self.loop.run_in_executor(None, self.proc.wait)

    def kill(self) -> None:
        self.killed = True
        if self.proc.poll() is None:
            _kill_tree(self.pid, group=sys.platform != "win32")
            try:
                self.proc.kill()
            except OSError:
                pass

    @property
    def returncode(self) -> Optional[int]:
        return self.proc.poll()


class PosixPtyProc(CliProc):
    pty = True

    def __init__(self, argv: list[str], *, env: dict[str, str], cwd: str):
        super().__init__()
        import fcntl
        import pty
        import struct
        import termios

        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, PTY_COLS, 0, 0))
        try:
            self.proc = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, env=env, cwd=cwd or None,
                                         close_fds=True, start_new_session=True)
        finally:
            os.close(slave)
        self.pid = self.proc.pid
        threading.Thread(target=self._reader, daemon=True, name=f"hosted-pty-{self.pid}").start()

    def _reader(self) -> None:
        dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while True:
            try:
                chunk = os.read(self.master, 4096)
            except OSError:
                break
            if not chunk:
                break
            self._emit(dec.decode(chunk))
        self._emit(None)

    async def write(self, text: str) -> None:
        await self.loop.run_in_executor(None, os.write, self.master, text.encode("utf-8"))

    async def wait(self) -> int:
        return await self.loop.run_in_executor(None, self.proc.wait)

    def kill(self) -> None:
        self.killed = True
        if self.proc.poll() is None:
            _kill_tree(self.pid, group=True)
            try:
                self.proc.kill()
            except OSError:
                pass
        try:
            self.proc.wait(5)
        except Exception:  # noqa: BLE001
            pass
        # 4.79.0: 한 번만 닫는다. 두 번째 close 는 그사이 같은 번호를 받은 다른 파일(SQLite 연결 등)을 닫아 버린다
        master, self.master = self.master, -1
        if master >= 0:
            try:
                os.close(master)
            except OSError:
                pass

    @property
    def returncode(self) -> Optional[int]:
        return self.proc.poll()


class WinPtyProc(CliProc):
    """Windows ConPTY (pywinpty). requirements.txt: pywinpty; sys_platform == 'win32'."""

    pty = True

    def __init__(self, argv: list[str], *, env: dict[str, str], cwd: str):
        super().__init__()
        try:
            from winpty import PtyProcess  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - Windows 전용
            raise HostedCliError("pywinpty 가 설치되어 있지 않습니다. pip install -r requirements.txt 를 다시 실행하세요.") from exc
        self.proc = PtyProcess.spawn(_win_argv(argv), cwd=cwd or None, env=env, dimensions=(50, PTY_COLS))
        self.pid = self.proc.pid
        threading.Thread(target=self._reader, daemon=True, name=f"hosted-winpty-{self.pid}").start()

    def _reader(self) -> None:  # pragma: no cover - Windows 전용
        while True:
            try:
                chunk = self.proc.read(4096)
            except (EOFError, OSError):
                break
            if chunk:
                self._emit(chunk if isinstance(chunk, str) else chunk.decode("utf-8", errors="replace"))
            elif not self.proc.isalive():
                break
        self._emit(None)

    async def write(self, text: str) -> None:  # pragma: no cover
        await self.loop.run_in_executor(None, self.proc.write, text)

    async def wait(self) -> int:  # pragma: no cover
        def go() -> int:
            while self.proc.isalive():
                time.sleep(0.2)
            return int(self.proc.exitstatus or 0)
        return await self.loop.run_in_executor(None, go)

    def kill(self) -> None:  # pragma: no cover
        self.killed = True
        _kill_tree(self.pid, group=False)
        try:
            self.proc.terminate(force=True)
        except Exception:  # noqa: BLE001
            pass

    @property
    def returncode(self) -> Optional[int]:  # pragma: no cover
        return None if self.proc.isalive() else int(self.proc.exitstatus or 0)


SpawnFn = Callable[..., Awaitable[CliProc]]


async def default_spawn(argv: list[str], *, env: dict[str, str], cwd: str, pty: bool = False) -> CliProc:
    if not pty:
        return PipeProc(argv, env=env, cwd=cwd)
    if sys.platform == "win32":
        return WinPtyProc(argv, env=env, cwd=cwd)
    return PosixPtyProc(argv, env=env, cwd=cwd)


# =============================================================================
# DB: user_cli_profiles
# =============================================================================
class CliProfileStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        migrate(self.db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)

    def close(self) -> None:
        self._conn.close()

    def get(self, email: str, engine: str) -> Optional[dict[str, Any]]:
        with self._lock:
            r = self._conn.execute("SELECT * FROM user_cli_profiles WHERE user_email = ? AND engine = ?",
                                   ((email or "").lower(), engine)).fetchone()
        return dict(r) if r else None

    def list_for(self, email: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM user_cli_profiles WHERE user_email = ?",
                                      ((email or "").lower(),)).fetchall()
        return [dict(r) for r in rows]

    def by_status(self, status: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM user_cli_profiles WHERE status = ? ORDER BY user_email",
                                      (status,)).fetchall()
        return [dict(r) for r in rows]

    @retry_locked
    def update(self, email: str, engine: str, **fields: Any) -> dict[str, Any]:
        email = (email or "").lower()
        check_engine(engine)
        cur = self.get(email, engine) or {"status": "disconnected", "account_hint": "", "last_verified_at": "",
                                          "last_used_at": "", "last_error": ""}
        row = {k: str(fields.get(k, cur.get(k, "")) or "") for k in
               ("status", "account_hint", "last_verified_at", "last_used_at", "last_error")}
        row["last_error"] = row["last_error"][:300]
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO user_cli_profiles(user_email, engine, profile_hash, status, account_hint, last_verified_at, "
                "last_used_at, last_error, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(user_email, engine) DO UPDATE SET status = excluded.status, "
                "account_hint = excluded.account_hint, last_verified_at = excluded.last_verified_at, "
                "last_used_at = excluded.last_used_at, last_error = excluded.last_error, updated_at = excluded.updated_at",
                (email, engine, profile_hash(email), row["status"], row["account_hint"], row["last_verified_at"],
                 row["last_used_at"], row["last_error"], now_iso()))
        return self.get(email, engine) or {}


# =============================================================================
# 인증 세션
# =============================================================================
@dataclass
class AuthSession:
    email: str
    engine: str
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    flow: str = ""
    status: str = "starting"   # starting → awaiting_user | awaiting_code → verifying → connected | failed | expired | cancelled
    verification_url: str = ""
    user_code: str = ""
    message: str = ""
    created: float = field(default_factory=time.monotonic)
    ended: Optional[float] = None
    output: str = ""
    proc: Optional[CliProc] = None
    task: Optional[asyncio.Task] = None
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    code_event: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def done(self) -> bool:
        return self.status in ("connected", "failed", "expired", "cancelled")

    def expires_in(self) -> int:
        return 0 if self.done else max(0, int(AUTH_TTL_S - (time.monotonic() - self.created)))

    def public(self) -> dict[str, Any]:
        return {"session_id": self.session_id, "engine": self.engine, "flow": self.flow, "status": self.status,
                "verification_url": self.verification_url, "user_code": self.user_code, "message": self.message,
                "expires_in_s": self.expires_in()}


class HostedCliManager:
    """서버 호스팅 CLI: 프로필 격리 · 브라우저 인증 세션 · 추론 실행 · 동시성 제한."""

    def __init__(self, *, data_dir: Path, db_path: Path, prefs: Any = None, enabled: bool = True,
                 timeout_s: float = 300.0, max_per_user: int = 2, max_total: int = 6,
                 binaries: Optional[dict[str, str]] = None, spawn: Optional[SpawnFn] = None,
                 broadcast: Optional[Callable[[dict[str, Any]], None]] = None, gemini_cloud_project: str = ""):
        self.root = Path(data_dir) / "cli_profiles"
        self.store = CliProfileStore(db_path)
        self.prefs = prefs
        self.enabled = enabled
        self.timeout_s = timeout_s
        self.max_per_user = max(1, int(max_per_user))
        self.max_total = max(1, int(max_total))
        self._bin_override = {k: v for k, v in (binaries or {}).items() if v}
        self.gemini_cloud_project = (gemini_cloud_project or "").strip()
        self._spawn: SpawnFn = spawn or default_spawn
        self.broadcast = broadcast or (lambda ev: None)
        self.sessions: dict[str, AuthSession] = {}
        self._running: dict[tuple[str, str], set[CliProc]] = {}
        self._user_sems: dict[str, asyncio.Semaphore] = {}
        self._total_sem: Optional[asyncio.Semaphore] = None
        self._dead_until: dict[str, float] = {}

    # ------------------------------------------------------------ 설치 · 경로
    def binary(self, engine: str) -> str:
        return find_binary(engine, self._bin_override.get(check_engine(engine), ""))

    def server_engines(self) -> list[str]:
        if not self.enabled:
            return []
        return [e for e in ALLOWED_ENGINES if self.binary(e)]

    def profile_dir(self, email: str, engine: str) -> Path:
        engine = check_engine(engine)
        root = self.root.resolve()
        user_dir = root / profile_hash(email)
        path = user_dir / engine
        for p in (self.root, user_dir, path):
            if p.is_symlink() or (getattr(p, "is_junction", None) and p.is_junction()):
                raise ValueError("프로필 경로에 링크를 쓸 수 없습니다.")
        if not path.resolve().is_relative_to(root) or ".." in path.parts:
            raise ValueError("잘못된 프로필 경로입니다.")
        return path

    def _wipe(self, path: Path) -> None:
        root = self.root.resolve()
        if not path.exists() and not path.is_symlink():
            return
        if path.is_symlink() or not path.resolve().is_relative_to(root) or path.resolve() == root:
            raise ValueError("프로필 경로가 올바르지 않습니다.")

        def onerror(func: Any, p: Any, _exc: Any) -> None:
            try:
                os.chmod(p, 0o700)
                func(p)
            except OSError:
                pass

        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=onerror)
        else:  # pragma: no cover
            shutil.rmtree(path, onerror=onerror)

    def prepare_profile(self, email: str, engine: str, *, fresh: bool = False) -> Path:
        path = self.profile_dir(email, engine)
        if fresh:
            self._wipe(path)
        path.mkdir(parents=True, exist_ok=True)
        if engine == "codex":
            cfg = path / "config.toml"
            lines = [ln for ln in (cfg.read_text(encoding="utf-8").splitlines() if cfg.exists() else [])
                     if not ln.strip().startswith("cli_auth_credentials_store")]
            cfg.write_text('cli_auth_credentials_store = "file"\n' + "\n".join(lines).strip() + "\n", encoding="utf-8")
        else:
            gdir = path / ".gemini"
            gdir.mkdir(exist_ok=True)
            settings_file = gdir / "settings.json"
            try:
                data = json.loads(settings_file.read_text(encoding="utf-8")) if settings_file.exists() else {}
            except ValueError:
                data = {}
            data.setdefault("security", {}).setdefault("auth", {})["selectedType"] = "oauth-personal"
            data.setdefault("ui", {})["showCompatibilityWarnings"] = False  # 터미널 호환 경고 끔
            settings_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            (path / "workspace").mkdir(exist_ok=True)
        return path

    def env_for(self, engine: str, path: Path) -> dict[str, str]:
        if engine == "codex":
            return sanitized_env({"CODEX_HOME": str(path)})
        # TERM/COLORTERM: 파이프 실행이라 색 지원을 못 찾으면 gemini 가 "256-color support not detected" 경고를
        # stderr 로 내고 그 줄이 진짜 오류를 가렸다 (v1.0.1). 색 출력 자체는 NO_COLOR 로 계속 끈다.
        extra = {"GEMINI_CLI_HOME": str(path), "HOME": str(path), "USERPROFILE": str(path),
                 "NO_BROWSER": "true", "GEMINI_CLI_NO_RELAUNCH": "true", "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        if self.gemini_cloud_project:  # Workspace 계정 등 GCP 프로젝트가 필요한 계정용 (관리자가 .env 로 지정)
            extra["GOOGLE_CLOUD_PROJECT"] = self.gemini_cloud_project
        return sanitized_env(extra)

    def has_credentials(self, email: str, engine: str) -> bool:
        path = self.profile_dir(email, engine)
        if engine == "codex":
            return (path / "auth.json").is_file()
        return (path / ".gemini" / "oauth_creds.json").is_file()

    def account_hint(self, email: str, engine: str) -> str:
        path = self.profile_dir(email, engine)
        try:
            if engine == "codex":
                data = json.loads((path / "auth.json").read_text(encoding="utf-8"))
                tok = (data.get("tokens") or {}).get("id_token") or ""
                payload = _jwt_payload(tok) if isinstance(tok, str) else {}
                return mask_email(payload.get("email") or "")
            data = json.loads((path / ".gemini" / "google_accounts.json").read_text(encoding="utf-8"))
            return mask_email(data.get("active") or "")
        except Exception:  # noqa: BLE001
            return ""

    # ------------------------------------------------------------ 상태 조회
    def allowed(self, email: str, engine: str) -> bool:
        return self.prefs is None or self.prefs.allowed(email, engine)

    def profiles(self, email: str) -> list[dict[str, Any]]:
        rows = {r["engine"]: r for r in self.store.list_for(email)}
        installed = set(self.server_engines())
        out = []
        for e in ALLOWED_ENGINES:
            r = rows.get(e) or {}
            status = r.get("status") or "disconnected"
            out.append({"engine": e, "label": ENGINE_LABELS[e], "short": ENGINE_SHORT[e], "flow": FLOWS[e],
                        "installed": e in installed, "status": status, "allowed": self.allowed(email, e),
                        "account_hint": r.get("account_hint", ""), "last_verified_at": r.get("last_verified_at", ""),
                        "last_used_at": r.get("last_used_at", ""), "last_error": r.get("last_error", "")})
        return out

    def connected_engines(self, email: str) -> list[str]:
        if not email:
            return []
        installed = set(self.server_engines())
        rows = {r["engine"]: r for r in self.store.list_for(email)}
        return [e for e in ALLOWED_ENGINES if e in installed and self.allowed(email, e) and (rows.get(e) or {}).get("status") == "connected"]

    def pick_engine(self, email: str, provider: str = "") -> Optional[str]:
        connected = self.connected_engines(email)
        if not connected:
            return None
        pref = ((self.prefs.get(email).get("preferred_engine") if self.prefs is not None else "") or "")
        if pref in connected:
            return pref
        same = PROVIDER_ENGINE.get(provider or "")
        if same in connected:
            return same
        return connected[0]

    def available(self, email: str) -> bool:
        if not self.enabled or not email:
            return False
        if self.prefs is not None and not self.prefs.get(email).get("enabled", 1):
            return False
        until = self._dead_until.get(email.lower())
        if until and time.monotonic() < until:
            return False
        return self.pick_engine(email) is not None

    def mark_dead(self, email: str, seconds: float = 60.0) -> None:
        self._dead_until[email.lower()] = time.monotonic() + seconds

    def status(self, email: str) -> dict[str, Any]:
        active = self.pick_engine(email) if self.available(email) else None
        return {"server_engines": self.server_engines(), "profiles": self.profiles(email) if email else [],
                "active_engine": active or "", "active_label": ENGINE_SHORT.get(active or "", ""),
                "expired": [p["engine"] for p in (self.profiles(email) if email else []) if p["status"] == "expired"]}

    # ------------------------------------------------------------ 인증 세션
    async def start_auth(self, email: str, engine: str) -> dict[str, Any]:
        engine = check_engine(engine)
        email = (email or "").strip().lower()
        if not self.allowed(email, engine):
            raise PermissionError("관리자가 이 개인 구독 사용을 제한했습니다.")
        profile_hash(email)
        if not self.enabled:
            raise ValueError("서버 호스팅 AI 연결이 꺼져 있습니다 (HOSTED_CLI_ENABLED=false).")
        binary = self.binary(engine)
        if not binary:
            raise ValueError(f"서버에 {engine} CLI 가 설치되어 있지 않습니다. 관리자에게 설치를 요청하세요.")
        self.sweep()
        for old in [s for s in self.sessions.values() if s.email == email and s.engine == engine and not s.done]:
            await self._end(old, "cancelled", "새 연결을 시작해 이전 요청을 취소했습니다.")
        for proc in list(self._running.get((email, engine), ())):
            proc.kill()
        path = self.prepare_profile(email, engine, fresh=True)
        s = AuthSession(email=email, engine=engine, flow=FLOWS[engine])
        self.sessions[s.session_id] = s
        s.task = asyncio.create_task(self._auth_main(s, binary, path))
        try:
            await asyncio.wait_for(s.ready.wait(), READY_TIMEOUT_S)
        except asyncio.TimeoutError:
            await self._end(s, "failed", "로그인 주소를 받지 못했습니다. 잠시 후 다시 시도하거나 관리자에게 doctor 점검을 요청하세요.")
        if s.status == "failed":
            log.warning("%s 의 %s 인증 시작 실패: %s", email, engine, clean_output(s.output)[-400:])
        return s.public()

    def session_for(self, email: str, session_id: str) -> AuthSession:
        s = self.sessions.get(session_id or "")
        if s is None:
            raise KeyError("인증 세션을 찾을 수 없습니다.")
        if (email or "").strip().lower() != s.email:
            raise PermissionError("본인이 시작한 인증 세션만 볼 수 있습니다.")
        if not s.done and s.expires_in() <= 0:
            s.status, s.message = "expired", "인증 시간(10분)이 지났습니다. 다시 연결해 주세요."
            self._kill_session(s)
        return s

    async def submit_code(self, email: str, session_id: str, code: str) -> dict[str, Any]:
        s = self.session_for(email, session_id)
        if not self.allowed(email, s.engine):
            raise PermissionError("관리자가 이 개인 구독 사용을 제한했습니다.")
        if s.flow != "code_submit":
            raise ValueError("이 연결은 인증 코드 입력이 필요 없습니다.")
        if s.status != "awaiting_code":
            raise ValueError("지금은 인증 코드를 받을 수 없습니다. 다시 연결해 주세요.")
        code = (code or "").strip()
        if not code or len(code) > 512 or any(ord(c) < 32 or c.isspace() for c in code):
            raise ValueError("인증 코드를 그대로 붙여넣어 주세요.")
        assert s.proc is not None
        s.status, s.message = "verifying", "인증 코드를 확인하고 있습니다…"
        s.output = ""
        await s.proc.write(code + ("\r" if s.proc.pty else "\n"))
        s.code_event.set()
        return s.public()

    async def cancel(self, email: str, session_id: str) -> dict[str, Any]:
        s = self.session_for(email, session_id)
        if not s.done:
            await self._end(s, "cancelled", "연결을 취소했습니다.")
        return s.public()

    def _kill_session(self, s: AuthSession) -> None:
        if s.proc is not None:
            s.proc.kill()
        if s.task is not None and not s.task.done() and s.task is not asyncio.current_task():
            s.task.cancel()

    async def _end(self, s: AuthSession, status: str, message: str) -> None:
        if not s.done:
            s.status, s.message = status, message
        s.ended = time.monotonic()
        s.ready.set()
        self._kill_session(s)

    async def _auth_main(self, s: AuthSession, binary: str, path: Path) -> None:
        try:
            await asyncio.wait_for(self._auth_flow(s, binary, path), AUTH_TTL_S)
        except asyncio.TimeoutError:
            if not s.done:
                s.status, s.message = "expired", "인증 시간(10분)이 지났습니다. 다시 연결해 주세요."
        except asyncio.CancelledError:
            if not s.done:
                s.status, s.message = "cancelled", "연결을 취소했습니다."
        except Exception as exc:  # noqa: BLE001
            log.warning("%s %s 인증 오류", s.email, s.engine, exc_info=True)
            if not s.done:
                s.status, s.message = "failed", f"연결 중 오류가 났습니다: {str(exc)[:160]}"
        finally:
            s.ended = s.ended or time.monotonic()
            s.ready.set()
            if s.proc is not None:
                s.proc.kill()
            if s.status in ("failed",):
                self.store.update(s.email, s.engine, last_error=s.message)

    async def _read(self, s: AuthSession, timeout: float) -> Optional[str]:
        """출력 한 조각. 시간 안에 없으면 ''. 출력 끝이면 None."""
        assert s.proc is not None
        try:
            chunk = await asyncio.wait_for(s.proc.queue.get(), timeout)
        except asyncio.TimeoutError:
            return ""
        if chunk is not None:
            s.output = (s.output + chunk)[-20000:]
        return chunk

    async def _auth_flow(self, s: AuthSession, binary: str, path: Path) -> None:
        env = self.env_for(s.engine, path)
        if s.engine == "codex":
            s.proc = await self._spawn([binary, "login", "--device-auth"], env=env, cwd=str(path), pty=False)
            await self._codex_flow(s, binary, path, env)
        else:
            s.proc = await self._spawn([binary], env=env, cwd=str(path / "workspace"), pty=True)
            await self._gemini_flow(s, binary, path)

    async def _codex_flow(self, s: AuthSession, binary: str, path: Path, env: dict[str, str]) -> None:
        idle_since = time.monotonic()
        eof = False
        while not eof:
            chunk = await self._read(s, 0.5)
            if chunk is None:
                eof = True
            elif chunk:
                idle_since = time.monotonic()
            if s.status == "starting":
                url, code = parse_codex_device(s.output)
                if not code and (url and "/oauth/authorize" in url or "localhost:1455" in s.output):
                    # 기기 코드 로그인이 꺼진 계정 → codex 가 localhost 콜백 방식으로 바뀐다 (원격에서는 완료 불가)
                    s.status = "failed"
                    s.message = ("이 ChatGPT 계정은 '기기 코드 로그인'이 꺼져 있습니다. ChatGPT 설정 → 보안에서 "
                                 "Codex 기기 코드(device code) 로그인을 켠 뒤 다시 연결해 주세요.")
                    s.ready.set()
                    return
                if url and (code or time.monotonic() - idle_since > 3):
                    s.verification_url, s.user_code = url, code
                    s.status = "awaiting_user"
                    s.message = "① 코드를 복사하고 ② OpenAI 인증 페이지에서 로그인한 뒤 코드를 입력하세요."
                    s.ready.set()
        assert s.proc is not None
        rc = await s.proc.wait()
        if s.done:
            return
        if rc != 0 or s.status == "starting":
            msg = clean_output(s.output).strip().splitlines()[-1:] or [""]
            s.status = "failed"
            s.message = ("ChatGPT 로그인을 완료하지 못했습니다. 다시 [브라우저로 연결]을 눌러 주세요."
                         + (f" ({msg[0][:120]})" if msg[0] else ""))
            return
        s.status, s.message = "verifying", "로그인 상태를 확인하고 있습니다…"
        out, rc2 = await self._simple(binary, ["login", "status"], env, str(path), 30)
        if rc2 != 0 or "not logged in" in out.lower():
            s.status, s.message = "failed", "로그인 확인에 실패했습니다. 다시 연결해 주세요."
            return
        self.store.update(s.email, "codex", status="connected", last_verified_at=now_iso(), last_error="",
                          account_hint=self.account_hint(s.email, "codex"))
        s.status, s.message = "connected", "ChatGPT(GPT) 구독이 연결되었습니다."
        self._dead_until.pop(s.email, None)
        self.broadcast({"type": "hosted_cli", "email": s.email, "engine": "codex", "status": "connected",
                        "message": f"{s.email.split('@')[0]} 님의 GPT 구독이 연결되었습니다"})

    async def _gemini_flow(self, s: AuthSession, binary: str, path: Path) -> None:
        creds = path / ".gemini" / "oauth_creds.json"
        idle_since = time.monotonic()
        eof = False
        while not eof and s.status == "starting":
            chunk = await self._read(s, 0.5)
            if chunk is None:
                eof = True
            elif chunk:
                idle_since = time.monotonic()
            url = parse_gemini_url(s.output)
            prompt = "authorization code" in clean_output(s.output).lower()
            if url and (prompt or time.monotonic() - idle_since > 3):
                s.verification_url = url
                s.status = "awaiting_code"
                s.message = "① Google 로그인 창에서 승인하고 ② 화면에 나온 인증 코드를 붙여넣으세요."
                s.ready.set()
            elif creds.is_file():
                break
        if s.status == "starting" and not creds.is_file():
            s.status = "failed"
            tail = clean_output(s.output).strip().splitlines()[-1:] or [""]
            s.message = "Google 로그인 주소를 받지 못했습니다." + (f" ({tail[0][:160]})" if tail[0] else "")
            return
        if s.status == "awaiting_code":
            # 코드 입력 대기 (출력은 계속 비워 준다)
            while not s.code_event.is_set():
                if await self._read(s, 0.5) is None:
                    s.status, s.message = "failed", "Gemini 로그인 프로세스가 종료되었습니다. 다시 연결해 주세요."
                    return
            # 코드 확인: 자격증명 파일 생성 = 성공 / 실패 문구 = 실패
            while True:
                if creds.is_file():
                    break
                chunk = await self._read(s, 0.5)
                low = clean_output(s.output).lower()
                if ("failed to authenticate" in low or "invalid_grant" in low or "authorization code is required" in low
                        or chunk is None):
                    if creds.is_file():
                        break
                    s.status = "failed"
                    s.message = "인증 코드가 올바르지 않거나 만료되었습니다. [브라우저로 연결]을 다시 눌러 주세요."
                    return
        await asyncio.sleep(0.5)  # 파일 쓰기 마무리
        assert s.proc is not None
        s.proc.kill()
        s.status, s.message = "verifying", "Gemini 구독으로 테스트 호출 중입니다…"
        try:
            await self._exec(s.email, "gemini", "", TEST_PROMPT, timeout_s=120)
        except Exception as exc:  # noqa: BLE001
            s.status = "failed"
            s.message = f"로그인은 되었지만 테스트 호출에 실패했습니다: {str(exc)[:400]}"
            return
        self.store.update(s.email, "gemini", status="connected", last_verified_at=now_iso(), last_error="",
                          account_hint=self.account_hint(s.email, "gemini"))
        s.status, s.message = "connected", "Google Gemini 구독이 연결되었습니다."
        self._dead_until.pop(s.email, None)
        self.broadcast({"type": "hosted_cli", "email": s.email, "engine": "gemini", "status": "connected",
                        "message": f"{s.email.split('@')[0]} 님의 Gemini 구독이 연결되었습니다"})

    async def _simple(self, binary: str, args: list[str], env: dict[str, str], cwd: str,
                      timeout: float) -> tuple[str, int]:
        proc = await self._spawn([binary, *args], env=env, cwd=cwd, pty=False)
        await proc.close_stdin()
        out: list[str] = []

        async def drain() -> int:
            while (chunk := await proc.queue.get()) is not None:
                out.append(chunk)
            return await proc.wait()
        try:
            rc = await asyncio.wait_for(drain(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            rc = -1
        return clean_output("".join(out)), rc

    # ------------------------------------------------------------ 연결 테스트 · 해제
    async def test(self, email: str, engine: str) -> dict[str, Any]:
        engine = check_engine(engine)
        email = (email or "").strip().lower()
        if not self.allowed(email, engine):
            raise PermissionError("관리자가 이 개인 구독 사용을 제한했습니다.")
        row = self.store.get(email, engine) or {}
        if not self.binary(engine):
            raise ValueError(f"서버에 {engine} CLI 가 설치되어 있지 않습니다.")
        if row.get("status") not in ("connected", "expired") and not self.has_credentials(email, engine):
            raise ValueError("먼저 [브라우저로 연결]로 로그인하세요.")
        try:
            text, _ = await self._exec(email, engine, "", TEST_PROMPT, timeout_s=120)
        except HostedAuthExpired as exc:
            self.store.update(email, engine, status="expired", last_error=str(exc))
            return {"ok": False, "engine": engine, "status": "expired",
                    "message": "구독 로그인이 만료되었습니다. [브라우저로 연결]로 다시 연결해 주세요."}
        except Exception as exc:  # noqa: BLE001
            self.store.update(email, engine, last_error=str(exc))
            return {"ok": False, "engine": engine, "status": row.get("status", "disconnected"),
                    "message": f"연결 테스트 실패: {str(exc)[:400]}"}
        self.store.update(email, engine, status="connected", last_verified_at=now_iso(), last_error="",
                          account_hint=self.account_hint(email, engine) or row.get("account_hint", ""))
        self._dead_until.pop(email, None)
        return {"ok": True, "engine": engine, "status": "connected", "message": f"연결 성공 ({text.strip()[:20]})"}

    async def disconnect(self, email: str, engine: str) -> dict[str, Any]:
        engine = check_engine(engine)
        email = (email or "").strip().lower()
        for s in [s for s in self.sessions.values() if s.email == email and s.engine == engine and not s.done]:
            await self._end(s, "cancelled", "연결을 해제했습니다.")
        for proc in list(self._running.get((email, engine), ())):
            proc.kill()
        path = self.profile_dir(email, engine)
        for _ in range(10):  # Windows: 방금 끝난 프로세스가 파일을 잡고 있을 수 있다
            try:
                self._wipe(path)
            except OSError:
                await asyncio.sleep(0.3)
            if not path.exists():
                break
        self.store.update(email, engine, status="disconnected", account_hint="", last_verified_at="", last_error="")
        return {"ok": not path.exists(), "engine": engine, "status": "disconnected"}

    # ------------------------------------------------------------ 추론 실행
    def _sems(self, email: str) -> tuple[asyncio.Semaphore, asyncio.Semaphore]:
        if self._total_sem is None:
            self._total_sem = asyncio.Semaphore(self.max_total)
        sem = self._user_sems.get(email)
        if sem is None:
            sem = self._user_sems[email] = asyncio.Semaphore(self.max_per_user)
        return sem, self._total_sem

    async def _exec(self, email: str, engine: str, system: str, prompt: str, *,
                    timeout_s: Optional[float] = None) -> tuple[str, int]:
        """격리 프로필로 CLI 1회 실행 (추론 전용: 셸·도구·MCP 차단). (텍스트, 걸린 ms)."""
        engine = check_engine(engine)
        email = (email or "").strip().lower()
        binary = self.binary(engine)
        if not binary:
            raise HostedCliError(f"서버에 {engine} CLI 가 없습니다.")
        path = self.profile_dir(email, engine)
        if not path.is_dir():
            raise HostedAuthExpired("연결된 프로필이 없습니다.")
        self.prepare_profile(email, engine)
        env = self.env_for(engine, path)
        merged = prompt if not system.strip() else f"<system_instructions>\n{system.strip()}\n</system_instructions>\n\n{prompt}"
        timeout = timeout_s or self.timeout_s
        user_sem, total_sem = self._sems(email)
        workdir = tempfile.mkdtemp(prefix="rdax_hosted_")
        started = time.monotonic()
        try:
            async with user_sem, total_sem:
                if not self.allowed(email, engine):
                    raise HostedCliError("관리자가 이 개인 구독 사용을 제한했습니다.")
                out_file = Path(workdir) / "last_message.txt"
                if engine == "codex":
                    argv = [binary, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--ephemeral",
                            "--ignore-user-config", "--disable", "shell_tool", "--disable", "unified_exec",
                            "--disable", "apps", "-o", str(out_file)]
                    pref = getattr(self, "model_pref", None)
                    model, effort = pref(email) if pref else ("", "")
                    if model:  # Platform 1.9.0: 내 AI 연결에서 고른 모델 · 노력 정도 (허용 목록 값만 저장됨)
                        argv += ["-m", model]
                    if effort:
                        argv += ["-c", f"model_reasoning_effort={effort}"]
                    argv.append("-")
                else:
                    cfg = Path(workdir) / ".gemini"
                    cfg.mkdir()
                    (cfg / "settings.json").write_text(json.dumps({"tools": {"core": []}}), encoding="utf-8")
                    # Gemini only trusts this server-created temporary workspace for the current invocation.
                    argv = [binary, "--skip-trust", "-p", GEMINI_INSTRUCTION, "--extensions", "none", "--allowed-mcp-server-names",
                            "__eztem_no_mcp__", "--approval-mode", "default", "--output-format", "stream-json"]
                proc = await self._spawn(argv, env=env, cwd=workdir, pty=False)
                key = (email, engine)
                self._running.setdefault(key, set()).add(proc)
                chunks: list[str] = []

                async def go() -> int:
                    await proc.write(merged)
                    await proc.close_stdin()
                    while (chunk := await proc.queue.get()) is not None:
                        chunks.append(chunk)
                    return await proc.wait()
                try:
                    rc = await asyncio.wait_for(go(), timeout)
                except asyncio.TimeoutError as exc:
                    proc.kill()
                    raise HostedCliError(f"{engine} 실행이 {int(timeout)}초 안에 끝나지 않았습니다.") from exc
                except (BrokenPipeError, OSError) as exc:
                    proc.kill()
                    await asyncio.sleep(0.2)
                    out = clean_output("".join(chunks))
                    if is_auth_error(out):
                        raise HostedAuthExpired(out.strip()[-300:]) from exc
                    raise HostedCliError(f"{engine} 실행 실패: {exc}") from exc
                finally:
                    self._running.get(key, set()).discard(proc)
                if proc.killed:
                    raise HostedCliError("실행이 취소되었습니다 (연결 해제).")
                out = clean_output("".join(chunks))
                if engine == "codex":
                    text = out_file.read_text(encoding="utf-8", errors="replace").strip() if out_file.is_file() else ""
                else:
                    text = _gemini_text(out)
                if rc != 0 or not text:
                    detail = summarize_cli_error(out)
                    if is_auth_error(out) or (engine == "codex" and not (path / "auth.json").is_file()):
                        raise HostedAuthExpired(detail or "로그인이 만료되었습니다.")
                    hint = gemini_error_hint(detail) if engine == "gemini" else ""
                    log.warning("%s %s 실행 실패 (코드 %s): %s", email, engine, rc, out.strip()[-2000:])
                    # 화면은 앞부분만 보이므로 안내 → 실제 오류 순서로
                    raise HostedCliError(f"{engine} 종료 코드 {rc}: " + (f"{hint} (원문: {detail})" if hint else (detail or "빈 결과")))
                return text, int((time.monotonic() - started) * 1000)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    async def run(self, email: str, *, system: str, prompt: str, provider: str = "", project_id: str = "",
                  timeout_s: Optional[float] = None, quiet: bool = False) -> tuple[str, dict[str, Any]]:
        """1순위 서버 호스팅 구독 실행. 만료면 HostedAuthExpired (status='expired' 기록 후)."""
        email = (email or "").strip().lower()
        engine = self.pick_engine(email, provider)
        if not engine:
            raise HostedCliError("연결된 내 AI 구독이 없습니다.")
        label = ENGINE_SHORT[engine]
        if not quiet:
            self.broadcast({"type": "progress", "project_id": project_id, "source": "hosted_cli", "email": email,
                            "message": f"[내 {label} 구독] {email.split('@')[0]} 님 구독으로 분석 시작"})
        try:
            text, dur = await self._exec(email, engine, system, prompt, timeout_s=timeout_s)
        except HostedAuthExpired as exc:
            self.store.update(email, engine, status="expired", last_error=str(exc))
            self.broadcast({"type": "hosted_cli", "email": email, "engine": engine, "status": "expired",
                            "message": f"{email.split('@')[0]} 님의 {label} 구독 로그인이 만료되었습니다"})
            raise
        except HostedCliError as exc:
            self.store.update(email, engine, last_error=str(exc))
            raise
        self.store.update(email, engine, last_used_at=now_iso(), last_error="")
        if not quiet:
            self.broadcast({"type": "progress", "project_id": project_id, "source": "hosted_cli", "email": email,
                            "message": f"[내 {label} 구독] 분석 완료 ({dur / 1000:.0f}초)"})
        usage = {"provider": "hosted_cli", "model": f"{engine}-subscription", "input_tokens": 0, "output_tokens": 0,
                 "via": "hosted_cli", "billed_to": email, "engine": engine, "duration_ms": dur}
        return text, usage

    # ------------------------------------------------------------ 정리
    def sweep(self) -> None:
        now = time.monotonic()
        for sid, s in list(self.sessions.items()):
            if not s.done and now - s.created > AUTH_TTL_S:
                s.status, s.message = "expired", "인증 시간(10분)이 지났습니다. 다시 연결해 주세요."
                s.ended = now
                self._kill_session(s)
            if s.done and s.ended and now - s.ended > AUTH_TTL_S:
                self.sessions.pop(sid, None)

    async def sweeper(self, interval: float = 30.0) -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                self.sweep()
            except Exception:  # noqa: BLE001
                log.debug("인증 세션 정리 실패", exc_info=True)

    async def shutdown(self) -> None:
        for s in list(self.sessions.values()):
            if not s.done:
                s.status, s.message = "cancelled", "서버가 종료되었습니다."
            self._kill_session(s)
        for procs in list(self._running.values()):
            for proc in list(procs):
                proc.kill()
        tasks = [s.task for s in self.sessions.values() if s.task is not None and not s.task.done()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def _gemini_text(out: str) -> str:
    """`--output-format stream-json` → 어시스턴트 답변. JSON 이 아니면 일반 텍스트 줄을 쓴다."""
    parts: list[str] = []
    plain: list[str] = []
    for line in out.splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            ev = json.loads(s)
        except ValueError:
            plain.append(s)
            continue
        if isinstance(ev, dict):
            if ev.get("type") == "message" and ev.get("role") == "assistant":
                parts.append(str(ev.get("content") or ""))
            elif ev.get("type") == "result" and isinstance(ev.get("response"), str) and not parts:
                parts.append(ev["response"])
    if parts:
        return "".join(parts).strip()
    return "\n".join(p for p in plain if not _is_noise(p) and not p.lower().startswith(("error", "fatal"))).strip()


def build_manager(settings: Any, *, prefs: Any = None, broadcast: Any = None) -> HostedCliManager:
    return HostedCliManager(
        data_dir=Path(settings.data_dir), db_path=settings.db_path, prefs=prefs,
        enabled=getattr(settings, "hosted_cli_enabled", True), timeout_s=getattr(settings, "hosted_cli_timeout_s", 300.0),
        max_per_user=getattr(settings, "hosted_cli_max_per_user", 2), max_total=getattr(settings, "hosted_cli_max_total", 6),
        binaries={"codex": getattr(settings, "hosted_codex_bin", ""), "gemini": getattr(settings, "hosted_gemini_bin", "")},
        broadcast=broadcast, gemini_cloud_project=getattr(settings, "hosted_gemini_cloud_project", ""))
