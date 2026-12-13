"""팀원 PC 의 AI 공급자 연결 상태 점검 (Connect 0.4 공급자 연결 상태 계약안의 PC 쪽 구현 초안).

계약안: docs/CONNECT_PROVIDER_STATUS.md

    python provider_status.py            # 사람이 읽는 표
    python provider_status.py --json     # 서버로 보낼 형태 그대로
    python provider_status.py --active   # 사용자가 '다시 확인'을 누른 경우 (아직 passive 와 같다)
    python provider_status.py --report   # 서버 보고 본문 (schema rdax.provider-status/0)

지키는 규칙
- 인증 파일(auth.json, .credentials.json, oauth_creds.json, 키링)은 열지 않는다. 공급자의 공식 명령 결과만 쓴다.
- 배경(passive) 점검은 모델을 호출하지 않는다. 로그인 흐름도 시작하지 않는다.
- 결과에 이메일·토큰·명령 원문 출력을 넣지 않는다. 오류는 짧게 줄이고 이메일 모양 문자열은 지운다.

표준 라이브러리만 쓴다 (팀원 PC 에 추가 설치 없음). 아직 eztem_worker 에 연결하지 않았다:
전송 경로와 필드 이름은 통합 담당(Codex)과 합의한 뒤 붙인다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional

PROVIDERS = ("codex", "claude", "antigravity", "gemini_cli")
BINARIES = {"codex": "codex", "claude": "claude", "antigravity": "agy", "gemini_cli": "gemini"}
LABELS = {"codex": "Codex (OpenAI)", "claude": "Claude Code (Anthropic)",
          "antigravity": "Antigravity (Google)", "gemini_cli": "Gemini CLI (Google)"}

MESSAGES = {  # 대시보드 · Slack · Connect 에서 같은 문구를 쓴다 (계약안 3장)
    "not_installed": "PC에 {label}가 설치되어 있지 않습니다. 설치 안내를 따라 설치한 뒤 다시 확인하세요.",
    "signed_out": "{label}에 로그인되어 있지 않습니다. PC에서 로그인을 마친 뒤 다시 확인하세요.",
    "expired": "{label} 로그인이 만료되었습니다. PC에서 다시 로그인하세요.",
    "unsupported_account": "이 계정 유형은 {label}에서 더 이상 지원되지 않습니다. 관리자에게 대체 방법을 문의하세요.",
    "probe_timeout": "확인이 시간 안에 끝나지 않았습니다. 잠시 후 다시 확인하세요.",
    "not_allowed": "이 공급자는 관리자 정책상 사용할 수 없습니다.",
    "unknown": "{label} 상태를 확인하지 못했습니다. 잠시 후 다시 확인하세요.",
}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?(?:[-+.\w]*)?")
CREATE_NO_WINDOW = 0x08000000

Runner = Callable[[list[str], float, Optional[str]], "tuple[int, str, str]"]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def epoch_to_iso(value: Any) -> Optional[str]:
    """Codex app-server 의 resetsAt(Unix 초) → checked_at 과 같은 ISO 8601(UTC)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc).replace(microsecond=0).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def scrub(text: str, limit: int = 300) -> str:
    """오류 요약: 이메일 모양 문자열 제거, 공백 정리, 길이 제한."""
    text = _EMAIL.sub("[email]", text or "")
    text = re.sub(r"(?i)(token|key|secret|bearer)[\"':= ]+[\w.\-]{8,}", r"\1=[hidden]", text)
    return " ".join(text.split())[:limit]


def default_runner(cmd: list[str], timeout: float, stdin: Optional[str] = None) -> tuple[int, str, str]:
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    env = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}
    env.pop("EZTEM_TOKEN", None)
    proc = subprocess.run(cmd, input=stdin, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, env=env, **kwargs)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def blank(provider: str, allowed: bool = True) -> dict[str, Any]:
    return {
        "provider": provider,
        "allowed": allowed,
        "installed": None,
        "version": None,
        "install_source": None,
        "auth": {"state": "unknown", "method": None},
        "plan": {"value": None, "source": "unknown"},
        "limits": [],
        "checked_at": now_iso(),
        "check_kind": "passive",
        "error_code": None,
        "message": None,
    }


def install_source(path: str) -> str:
    p = path.replace("\\", "/").lower()
    if "/npm/" in p or "node_modules" in p or "/nvm" in p:
        return "npm"
    if "/winget/" in p or "/microsoft/winget" in p:
        return "winget"
    if "/programs/openai/codex" in p or "/.local/bin" in p or "/agy/bin" in p or "/.claude/" in p:
        return "official_installer"
    return "other"


def finish(status: dict[str, Any]) -> dict[str, Any]:
    code = status.get("error_code")
    if code and not status.get("message"):
        status["message"] = MESSAGES.get(code, MESSAGES["unknown"]).format(label=LABELS[status["provider"]])
    return status


def check_version(status: dict[str, Any], binary: str, run: Runner, timeout: float) -> bool:
    try:
        rc, out, err = run([binary, "--version"], timeout, None)
    except subprocess.TimeoutExpired:
        status.update(installed=True, error_code="probe_timeout")
        return False
    except OSError:
        status.update(installed=False, error_code="not_installed")
        return False
    status["installed"] = True
    m = _VERSION.search(out or err)
    status["version"] = m.group(0) if m else None
    return True


# ---------------------------------------------------------------- Codex
def _codex_app_server(binary: str, timeout: float) -> Optional[dict[int, dict[str, Any]]]:
    """`codex app-server` 에 JSON-RPC(줄 단위 JSON)로 initialize → account/read → account/rateLimits/read.

    stdin 을 열어 둔 채 응답 두 개(2, 3)를 기다리고 프로세스를 끝낸다. 응답을 못 받으면 None
    (호출 쪽이 `codex login status` 로 대신 판정한다).
    """
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    env = {**os.environ, "NO_COLOR": "1"}
    env.pop("EZTEM_TOKEN", None)
    try:
        proc = subprocess.Popen([binary, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                env=env, **kwargs)
    except OSError:
        return None
    replies: dict[int, dict[str, Any]] = {}
    done = threading.Event()

    def reader() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and isinstance(msg.get("id"), int) and ("result" in msg or "error" in msg):
                replies[msg["id"]] = msg
                if msg["id"] == 1 and "error" not in msg:
                    send({"method": "initialized"})
                    send({"id": 2, "method": "account/read", "params": {"refreshToken": False}})
                    send({"id": 3, "method": "account/rateLimits/read"})
                if msg["id"] == 1 and "error" in msg or {2, 3} <= replies.keys():
                    break
        done.set()

    def send(obj: dict[str, Any]) -> None:
        try:
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(obj) + "\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "rd_ax_connect", "version": "0"}}})
    done.wait(timeout)
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        pass
    return replies if 2 in replies else None


def _rate_windows(result: dict[str, Any]) -> list[dict[str, Any]]:
    snap = result.get("rateLimits") or {}
    out = []
    for key in ("primary", "secondary"):
        w = snap.get(key) if isinstance(snap, dict) else None
        if isinstance(w, dict) and isinstance(w.get("usedPercent"), (int, float)):
            out.append({"window_minutes": w.get("windowDurationMins"), "used_percent": w.get("usedPercent"),
                        "resets_at": epoch_to_iso(w.get("resetsAt")), "source": "official"})
    return out


def probe_codex(status: dict[str, Any], binary: str, run: Runner, timeout: float) -> None:
    replies = _codex_app_server(binary, timeout)
    if replies is not None:
        read = replies[2]
        if "error" in read:
            status["error_code"] = "unknown"
            status["message"] = MESSAGES["unknown"].format(label=LABELS["codex"]) + " (" + scrub(
                str((read.get("error") or {}).get("message") or ""), 120) + ")"
            return
        account = (read.get("result") or {}).get("account")
        if not account:
            status["auth"] = {"state": "signed_out", "method": None}
            status["error_code"] = "signed_out"
            return
        kind = account.get("type")
        method = {"chatgpt": "subscription", "apiKey": "api_key"}.get(kind, "enterprise" if kind else None)
        status["auth"] = {"state": "signed_in", "method": method}
        if account.get("planType"):
            status["plan"] = {"value": str(account["planType"]), "source": "official"}
        limits = replies.get(3, {}).get("result")
        if isinstance(limits, dict):
            status["limits"] = _rate_windows(limits)
        return
    # 대안: `codex login status` (종료 코드 0 = 로그인됨). 출력 원문은 저장하지 않는다.
    try:
        rc, out, err = run([binary, "login", "status"], timeout, None)
    except subprocess.TimeoutExpired:
        status["error_code"] = "probe_timeout"
        return
    except OSError:
        status["error_code"] = "unknown"
        return
    text = (out + " " + err).lower()
    if rc == 0 and "not logged in" not in text:
        method = "api_key" if "api key" in text else "subscription" if "chatgpt" in text else None
        status["auth"] = {"state": "signed_in", "method": method}
    else:
        status["auth"] = {"state": "signed_out", "method": None}
        status["error_code"] = "signed_out"


# ---------------------------------------------------------------- Claude Code
def probe_claude(status: dict[str, Any], binary: str, run: Runner, timeout: float) -> None:
    try:
        rc, out, _err = run([binary, "auth", "status"], timeout, None)
    except subprocess.TimeoutExpired:
        status["error_code"] = "probe_timeout"
        return
    except OSError:
        status["error_code"] = "unknown"
        return
    try:
        data = json.loads(out) if out.strip() else {}
    except ValueError:
        data = {}
    method_raw = str(data.get("authMethod") or "")
    logged_in = data.get("loggedIn")
    if rc == 0 and method_raw != "none" and logged_in is not False:
        method = {"claude.ai": "subscription", "oauth_token": "subscription", "api_key": "api_key",
                  "api_key_helper": "api_key", "third_party": "enterprise"}.get(method_raw)
        status["auth"] = {"state": "signed_in", "method": method}
    else:
        status["auth"] = {"state": "signed_out", "method": None}
        status["error_code"] = "signed_out"


# ---------------------------------------------------------------- Antigravity · Gemini CLI
def probe_no_status_command(status: dict[str, Any], provider: str) -> None:
    """agy · gemini 는 비대화형 로그인 상태 명령이 문서에 없다. passive 점검은 설치·버전까지만 본다.

    계정 유형을 확인한 것이 아니므로 오류로 단정하지 않고(error_code 없음) 안내 문구만 붙인다.
    """
    status["auth"] = {"state": "unknown", "method": None}
    label = LABELS[provider]
    msg = f"{label}는 로그인 여부를 자동으로 확인할 수 없습니다. 사용 중 문제가 있으면 PC에서 직접 로그인 상태를 확인하세요."
    if provider == "gemini_cli":
        # 개인 Google 계정 처리는 2026-06-18 중단. 기업용 설정 흔적이 없으면 그 사실만 알린다 (계정은 확인하지 않음).
        enterprise = any(os.environ.get(k) for k in ("GOOGLE_CLOUD_PROJECT", "GOOGLE_GENAI_USE_VERTEXAI", "GEMINI_API_KEY"))
        if not enterprise:
            msg += " 개인 Google 계정은 2026-06-18부터 Gemini CLI에서 처리되지 않으니, 회사용 설정(Google Cloud 프로젝트·API 키)이 있는지 확인하세요."
    status["message"] = msg


def check_provider(provider: str, *, allowed: bool = True, run: Runner = default_runner,
                   which: Callable[[str], Optional[str]] = shutil.which, timeout: float = 20.0,
                   active: bool = False) -> dict[str, Any]:
    status = blank(provider, allowed)
    status["check_kind"] = "active" if active else "passive"
    if not allowed:
        status["error_code"] = "not_allowed"
        return finish(status)
    binary = which(BINARIES[provider])
    if not binary:
        status.update(installed=False, error_code="not_installed")
        return finish(status)
    status["install_source"] = install_source(binary)
    if not check_version(status, binary, run, timeout):
        return finish(status)
    if provider == "codex":
        probe_codex(status, binary, run, max(timeout, 30.0))
    elif provider == "claude":
        probe_claude(status, binary, run, timeout)
    else:
        probe_no_status_command(status, provider)
    status["checked_at"] = now_iso()
    return finish(status)


def check_all(allowed: Optional[dict[str, bool]] = None, **kwargs: Any) -> list[dict[str, Any]]:
    allowed = allowed or {}
    return [check_provider(p, allowed=allowed.get(p, True), **kwargs) for p in PROVIDERS]


REPORT_SCHEMA = "rdax.provider-status/0"  # 서버 core/connect_status.py 의 변환 계층과 짝


def build_report(rows: list[dict[str, Any]], device_id: str = "default", connect_version: str = "") -> dict[str, Any]:
    """서버로 보낼 보고 본문. 전송(HTTP · WSS)은 Connect 통합 때 붙인다."""
    import platform
    return {"schema": REPORT_SCHEMA,
            "device": {"id": device_id, "name": platform.node()[:60], "os": f"{platform.system()} {platform.release()}",
                       "connect_version": connect_version or None},
            "providers": rows}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="이 PC 의 AI 공급자 연결 상태 점검 (모델 호출 없음)")
    ap.add_argument("--json", action="store_true", help="JSON 으로 출력")
    ap.add_argument("--active", action="store_true", help="사용자가 '다시 확인'을 누른 점검으로 표시")
    ap.add_argument("--report", action="store_true", help="서버 보고 본문(rdax.provider-status/0) 형태로 출력")
    args = ap.parse_args(argv)
    started = time.monotonic()
    rows = check_all(active=args.active)
    if args.report:
        print(json.dumps(build_report(rows), ensure_ascii=False, indent=2))
        return 0
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    for r in rows:
        state = r["auth"]["state"]
        ver = r["version"] or "-"
        plan = f" · 요금제 {r['plan']['value']}" if r["plan"]["value"] else ""
        print(f"{LABELS[r['provider']]:<26} 설치 {'예' if r['installed'] else '아니오':<4} 버전 {ver:<12} 인증 {state}{plan}")
        if r["message"]:
            print(f"    → {r['message']}")
    print(f"(점검 {time.monotonic() - started:.1f}초, 모델 호출 없음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
