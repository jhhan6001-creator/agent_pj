"""One short-lived personal request per device. Single API process, no prompt persistence."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, asdict
import asyncio
import base64
import binascii
import os
import re
import secrets
import threading
from threading import RLock
import time
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .db_utils import connect
from .llm_clients import LLMError
from .versions import CONNECT
from .ai_prefs import AiPrefs, PROVIDERS


class Question(BaseModel):
    provider: Literal["codex", "claude", "agy"] = "codex"
    prompt: str = Field(min_length=1, max_length=1000)


class CheckRequest(BaseModel):
    provider: Literal["codex", "claude", "agy"]


class Priority(CheckRequest):
    order: list[str] | None = Field(default=None, max_length=3)


class InstallRequest(CheckRequest, extra="forbid"):
    pass


FAMILY = {"codex": "openai", "claude": "claude", "agy": "gemini"}
CHECK_LABEL = {"codex": "GPT", "claude": "Claude", "agy": "Gemini"}
FW_IMPLEMENT_KIND = "fw_implement"
THUMBNAIL_KIND = "project_thumbnail"
THUMBNAIL_RESULT_B64_MAX = 1_400_000
THUMBNAIL_LIMIT_MESSAGE = "개인 Gemini 이미지 사용 한도에 도달했습니다. 한도가 회복된 뒤 다시 시도하세요."
FW_WAIT_MESSAGE = ("FW 코드 구현은 Codex 전용입니다. Codex 연결 · 한도가 회복될 때까지 대기하거나 로컬 작업 묶음으로 내보내세요. "
                   "다른 모델로 자동 전환하지 않습니다.")


class FwCodexUnavailable(LLMError):
    """Core PR 3: fw_implement 작업에서 Codex 를 쓸 수 없을 때. 호출부는 대기 · 내보내기로 처리한다."""
PC_RECONNECT_REQUIRED = "@reconnect"
# Platform 1.17.0 멀티 디바이스: 사용 PC 대신 「켜진 내 기기 자동 배정」. 본인 기기끼리만 고른다.
AUTO_ROUTE = "@auto"
QUEUE_POLL_S = 2.0
LONG_POLL_MAX_S = 25.0  # 3.2.0: PC 롱폴 최대 대기 (Cloudflare 100초 제한보다 충분히 짧게)
TEAM_PASS_S = 30 * 60


def queue_wait_s() -> int:
    """모든 내 기기가 꺼져 있을 때 요청을 보관하는 시간(초). 기본 30분."""
    try:
        return max(0, int(os.environ.get("CONNECT_QUEUE_WAIT_S", "1800")))
    except ValueError:
        return 1800


def team_daily_passes() -> int:
    """팀원 한 명이 하루에 누를 수 있는 「팀 엔진으로 실행」 횟수. 0 이면 팀 엔진 수동 실행을 막는다."""
    try:
        return max(0, int(os.environ.get("TEAM_ENGINE_DAILY_PASSES", "3")))
    except ValueError:
        return 3


def kst_day(now: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime((now or time.time()) + 9 * 3600))


def online_devices(conn, email: str, offline_after: int) -> list[dict]:
    """최신 Connect 로 켜져 있는 내 기기. 로그인된 구독 수 · 최근 성공 · 최근 접속 순으로 정렬해 돌려준다."""
    now = time.time()
    rows = conn.execute("""
        SELECT d.id, d.hostname, d.version, d.seen, COALESCE(s.last_success, 0) AS last_success,
               (SELECT count(*) FROM connect_device_accounts a
                 WHERE a.email=d.email AND a.device=d.id AND a.logged_in=1) AS logged
        FROM connect_devices d LEFT JOIN device_success s ON s.device=d.id
        WHERE d.email=? AND d.expires>?""", (email, int(now))).fetchall()
    ready = [dict(r) for r in rows if r["version"] == CONNECT and now - r["seen"] < offline_after]
    return sorted(ready, key=lambda r: (r["logged"] > 0, r["last_success"], r["seen"]), reverse=True)
CHECK_ERRORS = {
    "tool_blocked": "도구 실행 시도를 차단했습니다. 텍스트 요청으로 다시 시도하세요.",
    "chatgpt_login": "Codex에서 ChatGPT 구독 로그인이 확인되지 않았습니다.",
    "timeout": "PC의 AI 프로그램이 제한 시간 안에 답을 보내지 않았습니다.",
    "empty_response": "PC에서 확인할 수 있는 답변을 받지 못했습니다.",
    "bad_format": "PC의 AI가 답했지만 형식을 읽지 못했습니다. 구독 만료나 한도 문제로 단정할 수 없습니다.",
    "cli_start": "PC에서 공식 AI 프로그램을 시작하지 못했습니다.",
    "cli_failed": "PC의 AI 프로그램이 실행을 완료하지 못했습니다. 버전과 연결 상태를 확인하세요.",
    "too_long": "PC의 AI 답이 너무 길어(6만 자 초과) 받지 못했습니다.",
}
# 3.5.0 / Connect 0.10.5: 과제 단계(AX) 작업은 계획 · 전략처럼 긴 구조화 답을 만든다.
# PC 는 10분까지 기다리고(응답 확인은 2분 그대로), 서버는 시작 뒤 15분까지 작업을 유지한다.
AX_RUNNING_S = 900
AX_PROMPT_MAX = 60000
AX_ANSWER_MAX = 60000
CHECK_FAIL = {"decline": "PC에서 확인을 거절했습니다.", "failed": "PC에서 답변을 받지 못했습니다. 로그인 상태를 확인하세요.",
              "quota": "사용 한도에 도달했습니다.", "withheld": "PC에서 결과를 보내지 않았습니다.",
              "mismatch": "답변이 왔지만 확인 코드와 다릅니다."}


def check_prompt(code: str) -> str:
    return f"RD-AX 연결 확인입니다. 다른 말 없이 다음 확인 코드만 그대로 답하세요: {code}"


class AccountAction(BaseModel):
    provider: Literal["codex", "claude", "agy"]
    remote: bool = False
    action: Literal["login", "status"] = "status"
    ax_consent: bool = False


class ModelChoice(BaseModel):
    provider: Literal["codex", "claude", "agy"]
    model: str = Field(default="", max_length=64)
    effort: str = Field(default="", max_length=16)


class ModelEntry(BaseModel):
    """Connect 0.10.4: `codex app-server` model/list 한 줄. 서버가 다시 한 번 걸러 저장한다(ai_prefs.clean_catalog)."""
    id: str = Field(max_length=64)
    label: str = Field(default="", max_length=120)
    efforts: list[str] = Field(default_factory=list, max_length=16)
    default_effort: str = Field(default="", max_length=16)
    is_default: bool = False


class UsageItem(BaseModel):
    group: str = Field(max_length=64)
    window: Literal["5h", "weekly"]
    remaining: float = Field(ge=0, le=1)
    resets_at: str = Field(default="", max_length=64)
    observed_at: str = Field(default="", max_length=64)


class AccountItem(BaseModel):
    usage: list[UsageItem] = Field(default_factory=list, max_length=16)
    provider: str = Field(max_length=16)
    installed: bool = False
    logged_in: bool = False
    account: str = Field(default="", max_length=254)
    plan: str = Field(default="", max_length=64)
    method: str = Field(default="", max_length=64)
    version: str = Field(default="", max_length=64)
    models: list[ModelEntry] = Field(default_factory=list, max_length=60)


class AccountReport(BaseModel):
    refresh_only: bool = False
    items: list[AccountItem] = Field(default_factory=list, max_length=4)


class LoginStep(BaseModel):
    # Platform 1.10.0: usercode(Codex 기기 코드 등록) · wait(로그인 대기 중 취소 여부 확인) 추가
    action: Literal["url", "usercode", "code", "wait"]
    answer: str = Field(default="", max_length=4096)


class LoginCode(BaseModel):
    job: str = Field(pattern=r"^[a-f0-9]{32}$")
    code: str = Field(min_length=1, max_length=2048)


LOGIN_HOSTS = re.compile(r"^(?:[a-z0-9-]+\.)*(?:claude\.ai|claude\.com|anthropic\.com)$")
OPENAI_HOSTS = re.compile(r"^(?:[a-z0-9-]+\.)*(?:openai\.com|chatgpt\.com)$")
USER_CODE = re.compile(r"^[A-Za-z0-9]{3,12}(?:-[A-Za-z0-9]{3,12}){0,3}$")
# 자동 응답 확인은 이 고정 질문만 허용한다(PC도 같은 정규식으로 다시 확인한다).
AUTO_CHECK = re.compile(r"^RD-AX 연결 확인입니다\. 다른 말 없이 다음 확인 코드만 그대로 답하세요: RDAX-[0-9A-F]{6}$")
LOGIN_CODE = re.compile(r"^[\x21-\x7e]{4,2048}$")


def login_url_ok(url: str, provider: str = "claude") -> bool:
    """공식 CLI 가 출력한 로그인 주소(Claude=Anthropic, GPT=OpenAI)만 대시보드에 보여 준다."""
    try:
        u = urlsplit(url)
        if provider == "agy":
            return (u.scheme == "https" and u.netloc.lower() == "accounts.google.com" and len(url) <= 4096
                    and all(33 <= ord(c) <= 126 and c != "\\" for c in url))
        if u.port is not None:
            return False
    except ValueError:
        return False
    return (u.scheme == "https" and not u.username and not u.password and u.port is None and len(url) <= 4096
            and not any(c.isspace() for c in url)
            and bool((OPENAI_HOSTS if provider == "codex" else LOGIN_HOSTS).match((u.hostname or "").lower())))


class ClientInfo(BaseModel):
    version: str = ""


class Decision(BaseModel):
    action: Literal["start", "decline", "complete", "failed", "withheld", "quota"]
    answer: str = Field(default="", max_length=AX_ANSWER_MAX)
    image: str = Field(default="", max_length=THUMBNAIL_RESULT_B64_MAX)
    reason: Literal["chatgpt_login", "timeout", "empty_response", "cli_start", "cli_failed", "too_long", "tool_blocked", "bad_format"] | None = None


@dataclass
class Job:
    id: str
    prompt: str
    expires: int
    provider: str = "codex"
    ax: bool = False
    state: str = "pending"
    answer: str = ""
    check: str = ""  # Platform 1.8.0: 응답 확인 코드. 있으면 짧은 고정 질문이고 결과를 connect_checks에 남긴다.
    started: float = 0.0
    kind: str = "ask"  # Platform 1.9.0: ask(질문) · check(응답 확인) · login(PC에서 공식 로그인 열기) · status(계정 상태 읽기)
    model: str = ""
    effort: str = ""
    # Platform 1.9.1 Claude 로그인 코드 붙여넣기: PC의 공식 `claude auth login` 이 보여 준 claude.ai 주소와,
    # 사용자가 붙여 넣은 1회용 코드(메모리에만, PC가 가져가면 바로 지움 · 로그 · DB 저장 없음)
    login_url: str = ""
    login_code: str = ""
    code_sent: bool = False
    # Platform 1.10.0: Codex 기기 코드 로그인(공식 app-server 가 발급한 코드, 사용자가 OpenAI 페이지에 입력)과
    # 로그인 직후 자동 응답 확인 표시
    user_code: str = ""
    auto: bool = False
    failure: str = ""
    ax_consent: bool | None = None
    # Platform 4.2.0: 능동형 코파일럿 유휴 추론. 전경 요청이 오면 즉시 양보(선점)하고, 알림 · 대기열 · 상태 표시를 만들지 않는다
    remote: bool = False
    background: bool = False
    # Platform 4.27.0: 「한 번에 설치」. PC에서 한 번 승인하면 이 공급자들의 공식 설치를 차례로 실행한다 (비면 단일 설치)
    batch: tuple[str, ...] = ()
    reference_webp: str = ""
    image: bytes = b""


@dataclass
class Waiting:
    """켜진 내 기기를 기다리는 요청 (서버 메모리에만 · 본문은 싣지 않는다)."""
    id: str
    email: str
    project: str
    created: float
    deadline: float
    team_ok: bool = False
    team: bool = False
    cancelled: bool = False


class Signal:
    """Engine 3.2.0: 작업 상태가 바뀌면 기다리던 쪽을 바로 깨운다 (0.3초 · 2초 고정 폴링의 지연 제거).
    동기 경로(스레드풀의 PC 응답 처리)에서 fire() 해도 각 이벤트 루프에 안전하게 전달한다. 시간 초과는 그대로 폴링 대체 역할."""

    def __init__(self):
        self._lock = threading.Lock()
        self._waiters: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = set()

    def fire(self) -> None:
        with self._lock:
            waiters = list(self._waiters)
        for loop, ev in waiters:
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:  # 루프가 이미 닫힘
                pass

    async def wait(self, timeout: float) -> bool:
        """바뀌면 True, 시간이 다 되면 False."""
        ev = asyncio.Event()
        key = (asyncio.get_running_loop(), ev)
        with self._lock:
            self._waiters.add(key)
        try:
            await asyncio.wait_for(ev.wait(), max(0.0, timeout))
            return True
        except asyncio.TimeoutError:
            return False
        finally:
            with self._lock:
                self._waiters.discard(key)


class _Items(dict):
    """기기별 현재 작업. 넣거나 빼면 Signal 을 울린다."""

    def __init__(self, signal: Signal):
        super().__init__()
        self.signal = signal

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.signal.fire()

    def __delitem__(self, key):
        super().__delitem__(key)
        self.signal.fire()

    def pop(self, key, *default):
        had = key in self
        out = super().pop(key, *default)
        if had:
            self.signal.fire()
        return out


def _lightweight_preset(ai_prefs, email, provider):
    """4.2.0: 유휴 추론에만 쓰는 경량 모델 · 최소 노력 정도. 사용자의 저장된 모델 선택(ai_model_prefs)은 바꾸지 않는다.
    claude → haiku · low. codex → PC 가 알린 목록의 경량(mini · fast · nano) 모델, 없으면 기본 모델에 그 모델이 알린
    가장 낮은 노력 정도. PC 목록이 없으면(구버전 Connect) 기본 모델 · low."""
    if provider == "claude":
        return "haiku", "low"
    if provider != "codex":
        return "", ""
    try:
        catalog = ai_prefs.catalog(email, "codex") if ai_prefs is not None else None
    except Exception:  # noqa: BLE001
        catalog = None
    if not catalog:
        return "", "low"

    def low_effort(entry):
        efforts = [str(e) for e in (entry.get("efforts") or [])]
        return next((e for e in ("minimal", "low", "none") if e in efforts), "")

    for entry in catalog:
        mid = str(entry.get("id") or "")
        if mid and any(t in mid.lower() for t in ("mini", "fast", "nano")):
            return mid, low_effort(entry)
    default = next((m for m in catalog if m.get("is_default")), None)
    return ("", low_effort(default)) if default else ("", "")


class Jobs:
    def __init__(self):
        self.lock = RLock()
        self.signal = Signal()
        self.items: dict[str, Job] = _Items(self.signal)

        self.cooldown: dict[str | tuple[str, str], float] = {}
        self.waiting: dict[str, "Waiting"] = {}
        self.bg_devices: set[str] = set()  # 4.2.0: 유휴 추론이 기기 슬롯을 잡고 있는 기기

    def preempt_background(self, device) -> bool:
        """4.2.0: 전경 요청 직전, 이 기기의 백그라운드 유휴 추론을 즉시 취소한다 (기다리던 쪽은 Signal 로 바로 깬다)."""
        with self.lock:
            cur = self.items.get(device)
            if cur is not None and cur.background:
                self.items.pop(device, None)
                return True
        return False

    def cooling(self, device, provider):
        until = self.cooldown.get((device, provider), 0)
        if provider == "codex":
            until = max(until, self.cooldown.get(device, 0))
        return until > time.monotonic()

    def ranked(self, device, prefs, email, family=None):
        ai = getattr(self, "ai", None)
        order = ai.priority(email) if ai else ("codex", "claude")
        usable = [p for p in order if prefs.allowed(email, p) and not self.cooling(device, p)]
        logged = [p for p in usable if not ai or ai.logged_in_on(email, device, p)]
        low = False
        if "agy" in logged and ai:
            info = ai.device_accounts(email).get(device, {}).get("agy", {})
            low = any(u["remaining"] < 0.1 and "gemini" in u["group"].lower()
                      for u in info.get("usage", []))
        return sorted(logged, key=lambda p: (p == "agy" and low, FAMILY[p] != family))

    def preferred(self, device, prefs, email, kind: str = "ask", family=None):
        """역할 힌트는 로그인된 구독에만 적용하고 FW 구현은 항상 Codex로 고정한다."""
        ranked = self.ranked(device, prefs, email, family)
        if kind == FW_IMPLEMENT_KIND:
            if "codex" in ranked:
                return "codex"
            raise FwCodexUnavailable(FW_WAIT_MESSAGE)
        if ranked:
            return ranked[0]
        # 계정 상태를 보고하지 않는 이전 기기의 기존 동작 유지. Gemini는 명시적 로그인 필요.
        ai = getattr(self, "ai", None)
        if not ai or not ai.device_accounts(email).get(device):
            for provider in ("codex", "claude"):
                if prefs.allowed(email, provider) and not self.cooling(device, provider):
                    return provider
        raise LLMError("사용 가능한 개인 구독이 없습니다. 로그인 및 사용 한도를 확인하세요.")

    def tune(self, job, email, device=""):
        """사용자가 고른 모델 · 노력 정도를 작업에 붙인다(PC가 허용 목록으로 다시 확인한다)."""
        if job.check and job.provider == "codex":
            return job  # Check subscription connectivity with the account defaults.
        ai = getattr(self, "ai", None)
        job.model, job.effort = ai.model(email, job.provider, device) if ai else ("", "")
        return job

    def current(self, device):
        now = time.monotonic()
        for key in [k for k, v in self.items.items() if v.expires <= now]:
            del self.items[key]
        return self.items.get(device)

    def status(self, device):
        with self.lock:
            job = self.current(device)
            if job is not None and job.background:
                return None  # 4.2.0: 유휴 추론은 화면에 작업으로 보이지 않는다
            return {k: v for k, v in asdict(job).items() if k not in ("expires", "login_code")} if job else None

    def forget(self, device):
        with self.lock:
            self.items.pop(device, None)
            self.cooldown.pop(device, None)
            for provider in PROVIDERS:
                self.cooldown.pop((device, provider), None)


def install_jobs(app, db, owner, identify, rate_limited, offline_after, prefs, eligible, notify=None):
    jobs = Jobs()
    jobs.ai = ai = AiPrefs(db)
    with closing(connect(db)) as conn, conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS connect_approval(
                device TEXT NOT NULL, provider TEXT NOT NULL, ask INTEGER NOT NULL, PRIMARY KEY(device,provider));
            CREATE TRIGGER IF NOT EXISTS forget_connect_approval AFTER DELETE ON connect_devices BEGIN
                DELETE FROM connect_approval WHERE device=OLD.id;
            END;
            CREATE TABLE IF NOT EXISTS connect_consent(
                device TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
            CREATE TRIGGER IF NOT EXISTS forget_connect_consent AFTER DELETE ON connect_devices BEGIN
                DELETE FROM connect_consent WHERE device=OLD.id;
            END;
            CREATE TABLE IF NOT EXISTS connect_checks(
                email TEXT NOT NULL, provider TEXT NOT NULL, ok INTEGER NOT NULL, detail TEXT NOT NULL,
                latency_ms INTEGER, hostname TEXT NOT NULL, checked_at INTEGER NOT NULL,
                device TEXT NOT NULL DEFAULT '',
                PRIMARY KEY(email, provider));
            CREATE TRIGGER IF NOT EXISTS connect_checks_on_delete AFTER DELETE ON users BEGIN
                DELETE FROM connect_checks WHERE email=lower(OLD.email);
            END;
        """)
        if "device" not in {r["name"] for r in conn.execute("PRAGMA table_info(connect_checks)")}:
            conn.execute("ALTER TABLE connect_checks ADD COLUMN device TEXT NOT NULL DEFAULT ''")
        conn.executescript("""
            UPDATE connect_checks SET device=COALESCE((
                SELECT min(id) FROM connect_devices
                WHERE email=connect_checks.email AND hostname=connect_checks.hostname
                HAVING count(*)=1
            ), '') WHERE device='';
            CREATE TRIGGER IF NOT EXISTS clear_connect_device_binding
            AFTER DELETE ON connect_devices BEGIN
                UPDATE connect_route SET device='@reconnect' WHERE email=OLD.email AND device=OLD.id;
                DELETE FROM connect_accounts WHERE email=OLD.email AND device=OLD.id;
                DELETE FROM connect_checks WHERE email=OLD.email AND (device=OLD.id OR
                    (device='' AND hostname=OLD.hostname AND NOT EXISTS (
                        SELECT 1 FROM connect_devices WHERE email=OLD.email AND hostname=OLD.hostname)));
            END;
            CREATE TRIGGER IF NOT EXISTS clear_connect_device_accounts AFTER DELETE ON connect_devices BEGIN
                DELETE FROM connect_device_accounts WHERE email=OLD.email AND device=OLD.id;
            END;
            INSERT OR IGNORE INTO connect_device_accounts(email, device, provider, logged_in, account, plan, checked_at)
                SELECT email, device, provider, logged_in, account, plan, checked_at FROM connect_accounts WHERE device!='';
            DELETE FROM connect_device_accounts WHERE NOT EXISTS (
                SELECT 1 FROM connect_devices WHERE id=connect_device_accounts.device AND email=connect_device_accounts.email);
            UPDATE connect_route SET device='@reconnect' WHERE device NOT IN ('@reconnect', '@auto') AND NOT EXISTS (
                SELECT 1 FROM connect_devices WHERE id=connect_route.device AND email=connect_route.email);
            DELETE FROM connect_accounts WHERE NOT EXISTS (
                SELECT 1 FROM connect_devices WHERE id=connect_accounts.device AND email=connect_accounts.email);
            DELETE FROM connect_checks WHERE NOT EXISTS (
                SELECT 1 FROM connect_devices WHERE email=connect_checks.email AND
                    (id=connect_checks.device OR (connect_checks.device='' AND hostname=connect_checks.hostname)));
        """)

    def approvals(conn, device):
        rows = conn.execute("SELECT provider,ask FROM connect_approval WHERE device=?", (device,))
        return {"codex": False, "claude": False, "agy": False, **{r["provider"]: bool(r["ask"]) for r in rows}}

    jobs.approvals = approvals

    @app.put("/api/me/connect/devices/{device_id}/approval")
    def approval(device_id: str, data: CheckRequest, ask: bool, request: Request):
        email = owner(request)
        require_provider(email, data.provider)
        with closing(connect(db)) as conn, jobs.lock, conn:
            owned(conn, email, device_id)
            conn.execute("INSERT OR REPLACE INTO connect_approval VALUES(?,?,?)", (device_id, data.provider, ask))
        return {"ask": ask}

    def record(conn, email, device, job, ok, detail):
        host = conn.execute("SELECT hostname FROM connect_devices WHERE id=?", (device,)).fetchone()
        latency = int((time.monotonic() - job.started) * 1000) if job.started else None
        with conn:
            conn.execute("""INSERT OR REPLACE INTO connect_checks
                         (email, provider, ok, detail, latency_ms, hostname, checked_at, device)
                         VALUES (?,?,?,?,?,?,?,?)""",
                         (email, job.provider, int(ok), detail, latency if ok else None,
                          host["hostname"] if host else "", int(time.time()), device))

    def checks(email):
        with closing(connect(db)) as conn:
            rows = conn.execute("SELECT provider, ok, detail, latency_ms, hostname, checked_at, device FROM connect_checks "
                                "WHERE email=?", (email,)).fetchall()
        return {r["provider"]: {**dict(r), "ok": bool(r["ok"])} for r in rows}

    jobs.checks = checks
    me = "/api/me/connect/devices/{device_id}/jobs"
    pc = "/api/worker/connect/jobs"

    def require_provider(email, provider):
        if not prefs.allowed(email, provider):
            if provider == "agy" and prefs.agy_availability(email) == "setup_required":
                raise HTTPException(403, "서버에서 Gemini 개인 구독 연결을 아직 활성화하지 않았습니다.")
            raise HTTPException(403, "관리자가 해당 개인 구독 사용을 제한했습니다.")

    def owned(conn, email, device_id):
        row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                           (device_id, email, int(time.time()))).fetchone()
        if not row:
            raise HTTPException(404, "기기 등록을 확인하세요.")
        return row

    def routed(conn, email, device):
        """이 기기가 지금 내 AX 작업을 맡을 수 있는가: 지정한 PC 이거나, 자동 배정이면 내 기기 어느 것이든."""
        route = prefs.selected_pc(email)
        if route == AUTO_ROUTE:
            return bool(conn.execute("SELECT 1 FROM connect_devices WHERE id=? AND email=?", (device, email)).fetchone())
        return route == device

    @app.put("/api/me/connect/route")
    def route(request: Request, device: str = "", ax_consent: bool | None = None):
        email = owner(request)
        with closing(connect(db)) as conn, jobs.lock, conn:
            if device == AUTO_ROUTE:
                # 1.17.0: 켜진 내 기기로 자동 배정. 기기별 자동 실행 동의는 그대로 둔다.
                conn.execute("INSERT OR REPLACE INTO connect_route VALUES (?,?)", (email, AUTO_ROUTE))
                return {"ok": True}
            if device:
                row = owned(conn, email, device)
                if row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                    raise HTTPException(409, "최신 Connect를 실행하세요.")
                if ax_consent is not None:
                    conn.execute("INSERT OR REPLACE INTO connect_consent VALUES (?,?)", (device, ax_consent))
                conn.execute("INSERT OR REPLACE INTO connect_route VALUES (?,?)", (email, device))
            else:
                conn.execute("DELETE FROM connect_route WHERE email=?", (email,))
            for key, job in list(jobs.items.items()):
                if job.ax and key != device and conn.execute(
                        "SELECT 1 FROM connect_devices WHERE email=? AND id=?", (email, key)).fetchone():
                    jobs.items.pop(key, None)  # jobs.lock 을 이미 잡고 있으므로 forget() 대신 직접 정리
                    jobs.cooldown.pop(key, None)
        return {"ok": True}

    queues = defaultdict(asyncio.Lock)

    def busy(device):
        cur = jobs.current(device)
        if device in jobs.bg_devices and (cur is None or cur.background):
            return False  # 4.2.0: 유휴 추론만 돌고 있으면 전경 요청 기준으로는 빈 기기다 (들어오면 선점)
        return queues[device].locked() or bool(cur and cur.state in ("pending", "running"))

    def choose(email, route, family=None):
        """요청을 맡을 내 기기. 없으면(모두 꺼짐) 빈 문자열. 다른 사람 기기는 후보에 오르지 않는다."""
        with closing(connect(db)) as conn, jobs.lock:
            if route != AUTO_ROUTE:
                row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                                   (route, email, int(time.time()))).fetchone()
                if not row:
                    raise LLMError("내 AI 연결에서 선택한 PC의 등록을 확인하세요.")
                if row["version"] != CONNECT:
                    raise LLMError("내 AI 연결에서 선택한 PC의 RD-AX Connect를 업데이트하세요.")
                return route if time.time() - row["seen"] < offline_after else ""
            ready = online_devices(conn, email, offline_after)
            free = [r for r in ready if not busy(r["id"])]
            candidates = free or ready
            order = ai.priority(email)
            choices = []
            for candidate in candidates:
                device = candidate["id"]
                ranked = jobs.ranked(device, prefs, email, family)
                if ranked:
                    choices.append((FAMILY[ranked[0]] != family, order.index(ranked[0]), device))
            return min(choices, key=lambda x: x[:2])[2] if choices else (candidates[0]["id"] if candidates else "")

    def available_families(email):
        route = prefs.selected_pc(email)
        if not eligible(email) or not route or route == PC_RECONNECT_REQUIRED:
            return set()
        with closing(connect(db)) as conn, jobs.lock:
            return {FAMILY[p] for row in online_devices(conn, email, offline_after)
                    if route in (AUTO_ROUTE, row["id"]) for p in jobs.ranked(row["id"], prefs, email)}

    def team_active(email):
        with closing(connect(db)) as conn:
            row = conn.execute("SELECT until FROM team_engine_passes WHERE email=? AND day=?",
                               (email, kst_day())).fetchone()
        return bool(row and row["until"] > time.time())

    def notify_queue(wait, state):
        if notify is None:
            return
        try:
            from .worker_hub import now_iso
            notify({"type": "personal_ai", "owner": wait.email, "project_id": wait.project, "job": wait.id[:8],
                    "state": state, "provider": "", "pc": "", "auto": False, "queue": wait.id,
                    "team_ok": wait.team_ok, "created_at": now_iso()})
        except Exception:  # noqa: BLE001
            pass

    async def run(email, prompt, team_ok=False, family=None):
        """내 AX 작업을 내 기기로 보낸다. team_ok=True 인 호출(에이전트 실행)만 「팀 엔진으로 실행」으로 넘길 수 있다.
        모든 내 기기가 꺼져 있으면 요청을 보관하고(기본 30분) 기기가 켜지면 이어서 처리한다."""
        route = prefs.selected_pc(email)
        if route == PC_RECONNECT_REQUIRED:
            raise LLMError("선택했던 PC가 등록 해제되었습니다. 내 AI 연결에서 PC를 다시 연결해 주세요.")
        if not route:
            return None
        if team_ok and team_active(email):
            return None  # 사용자가 직접 누른 팀 엔진 실행 시간 안
        from .worker_hub import current_project
        wait = None
        handed = False  # 기기 또는 팀 엔진에 넘기면 그쪽이 다음 단계를 알린다
        try:
            while True:
                if wait is not None:
                    if wait.cancelled:
                        raise LLMError("기기를 기다리던 요청을 취소했습니다.")
                    if wait.team:
                        handed = True
                        notify_queue(wait, "team")
                        return None
                device = choose(email, route, family)
                if device:
                    # A research task may request several specialist responses concurrently.
                    # Approve one at a time per PC; with 자동 배정 the next free PC of mine takes the next one.
                    jobs.preempt_background(device)  # 4.2.0: 유휴 추론은 즉시 양보
                    async with queues[device]:
                        if prefs.selected_pc(email) == AUTO_ROUTE and not choose_ok(email, device):
                            continue
                        handed = True
                        return await execute(email, device, prompt, wait.id if wait else None, family)
                if wait is None:
                    now = time.monotonic()
                    wait = Waiting(secrets.token_hex(16), email, current_project(), now, now + queue_wait_s(),
                                   team_ok=team_ok and team_daily_passes() > 0)
                    with jobs.lock:
                        jobs.waiting[wait.id] = wait
                    notify_queue(wait, "queued")
                if time.monotonic() >= wait.deadline:
                    raise LLMError("켜진 내 기기가 없어 보관하던 요청을 마쳤습니다. PC에서 RD-AX Connect를 켠 뒤 다시 요청하세요.")
                await jobs.signal.wait(QUEUE_POLL_S)  # 3.2.0: 기기가 비거나 대기가 풀리면 바로 다시 고른다
        finally:
            if wait is not None:
                with jobs.lock:
                    jobs.waiting.pop(wait.id, None)
                if not handed:
                    notify_queue(wait, "failed")

    def thumbnail_devices(email):
        route = prefs.selected_pc(email)
        if not eligible(email) or not prefs.allowed(email, "agy") or not route or route == PC_RECONNECT_REQUIRED:
            return []
        with closing(connect(db)) as conn, jobs.lock:
            return [r["id"] for r in online_devices(conn, email, offline_after)
                    if route in (AUTO_ROUTE, r["id"]) and ai.logged_in_on(email, r["id"], "agy")]

    def thumbnail_available(email):
        return bool(email and thumbnail_devices(email))

    async def run_thumbnail(email, project, prompt, reference_webp):
        """One owner-bound image request on an eligible Connect device. No text-model or team fallback."""
        if not prompt or len(prompt) > AX_PROMPT_MAX or len(reference_webp) > 100_000:
            raise LLMError("대표 이미지 요청 자료가 너무 큽니다.")
        devices = thumbnail_devices(email)
        if not devices:
            raise LLMError("내 AI 연결에서 본인 PC가 온라인인지, Gemini가 로그인됐는지, Connect가 최신인지 확인하세요.")
        with closing(connect(db)) as conn, jobs.lock:
            available = [pc for pc in devices if not jobs.cooling(pc, THUMBNAIL_KIND)]
            if not available:
                raise LLMError(THUMBNAIL_LIMIT_MESSAGE)
            device = next((pc for pc in available if not busy(pc)), None)
            if device is None:
                raise LLMError("내 PC에서 다른 AI 작업을 처리 중입니다. 완료된 뒤 다시 시도하세요.")
            if not routed(conn, email, device):
                raise LLMError("사용할 PC가 변경됐습니다. 다시 시도하세요.")
            owned(conn, email, device)
            jobs.preempt_background(device)
            consent = conn.execute("SELECT enabled FROM connect_consent WHERE device=?", (device,)).fetchone()
            job = Job(secrets.token_hex(16), prompt, int(time.monotonic()) + 300, provider="agy",
                      ax=True, kind=THUMBNAIL_KIND, reference_webp=base64.b64encode(reference_webp).decode("ascii"))
            job.ax_consent = bool(consent["enabled"]) if consent else False
            jobs.items[device] = job
        ok = False
        tell(email, job, "approval", "", project)
        try:
            while True:
                await jobs.signal.wait(0.3)
                with closing(connect(db)) as conn, jobs.lock:
                    if jobs.current(device) is not job:
                        raise LLMError("PC 요청이 취소되거나 만료됐습니다.")
                    if job.state == "complete":
                        if not routed(conn, email, device) or not eligible(email) or not prefs.allowed(email, "agy"):
                            raise LLMError("개인 Gemini 사용 권한이 변경됐습니다.")
                        ok = True
                        return job.image
                    if job.state not in ("pending", "running"):
                        raise LLMError(job.failure or CHECK_FAIL.get(job.state, "개인 Gemini가 이미지를 반환하지 못했습니다."))
        finally:
            tell(email, job, "done" if ok else "failed", "", project)
            with jobs.lock:
                if jobs.items.get(device) is job:
                    del jobs.items[device]

    def choose_ok(email, device):
        """대기하는 동안 그 기기가 꺼졌거나 해제됐으면 다시 고른다."""
        with closing(connect(db)) as conn:
            return any(r["id"] == device for r in online_devices(conn, email, offline_after))

    def tell(email, job, state, host, project):
        """1.12.0: 내 PC AI 작업 단계를 그 팀원 화면에만 알린다 (본문 · 프롬프트는 보내지 않는다)."""
        if notify is None:
            return
        try:
            from .worker_hub import now_iso
            notify({"type": "personal_ai", "owner": email, "project_id": project, "job": job.id[:8], "state": state,
                    "provider": job.provider, "pc": host, "auto": bool(job.auto), "created_at": now_iso()})
        except Exception:  # noqa: BLE001
            pass

    async def execute(email, device, prompt, job_id=None, family=None):
        from .worker_hub import current_project
        project = current_project()
        with closing(connect(db)) as conn, jobs.lock:
            if not routed(conn, email, device):
                raise LLMError("사용할 PC가 변경되었습니다. 작업을 다시 요청하세요.")
            if not eligible(email) or len(prompt) > AX_PROMPT_MAX or "\0" in prompt:
                raise LLMError(f"개인 PC 권한 또는 입력 길이({AX_PROMPT_MAX:,}자)를 확인하세요.")
            row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                               (device, email, int(time.time()))).fetchone()
            if not row or row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                raise LLMError("내 AI 연결에서 선택한 PC의 등록 및 온라인 상태를 확인하세요.")
            jobs.preempt_background(device)
            current = jobs.current(device)
            if current and (current.state in ("pending", "running") or
                            (not current.check and current.kind not in ("login", "status"))):
                raise LLMError("이전 PC 요청을 먼저 마치거나 정리하세요.")
            job = jobs.tune(Job(job_id or secrets.token_hex(16), prompt, int(time.monotonic()) + 300,
                                provider=jobs.preferred(device, prefs, email, family=family), ax=True), email, device)
            consent = conn.execute("SELECT enabled FROM connect_consent WHERE device=?", (device,)).fetchone()
            job.ax_consent = bool(consent["enabled"]) if consent else None
            jobs.items[device] = job
            user = conn.execute("SELECT display_name FROM users WHERE email=?", (email,)).fetchone()
        host = (user and user["display_name"]) or email.split("@")[0]
        seen = "approval"
        tell(email, job, seen, host, project)
        ok = False
        try:
            while True:
                await jobs.signal.wait(0.3)  # 3.2.0: PC 응답(시작 · 완료)이 오면 바로 깬다
                with jobs.lock:
                    if jobs.current(device) is not job:
                        raise LLMError("PC 요청이 취소되거나 만료되었습니다.")
                    if job.state == "complete":
                        if not eligible(email) or not prefs.allowed(email, job.provider):
                            raise LLMError("개인 구독 권한이 해제되었습니다.")
                        ok = True
                        return job.answer, job.provider
                    if job.state not in ("pending", "running"):
                        raise LLMError(job.failure or CHECK_FAIL.get(job.state, "개인 AI 작업을 완료하지 못했습니다."))
                    now = "running" if job.state == "running" else "approval"
                if now != seen:
                    seen = now
                    tell(email, job, seen, host, project)
        finally:
            tell(email, job, "done" if ok else "failed", host, project)
            with jobs.lock:
                if jobs.items.get(device) is job:
                    del jobs.items[device]

    @app.post(me, dependencies=[Depends(rate_limited)])
    def submit(device_id: str, data: Question, request: Request):
        email = owner(request)
        require_provider(email, data.provider)
        prompt = data.prompt.strip()
        if not prompt or any(not c.isprintable() and c not in "\n\r\t" for c in prompt):
            raise HTTPException(422, "일반 텍스트로 질문을 입력하세요.")
        with closing(connect(db)) as conn, jobs.lock:
            row = owned(conn, email, device_id)
            versions = ("0.5.0", "0.5.1", CONNECT) if data.provider == "codex" else (CONNECT,)
            if row["version"] not in versions or time.time() - row["seen"] >= offline_after:
                raise HTTPException(409, "최신 Connect를 실행한 뒤 다시 시도하세요.")
            jobs.preempt_background(device_id)
            if jobs.current(device_id):
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            job = jobs.tune(Job(secrets.token_hex(16), prompt, int(time.monotonic()) + 300, provider=data.provider), email, device_id)
            jobs.items[device_id] = job
            return {"id": job.id}

    @app.post("/api/me/connect/devices/{device_id}/check", dependencies=[Depends(rate_limited)])
    def request_check(device_id: str, data: CheckRequest, request: Request):
        """Platform 1.8.0: 사용자가 누를 때만 짧은 고정 질문 1회. 정기 실행 없음. PC에서 승인해야 실행된다."""
        email = owner(request)
        require_provider(email, data.provider)
        with closing(connect(db)) as conn, jobs.lock:
            row = owned(conn, email, device_id)
            if row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                raise HTTPException(409, f"Connect v{CONNECT}를 실행 중인 온라인 PC에서만 확인할 수 있습니다.")
            jobs.preempt_background(device_id)
            current = jobs.current(device_id)
            if current and (not current.check or current.state in ("pending", "running")):
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            code = "RDAX-" + secrets.token_hex(3).upper()
            job = jobs.tune(Job(secrets.token_hex(16), check_prompt(code), int(time.monotonic()) + 300,
                                provider=data.provider, check=code, kind="check"), email, device_id)
            jobs.items[device_id] = job
            return {"id": job.id}

    @app.post("/api/me/connect/devices/{device_id}/install", dependencies=[Depends(rate_limited)])
    def install(device_id: str, request: Request, body: dict, remote: bool = False):
        email = owner(request)
        try:
            provider = InstallRequest.model_validate(body).provider
        except ValueError as exc:
            raise HTTPException(400, "공급자 ID만 지정하세요.") from exc
        require_provider(email, provider)
        if not prefs.install_policy(email)[provider]:
            raise HTTPException(403, "관리자가 자동 설치를 막았습니다.")
        with closing(connect(db)) as conn, jobs.lock:
            row = owned(conn, email, device_id)
            if row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                raise HTTPException(409, "최신 Connect를 실행하세요.")
            jobs.preempt_background(device_id)
            cur = jobs.current(device_id)
            if cur and (cur.ax or cur.state in ("pending", "running") or (cur.kind == "ask" and not cur.check)):
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            job = Job(secrets.token_hex(16), "", int(time.monotonic()) + 600, provider=provider, kind="install",
                      remote=remote)
            jobs.items[device_id] = job
            return {"id": job.id}

    @app.post("/api/me/connect/devices/{device_id}/install-all", dependencies=[Depends(rate_limited)])
    def install_all(device_id: str, request: Request):
        """Platform 4.27.0: 이 PC에 없는 공식 프로그램을 한 요청으로 묶는다. 대상은 서버가 정하고(본인 PC 보고 · 관리자 허용),
        명령은 서버가 보내지 않는다. PC의 Connect 가 내장한 공식 설치 명령을 보여 주고 한 번 승인받아 실행한다."""
        email = owner(request)
        policy = prefs.install_policy(email)
        with closing(connect(db)) as conn, jobs.lock:
            row = owned(conn, email, device_id)
            if row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                raise HTTPException(409, "최신 Connect를 실행하세요.")
            have = ai.device_accounts(email).get(device_id, {})
            batch = tuple(p for p in ai.priority(email) if policy[p] and prefs.allowed(email, p)
                          and not (have.get(p) or {}).get("installed") and not (have.get(p) or {}).get("logged_in"))
            if not batch:
                raise HTTPException(409, "이 PC에 새로 설치할 프로그램이 없습니다.")
            jobs.preempt_background(device_id)
            cur = jobs.current(device_id)
            if cur and (cur.ax or cur.state in ("pending", "running") or (cur.kind == "ask" and not cur.check)):
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            job = Job(secrets.token_hex(16), "", int(time.monotonic()) + 600, provider=batch[0], kind="install", batch=batch)
            jobs.items[device_id] = job
            return {"id": job.id, "providers": list(batch)}

    @app.post("/api/me/connect/devices/{device_id}/account", dependencies=[Depends(rate_limited)])
    def account_action(device_id: str, data: AccountAction, request: Request):
        """Platform 1.9.0: 「Claude 연결」 · 「GPT 연결(PC)」 버튼. PC의 Connect 가 공식 CLI 로
        login(브라우저 로그인 창 열기, PC에서 한 번 승인) 또는 status(로그인 상태 읽기)를 실행하고 계정을 보고한다.
        모델 호출이 없어 구독 사용량이 들지 않는다. 비밀번호 · 토큰은 서버로 오지 않는다."""
        email = owner(request)
        require_provider(email, data.provider)
        with closing(connect(db)) as conn, jobs.lock:
            row = owned(conn, email, device_id)
            if row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                raise HTTPException(409, f"Connect v{CONNECT}를 실행 중인 온라인 PC가 필요합니다. 트레이 메뉴의 ‘업데이트 확인’을 누르세요.")
            jobs.preempt_background(device_id)
            cur = jobs.current(device_id)
            if cur and cur.state == "running":
                raise HTTPException(409, "PC에서 처리 중인 요청이 끝난 뒤 다시 시도하세요.")
            if cur and cur.kind not in ("login", "status") and not (
                    (cur.auto and cur.state == "pending") or ((cur.check or cur.kind == "install") and cur.state != "pending")):
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            ttl = 600 if data.action == "login" else 120
            job = Job(secrets.token_hex(16), data.action, int(time.monotonic()) + ttl, provider=data.provider, kind=data.action, remote=data.remote,
                      ax_consent=True if data.action == "login" and data.ax_consent else None)
            jobs.items[device_id] = job
        return {"id": job.id}

    @app.post("/api/me/connect/devices/{device_id}/login-code", dependencies=[Depends(rate_limited)])
    def submit_login_code(device_id: str, data: LoginCode, request: Request):
        """Platform 1.9.1: claude.ai 가 보여 준 1회용 코드를 내 PC의 `claude auth login` 으로 넘긴다.
        코드는 서버 메모리에 PC가 가져갈 때까지만 있고(최대 10분), 기록 · 로그 · DB 에 남기지 않는다."""
        email = owner(request)
        code = data.code.strip()
        if not LOGIN_CODE.match(code):
            raise HTTPException(422, "공식 로그인 페이지에 표시된 코드를 공백 없이 붙여 넣으세요.")
        with closing(connect(db)) as conn, jobs.lock:
            owned(conn, email, device_id)
            job = jobs.current(device_id)
            if not job or job.id != data.job or job.kind != "login" or job.provider not in ("claude", "agy") \
                    or job.state != "running" or not job.login_url:
                raise HTTPException(409, "로그인 요청이 만료되었습니다. ‘연결’을 다시 누르세요.")
            if job.code_sent:
                raise HTTPException(409, "이미 코드를 보냈습니다. 다시 하려면 ‘연결’을 다시 누르세요.")
            job.login_code, job.code_sent = code, True
        return {"ok": True}

    @app.put("/api/me/connect/priority")
    def set_priority(data: Priority, request: Request):
        try:
            return ai.set_priority(owner(request), data.provider, data.order)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.put("/api/me/connect/models")
    def set_models(data: ModelChoice, request: Request):
        email = owner(request)
        try:
            return ai.set_model(email, data.provider, data.model, data.effort)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------ 1.17.0 대기열 · 팀 엔진 수동 실행
    with closing(connect(db)) as conn, conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS team_engine_passes(
                email TEXT NOT NULL, day TEXT NOT NULL, used INTEGER NOT NULL, until INTEGER NOT NULL,
                PRIMARY KEY(email, day));
            CREATE TRIGGER IF NOT EXISTS team_engine_passes_on_user_delete AFTER DELETE ON users BEGIN
                DELETE FROM team_engine_passes WHERE email=lower(OLD.email);
            END;
        """)

    def team_state(conn, email):
        row = conn.execute("SELECT used, until FROM team_engine_passes WHERE email=? AND day=?",
                           (email, kst_day())).fetchone()
        used, until = (row["used"], row["until"]) if row else (0, 0)
        limit = team_daily_passes()
        return {"used": used, "limit": limit, "left": max(0, limit - used),
                "active_until": until if until > time.time() else 0}

    @app.get("/api/me/connect/queue")
    def my_queue(request: Request, response: Response):
        """켜진 내 기기를 기다리는 내 요청과 오늘 남은 「팀 엔진으로 실행」 횟수."""
        email = owner(request)
        response.headers["Cache-Control"] = "no-store"
        now = time.monotonic()
        with jobs.lock:
            items = [{"id": w.id, "project_id": w.project, "waited_s": int(now - w.created),
                      "left_s": max(0, int(w.deadline - now)), "team_ok": w.team_ok}
                     for w in jobs.waiting.values() if w.email == email and not (w.team or w.cancelled)]
        with closing(connect(db)) as conn:
            return {"items": items, "team": team_state(conn, email), "wait_s": queue_wait_s()}

    @app.delete("/api/me/connect/queue/{wait_id}")
    def cancel_wait(wait_id: str, request: Request):
        email = owner(request)
        with jobs.lock:
            w = jobs.waiting.get(wait_id)
            if not w or w.email != email:
                raise HTTPException(404, "기다리는 요청이 없습니다.")
            w.cancelled = True
        return {"ok": True}

    @app.post("/api/me/connect/team-engine", dependencies=[Depends(rate_limited)])
    def team_engine(request: Request, wait: str = ""):
        """「팀 엔진으로 실행」: 본인이 직접 누를 때만 30분 동안 내 에이전트 작업을 팀 엔진(팀 비용)으로 돌린다.
        하루 횟수 한도(TEAM_ENGINE_DAILY_PASSES, 기본 3)가 있고 아이디어방 · Slack 개인 작업에는 쓰지 않는다."""
        email = owner(request)
        with jobs.lock:
            w = jobs.waiting.get(wait) if wait else None
            if wait and (not w or w.email != email):
                raise HTTPException(404, "기다리는 요청이 없습니다.")
            if w and not w.team_ok:
                raise HTTPException(409, "이 요청은 내 AI로만 처리합니다. 내 기기를 켜 주세요.")
            with closing(connect(db)) as conn, conn:
                state = team_state(conn, email)
                if not state["active_until"]:
                    if state["left"] <= 0:
                        raise HTTPException(429, f"오늘 팀 엔진 실행 {state['limit']}회를 모두 썼습니다. 내 기기를 켜거나 내일 다시 시도하세요.")
                    until = int(time.time()) + TEAM_PASS_S
                    conn.execute("INSERT INTO team_engine_passes VALUES (?,?,1,?) ON CONFLICT(email, day) "
                                 "DO UPDATE SET used=used+1, until=excluded.until", (email, kst_day(), until))
                    state = team_state(conn, email)
            for x in jobs.waiting.values():
                if x.email == email and x.team_ok:
                    x.team = True
        return {"ok": True, "team": state}

    @app.delete("/api/me/connect/team-engine")
    def team_engine_off(request: Request):
        email = owner(request)
        with closing(connect(db)) as conn, conn:
            conn.execute("UPDATE team_engine_passes SET until=0 WHERE email=? AND day=?", (email, kst_day()))
            return {"ok": True, "team": team_state(conn, email)}

    def auto_check(conn, row, job):
        """Platform 1.10.0: 로그인이 확인되면 같은 PC에서 응답 확인을 바로 이어 간다(별도 버튼 없음).
        확인 코드만 답하는 고정 질문 1회이며, PC는 방금 로그인한 구독에 한해 승인 창 없이 실행한다.
        최신 Connect 라면 이 PC를 개인 구독 사용 PC로 지정한다."""
        code = "RDAX-" + secrets.token_hex(3).upper()
        prompt = check_prompt(code)
        new = jobs.tune(Job(secrets.token_hex(16), prompt, int(time.monotonic()) + 300,
                            provider=job.provider, check=code, kind="check", auto=bool(AUTO_CHECK.match(prompt))),
                        row["email"], row["id"])
        jobs.items[row["id"]] = new
        if row["version"] == CONNECT:
            with conn:
                if job.ax_consent:
                    conn.execute("INSERT OR IGNORE INTO connect_consent VALUES (?,1)", (row["id"],))
                # 1.17.0: 이미 다른 내 기기를 쓰고 있으면 두 기기 모두 쓰도록 자동 배정으로 바꾼다.
                cur = prefs.selected_pc(row["email"])
                other = cur not in ("", PC_RECONNECT_REQUIRED, AUTO_ROUTE, row["id"]) and conn.execute(
                    "SELECT 1 FROM connect_devices WHERE id=? AND email=?", (cur, row["email"])).fetchone()
                if cur != AUTO_ROUTE:
                    conn.execute("INSERT OR REPLACE INTO connect_route VALUES (?,?)",
                                 (row["email"], AUTO_ROUTE if other else row["id"]))
        return new

    @app.post("/api/worker/connect/accounts")
    def report_accounts(data: AccountReport, request: Request):
        """Connect 0.9: 공식 상태 명령 결과(로그인 여부 · 계정 이메일 · 요금제 · CLI 버전)만 받는다."""
        with jobs.lock, closing(connect(db)) as conn:
            row = identify(conn, request)
            active_job = jobs.current(row["id"])
            if data.refresh_only and active_job and active_job.state in ("pending", "running"):
                return {"ok": True}
            host = conn.execute("SELECT hostname FROM connect_devices WHERE id=?", (row["id"],)).fetchone()
            items = [i for i in data.items if prefs.allowed(row["email"], i.provider)]
            ai.save_accounts(row["email"], row["id"], host["hostname"] if host else "", [i.model_dump() for i in items])
            job = jobs.current(row["id"])
            if not data.refresh_only and job and job.kind in ("login", "status") and job.state in ("pending", "running"):
                mine = next((i for i in items if i.provider == job.provider), None)
                if job.kind == "login" and mine and mine.logged_in:
                    auto_check(conn, row, job)
                else:
                    job.state = "complete"
                    job.expires = int(time.monotonic()) + 60
        return {"ok": True}

    @app.delete(me + "/{job_id}")
    def remove(device_id: str, job_id: str, request: Request):
        email = owner(request)
        with closing(connect(db)) as conn, jobs.lock:
            owned(conn, email, device_id)
            job = jobs.current(device_id)
            # 1.9.1: Claude 로그인 대기는 실행 중이어도 취소할 수 있다 (PC는 코드 대신 409 를 받고 멈춘다)
            if not job or job.id != job_id or (job.state == "running" and job.kind != "login"):
                raise HTTPException(409, "이미 실행 중이거나 만료되었습니다.")
            del jobs.items[device_id]
        return {"ok": True}

    def check_client(conn, row, job):
        for provider in job.batch or (job.provider,):
            require_provider(row["email"], provider)
            if job.kind == "install" and not prefs.install_policy(row["email"])[provider]:
                raise HTTPException(403, "관리자가 자동 설치를 막았습니다.")
        if job.ax and not routed(conn, row["email"], row["id"]):
            raise HTTPException(409, "개인 AI 연결이 변경되었습니다.")
        if (job.ax or job.provider in ("claude", "agy") or job.kind == "install") and row["version"] != CONNECT:
            raise HTTPException(409, "최신 Connect를 실행하세요.")

    @app.post(pc + "/wait")
    async def wait_for_job(request: Request, response: Response, timeout: float = 25.0):
        """Engine 3.2.0 (선택형 롱폴): 이 PC에 새 작업이 생길 때까지 최대 timeout 초(1~25) 붙잡았다가 바로 알린다.
        ready=true 면 기존 작업 조회(POST jobs)로 받아 간다. 기존 Connect(15초 주기)는 이 주소를 부르지 않아도 그대로 동작한다."""
        response.headers["Cache-Control"] = "no-store"

        def has_pending() -> tuple[str, bool]:
            with closing(connect(db)) as conn, jobs.lock:
                row = identify(conn, request)
                job = jobs.current(row["id"])
                return row["id"], bool(job and job.state == "pending")

        _device, ready = await asyncio.to_thread(has_pending)
        deadline = time.monotonic() + max(1.0, min(float(timeout), LONG_POLL_MAX_S))
        while not ready:
            left = deadline - time.monotonic()
            if left <= 0 or await request.is_disconnected():
                break
            await jobs.signal.wait(min(left, 5.0))
            _device, ready = await asyncio.to_thread(has_pending)
        return {"ready": ready}

    @app.post(pc)
    def pending(request: Request, response: Response, info: ClientInfo | None = None):
        response.headers["Cache-Control"] = "no-store"
        with closing(connect(db)) as conn, jobs.lock:
            row = identify(conn, request)
            job = jobs.current(row["id"])
            install_allowed = {p: flag and prefs.allowed(row["email"], p)
                               for p, flag in prefs.install_policy(row["email"]).items()}
            policy = {"email": row["email"], "agy_allowed": prefs.allowed(row["email"], "agy"),
                      "install_allowed": install_allowed}
            if job and job.state == "pending":
                if (job.ax or job.provider in ("claude", "agy") or job.kind == "install") and getattr(info, "version", "") != CONNECT:
                    raise HTTPException(409, "최신 Connect를 실행하세요.")
                check_client(conn, row, job)
                if job.ax:
                    consent = conn.execute("SELECT enabled FROM connect_consent WHERE device=?", (row["id"],)).fetchone()
                    if approvals(conn, row["id"])[job.provider] or (consent and not consent["enabled"]):
                        job.ax_consent = False
                    elif consent:
                        job.ax_consent = True
            return {**policy, "job": job.id, "prompt": job.prompt, "provider": job.provider,
                    "remote": job.remote, "batch": list(job.batch),
                    "check": bool(job.check), "kind": job.kind, "model": job.model, "effort": job.effort,
                    "ax": job.ax, "ax_consent": job.ax_consent, "auto": job.auto,
                    **({"reference_webp": job.reference_webp} if job.kind == THUMBNAIL_KIND else {})} if job and job.state == "pending" else policy

    @app.post(pc + "/{job_id}/login")
    def login_step(job_id: str, data: LoginStep, request: Request):
        """Connect 0.9.1: url = CLI 가 출력한 로그인 주소 등록, code = 사용자가 붙여 넣은 코드 한 번 가져가기.
        Connect 0.10.0: GPT(Codex) 는 공식 app-server 기기 코드 로그인 — url(OpenAI 주소) · usercode(기기 코드) 를 등록한다.
        wait = 로그인을 기다리는 동안 대시보드에서 취소했는지 확인(취소 · 만료면 409)."""
        with closing(connect(db)) as conn, jobs.lock:
            row = identify(conn, request)
            job = jobs.current(row["id"])
            if not job or job.id != job_id or job.kind != "login" or job.state != "running":
                raise HTTPException(409, "만료되었거나 이미 처리했습니다.")
            if data.action == "wait":
                return {"ok": True}
            if data.action == "url":
                url = data.answer.strip()
                if not login_url_ok(url, job.provider):
                    raise HTTPException(422, "공식 로그인 주소가 아닙니다.")
                job.login_url = url
                return {"ok": True}
            if data.action == "usercode":
                user_code = data.answer.strip()
                if job.provider != "codex" or not USER_CODE.match(user_code):
                    raise HTTPException(422, "기기 코드 형식이 아닙니다.")
                job.user_code = user_code
                return {"ok": True}
            if job.provider not in ("claude", "agy"):
                raise HTTPException(409, "Claude · Gemini 로그인에서만 코드를 붙여 넣습니다.")
            code, job.login_code = job.login_code, ""
            return {"ok": True, "code": code}

    @app.post(pc + "/{job_id}")
    def decide(job_id: str, data: Decision, request: Request):
        try:
            return _decide(job_id, data, request)
        finally:
            jobs.signal.fire()  # 3.2.0: 기다리는 AX 작업을 바로 깨운다

    def _decide(job_id: str, data: Decision, request: Request):
        with closing(connect(db)) as conn, jobs.lock:
            row = identify(conn, request)
            job = jobs.current(row["id"])
            expected = "pending" if data.action in ("start", "decline") else "running"
            if not job or job.id != job_id or job.state != expected:
                raise HTTPException(409, "만료되었거나 이미 처리했습니다.")
            if data.action in ("start", "complete"):
                check_client(conn, row, job)
            if job.kind == THUMBNAIL_KIND:
                if (data.action == "complete") != bool(data.image) or data.answer:
                    raise HTTPException(422, "이미지 응답을 확인하세요.")
                if data.action == "complete":
                    try:
                        job.image = base64.b64decode(data.image, validate=True)
                    except (ValueError, binascii.Error):
                        raise HTTPException(422, "이미지 응답 형식이 잘못됐습니다.") from None
                if data.action == "quota":
                    jobs.cooldown[(row["id"], THUMBNAIL_KIND)] = time.monotonic() + 300
                    job.failure = THUMBNAIL_LIMIT_MESSAGE
                if data.action == "failed" and data.reason:
                    job.failure = CHECK_ERRORS[data.reason]
                job.state = "running" if data.action == "start" else data.action
                job.expires = int(time.monotonic()) + 150
                return {"ok": True}
            if data.image:
                raise HTTPException(422, "이 요청에서는 파일을 받을 수 없습니다.")
            if job.kind == "install":
                if data.action == "complete" and not job.batch:
                    jobs.items[row["id"]] = Job(secrets.token_hex(16), "login", int(time.monotonic()) + 600,
                                                provider=job.provider, kind="login", remote=job.remote)
                elif data.action in ("start", "failed", "decline", "complete"):
                    # 묶음 설치의 complete 는 상태만 남긴다. 로그인은 대시보드가 설치된 것부터 차례로 요청한다.
                    job.state = "running" if data.action == "start" else data.action
                    # PC는 프로그램마다 최대 10분을 기다린다. 묶음은 그만큼 늘리고 확인 시간을 조금 더 둔다.
                    running = 660 * len(job.batch) if job.batch else 600
                    job.expires = int(time.monotonic()) + (running if data.action == "start" else 90)
                else:
                    raise HTTPException(422, "설치 결과를 확인하세요.")
                return {"ok": True}
            if job.kind in ("login", "status"):
                # 계정 작업은 결과를 /accounts 로 따로 보고한다. 여기서는 진행 상태만 바꾼다.
                if data.action not in ("start", "decline", "failed", "complete"):
                    raise HTTPException(422, "계정 작업에 맞지 않는 응답입니다.")
                job.state = "running" if data.action == "start" else data.action
                job.expires = int(time.monotonic()) + (600 if data.action == "start" else 60)
                return {"ok": True}
            if (data.action == "complete") != bool(data.answer.strip()):
                raise HTTPException(422, "응답 본문을 확인하세요.")
            if job.check:
                # 응답 확인: 결과만 기록하고 Claude로 전환하거나 AX 작업 대기열에 섞지 않는다.
                if data.action == "start":
                    job.started = time.monotonic()
                else:
                    ok = data.action == "complete" and job.check in data.answer
                    failure = "mismatch" if data.action == "complete" else data.action
                    detail = f"{CHECK_LABEL[job.provider]} 답변 확인" if ok else CHECK_FAIL[failure]
                    if data.action == "failed" and data.reason:
                        detail = CHECK_ERRORS[data.reason]
                    record(conn, row["email"], row["id"], job, ok, detail)
                    if data.action == "complete":
                        with conn:
                            conn.execute("UPDATE connect_devices SET seen=? WHERE id=?", (int(time.time()), row["id"]))
                            if ok:
                                conn.execute("INSERT OR REPLACE INTO device_success SELECT id,? FROM connect_devices WHERE id=?",
                                             (int(time.time()), row["id"]))
                job.state = "running" if data.action == "start" else data.action
                job.answer = data.answer[:500] if data.action == "complete" else ""
                job.expires = int(time.monotonic()) + 300
                return {"ok": True} if data.action == "start" else {"ok": True, "check_ok": ok}
            if data.action == "quota":
                jobs.cooldown[(row["id"], job.provider)] = time.monotonic() + 300
                if job.background or job.kind == FW_IMPLEMENT_KIND:
                    job.state = "quota"
                    return {"ok": True}
                try:
                    replacement = jobs.preferred(row["id"], prefs, row["email"])
                except LLMError:
                    replacement = None
                if replacement and row["version"] == CONNECT:
                    job.id = secrets.token_hex(16)
                    job.provider = replacement
                    jobs.tune(job, row["email"], row["id"])
                    job.state = "pending"
                    job.expires = int(time.monotonic()) + 300
                    return {"ok": True, "job": job.id}
            if data.action in ("complete", "withheld"):
                with conn:
                    conn.execute("UPDATE connect_devices SET seen=? WHERE id=?", (int(time.time()), row["id"]))
                    conn.execute("INSERT OR REPLACE INTO device_success SELECT id,? FROM connect_devices WHERE id=?",
                                 (int(time.time()), row["id"]))
            job.state = "running" if data.action == "start" else data.action
            job.answer = data.answer if data.action == "complete" else ""
            if data.action == "failed" and data.reason:
                job.failure = CHECK_ERRORS[data.reason]
            # 3.5.0: 과제 단계 작업은 PC 가 10분까지 돌 수 있으므로 시작 뒤 15분 유지 (이전 5분이면 서버가 먼저 끊었다)
            job.expires = int(time.monotonic()) + (AX_RUNNING_S if job.ax and data.action == "start" else 300)
        return {"ok": True}

    async def try_run_proactive(email, prompt, *, timeout_s: float = 18.0):
        """Platform 4.2.0: 능동형 코파일럿 유휴 추론. 본인 PC 가 온라인 · AX 자동 실행 동의 · 유휴일 때만
        경량 모델로 1회 실행하고 (answer, provider, model) 을 돌려준다. 조건이 하나라도 안 맞으면 대기열에 넣지 않고 즉시 None.
        알림(tell) · 대기 보관 · 상태 표시를 만들지 않으며, 전경 요청이 오면 선점되어 None 으로 끝난다."""
        if not prompt or len(prompt) > AX_PROMPT_MAX or "\0" in prompt:
            return None
        try:
            if not eligible(email):
                return None
        except Exception:  # noqa: BLE001
            return None
        with jobs.lock:
            if any(w.email == email for w in jobs.waiting.values()):
                return None  # 이미 기기를 기다리는 본인 요청이 있으면 양보
        route = prefs.selected_pc(email)
        if not route or route == PC_RECONNECT_REQUIRED:
            return None
        try:
            device = choose(email, route)
        except LLMError:
            return None
        if not device:
            return None
        lock = queues[device]
        if lock.locked() or device in jobs.bg_devices:
            return None
        with jobs.lock:
            if jobs.current(device) is not None:
                return None
        await lock.acquire()  # 비어 있으므로 기다리지 않고 바로 잡힌다
        job = None
        try:
            with closing(connect(db)) as conn, jobs.lock:
                if not routed(conn, email, device):
                    return None
                row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                                   (device, email, int(time.time()))).fetchone()
                if not row or row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                    return None
                consent = conn.execute("SELECT enabled FROM connect_consent WHERE device=?", (device,)).fetchone()
                if not consent or not consent["enabled"]:
                    return None  # 동의 없는 PC 에는 승인 창이 뜨므로 보내지 않는다
                if jobs.current(device) is not None:
                    return None
                try:
                    provider = jobs.preferred(device, prefs, email)
                except LLMError:
                    return None
                if approvals(conn, device)[provider]:
                    return None
                model, effort = _lightweight_preset(ai, email, provider)
                job = Job(secrets.token_hex(16), prompt, int(time.monotonic()) + int(timeout_s) + 15, provider=provider,
                          ax=True, ax_consent=True, background=True, model=model, effort=effort)
                jobs.bg_devices.add(device)
                jobs.items[device] = job
            deadline = time.monotonic() + max(1.0, float(timeout_s))
            while True:
                await jobs.signal.wait(0.3)
                with jobs.lock:
                    if jobs.current(device) is not job:
                        return None  # 선점 · 만료
                    if job.state == "complete":
                        if not eligible(email) or not prefs.allowed(email, job.provider):
                            return None
                        return job.answer, job.provider, job.model
                    if job.state not in ("pending", "running"):
                        return None  # 거절 · 실패 · 한도
                if time.monotonic() >= deadline:
                    return None
        finally:
            with jobs.lock:
                if job is not None and jobs.items.get(device) is job:
                    del jobs.items[device]
                jobs.bg_devices.discard(device)
            lock.release()

    jobs.try_run_proactive = try_run_proactive
    async def try_run_scheduled(email, prompt, *, timeout_s: float = 600.0, allow_switch: bool = False,
                                interactive: bool = False):
        """Engine 4.13.0: 주간보고 예약 작성. 본인 PC · 본인 구독만 쓰고 대기열에 넣지 않는다.

        사용자가 고른 모델 · 노력 정도를 그대로 쓰고(경량 전환 없음), 본인 전경 요청이 오면 양보(선점)한다.
        「매번 승인」 공급자, AX 자동 실행 동의가 없는 PC 에는 보내지 않는다. interactive=True(본인이 누른 「내 AI로 작성」)면
        PC 의 승인 창을 거치는 것으로 보고 두 조건을 건너뛴다. 결과는 늘 dict:
        {"ok", "answer", "provider", "model", "reason"}. reason 은 화면이 복구 단추를 고르는 데 쓴다.
        팀 공용 키 · 다른 사람 구독 · 유료 API 로 넘어가지 않는다."""
        def fail(reason, provider="", model=""):
            return {"ok": False, "answer": "", "provider": provider, "model": model, "reason": reason}

        if not prompt or len(prompt) > AX_PROMPT_MAX or "\0" in prompt:
            return fail("too_long")
        try:
            if not eligible(email):
                return fail("not_allowed")
        except Exception:  # noqa: BLE001
            return fail("not_allowed")
        route = prefs.selected_pc(email)
        if not route:
            return fail("no_pc")
        if route == PC_RECONNECT_REQUIRED:
            return fail("reconnect")
        with jobs.lock:
            if any(w.email == email for w in jobs.waiting.values()):
                return fail("busy")  # 본인 요청이 기기를 기다리는 중이면 양보
        try:
            device = choose(email, route)
        except LLMError:
            return fail("update_connect")
        if not device:
            return fail("offline")
        lock = queues[device]
        if lock.locked() or device in jobs.bg_devices:
            return fail("busy")
        tried: list[str] = []
        await lock.acquire()
        try:
            while True:
                job = None
                with closing(connect(db)) as conn, jobs.lock:
                    if not routed(conn, email, device):
                        return fail("reconnect")
                    row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                                       (device, email, int(time.time()))).fetchone()
                    if not row or row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                        return fail("offline")
                    consent = conn.execute("SELECT enabled FROM connect_consent WHERE device=?", (device,)).fetchone()
                    agreed = bool(consent and consent["enabled"])
                    if not agreed and not interactive:
                        return fail("no_consent")
                    if jobs.current(device) is not None:
                        return fail("busy")
                    order = [p for p in ai.priority(email) if prefs.allowed(email, p)]
                    if not allow_switch:
                        order = order[:1]  # 우선 구독 하나만. 한도 · 장애면 다른 구독으로 넘어가지 않는다
                    cands = [p for p in order if p not in tried]
                    usable = [p for p in cands if not jobs.cooling(device, p)]
                    legacy = not ai.device_accounts(email).get(device)  # 계정 상태를 보고하지 않는 이전 기기
                    ranked = [p for p in usable if (p != "agy" if legacy else ai.logged_in_on(email, device, p))]
                    if not ranked:
                        return fail("quota" if tried or (cands and not usable) else "login",
                                    tried[-1] if tried else (cands[0] if cands else ""))
                    provider = ranked[0]
                    if approvals(conn, device)[provider] and not interactive:
                        return fail("approval_mode", provider)
                    job = jobs.tune(Job(secrets.token_hex(16), prompt, int(time.monotonic()) + int(timeout_s) + 30,
                                        provider=provider, ax=True, ax_consent=agreed, background=True), email, device)
                    jobs.bg_devices.add(device)
                    jobs.items[device] = job
                tried.append(job.provider)
                deadline = time.monotonic() + max(5.0, float(timeout_s))
                outcome = None
                try:
                    while outcome is None:
                        await jobs.signal.wait(0.3)
                        with jobs.lock:
                            if jobs.current(device) is not job:
                                outcome = fail("preempted", job.provider, job.model)
                            elif job.state == "complete":
                                if not eligible(email) or not prefs.allowed(email, job.provider):
                                    outcome = fail("not_allowed", job.provider, job.model)
                                else:
                                    outcome = {"ok": True, "answer": job.answer, "provider": job.provider,
                                               "model": job.model, "reason": ""}
                            elif job.state == "quota":
                                outcome = fail("quota", job.provider, job.model)
                            elif job.state not in ("pending", "running"):
                                outcome = fail("declined" if job.state == "decline" else "failed", job.provider, job.model)
                        if outcome is None and time.monotonic() >= deadline:
                            outcome = fail("timeout", job.provider, job.model)
                finally:
                    with jobs.lock:
                        if jobs.items.get(device) is job:
                            del jobs.items[device]
                        jobs.bg_devices.discard(device)
                if outcome["reason"] in ("quota", "failed") and allow_switch:
                    continue  # 미리 허용한 본인의 다른 구독 한 번
                return outcome
        finally:
            lock.release()

    def route_status(email):
        """Platform 4.90.0 (5.0 단위 06): 개인방이 쓸 수 있는 내 연결을 본인에게 보이는 사실만으로 판정한다.
        기기마다 온라인 · 최신 여부, 공급자마다 관리자 허용 · 로그인 · 일시 한도 대기. 사용량은 기기가 보고한 것만 싣는다(추정 금지).
        요청을 보내지 않는다. 다른 사람 기기는 보지 않는다."""
        email = (email or "").strip().lower()
        route = prefs.selected_pc(email) if email else ""
        out = {"route": route, "eligible": bool(email and eligible(email)), "devices": []}
        if not email:
            return out
        accounts = ai.device_accounts(email)
        now = time.time()
        with closing(connect(db)) as conn, jobs.lock:
            rows = conn.execute("SELECT id, hostname, version, seen FROM connect_devices WHERE email=? AND expires>? ORDER BY seen DESC",
                                (email, int(now))).fetchall()
            for r in rows:
                if route not in (AUTO_ROUTE, r["id"]):
                    continue
                provs = []
                for p in ai.priority(email):
                    info = accounts.get(r["id"], {}).get(p, {})
                    usage = [u for u in info.get("usage", []) if isinstance(u, dict) and isinstance(u.get("remaining"), (int, float))]
                    provs.append({"provider": p, "family": FAMILY[p], "label": CHECK_LABEL.get(p, p),
                                  "allowed": bool(prefs.allowed(email, p)), "logged_in": bool(ai.logged_in_on(email, r["id"], p)),
                                  "cooling": bool(jobs.cooling(r["id"], p)),
                                  "remaining": min(u["remaining"] for u in usage) if usage else None})
                out["devices"].append({"id": r["id"], "hostname": r["hostname"], "current": r["version"] == CONNECT,
                                       "online": now - r["seen"] < offline_after, "busy": busy(r["id"]), "providers": provs})
        return out

    jobs.route_status = route_status
    jobs.try_run_scheduled = try_run_scheduled
    jobs.thumbnail_available = thumbnail_available
    jobs.run_thumbnail = run_thumbnail
    run.available_families = available_families
    return jobs, run
