"""v0.85 중앙 워커 허브 (/ws/worker) — 팀원 PC 의 eztem-worker 와 아웃바운드 WebSocket 으로 연결.

흐름
  1. 팀원 PC 의 worker/eztem_worker.py 가 wss://<공개 주소>/ws/worker 로 접속 (개인 토큰: Authorization: Bearer ...)
     - 토큰은 v0.8 개인 MCP 토큰과 같은 표(user_mcp_tokens)를 쓴다 → 대시보드 [내 AI 연결] 에서 발급
  2. 워커가 hello {engines: [codex, gemini] (v0.92: claude 는 서버가 걸러 냄), default_engine, hostname, version} 를 보낸다
  3. 그 팀원이 Slack/대시보드에서 작업을 요청하면 LLMClient 가 hub.run(email, ...) 으로 프롬프트를 보낸다 (1순위)
     → 워커는 로컬 codex / gemini CLI(개인 구독)로 실행하고 stream 이벤트 · 최종 result 를 돌려준다
  4. 실패·시간초과·오프라인이면 LLMClient 가 2순위(개인 API 키) → 3순위(팀 공용 키)로 넘긴다

프로토콜 (JSON 텍스트 프레임)
  worker → server : hello | event {job_id, text} | result {job_id, text, engine, model, duration_ms} |
                    error {job_id, message} | pong
  server → worker : welcome {email, server_version} | job {job_id, engine, system, prompt, model, timeout_s, mcp_url,
                    project_id} | cancel {job_id} | ping
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from .db_utils import connect as db_connect, retry_locked
from .db_v085_migration import migrate

log = logging.getLogger("rdax.worker")

# v0.92: 「내 AI 연결」은 GPT(Codex) · Gemini 전용 — Claude 는 워커에서도 받지 않는다
ENGINES = ("codex", "gemini")
ENGINE_LABELS = {"codex": "GPT (Codex · ChatGPT 구독)", "gemini": "Gemini (Gemini 구독)"}
ENGINE_SHORT = {"codex": "GPT (Codex)", "gemini": "Gemini"}
# 팀 엔진이 요청한 제공사 → 같은 회사 구독 CLI (claude 요청은 연결된 GPT/Gemini 로 매핑)
PROVIDER_ENGINE = {"openai": "codex", "gemini": "gemini"}
PING_INTERVAL_S = 25.0  # Cloudflare 유휴 연결 끊김(100초) 방지

# 지금 실행 중인 과제 (대시보드 'AI 분석 작업 현황' 라이브 로그에 붙일 project_id)
_PROJECT: contextvars.ContextVar[str] = contextvars.ContextVar("rdax_worker_project", default="")


def set_current_project(project_id: str) -> None:
    _PROJECT.set(project_id or "")


def current_project() -> str:
    return _PROJECT.get()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkerError(RuntimeError):
    pass


@dataclass
class WorkerConn:
    email: str
    send: Callable[[dict[str, Any]], Any]          # async (dict) -> None
    engines: list[str] = field(default_factory=list)
    default_engine: str = ""
    hostname: str = ""
    version: str = ""
    bridge_root: str = ""
    mirrored_ids: tuple[str, ...] = ()
    conn_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    connected_at: str = field(default_factory=now_iso)
    last_seen: float = field(default_factory=time.monotonic)
    jobs: int = 0
    done: int = 0
    failed: int = 0

    def info(self) -> dict[str, Any]:
        return {"conn_id": self.conn_id, "engines": self.engines, "default_engine": self.default_engine,
                "hostname": self.hostname, "version": self.version, "connected_at": self.connected_at,
                "running_jobs": self.jobs, "done_jobs": self.done, "failed_jobs": self.failed,
                "last_seen_sec": int(time.monotonic() - self.last_seen)}


class WorkerPrefs:
    """worker_prefs 표: 팀원별 기본 구독 엔진 · 워커 사용 여부."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        migrate(self.db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)

        self._conn.execute("CREATE TABLE IF NOT EXISTS subscription_blocks("
                           "email TEXT NOT NULL, engine TEXT NOT NULL, PRIMARY KEY(email, engine))")

        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS connect_policy(
                email TEXT NOT NULL, provider TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
                install INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(email,provider));
            CREATE TRIGGER IF NOT EXISTS connect_policy_delete AFTER DELETE ON users BEGIN
                DELETE FROM connect_policy WHERE email=lower(OLD.email);
            END;
        """)
        self._conn.execute("CREATE TABLE IF NOT EXISTS connect_route(email TEXT PRIMARY KEY, device TEXT NOT NULL)")

    def selected_pc(self, email: str) -> str:
        with self._lock:
            row = self._conn.execute("SELECT device FROM connect_route WHERE email=?", (email.strip().lower(),)).fetchone()
            return row[0] if row else ""

    def install_policy(self, email: str) -> dict[str, bool]:
        with self._lock:
            rows = self._conn.execute("SELECT provider,install FROM connect_policy WHERE email=?",
                                      (email.strip().lower(),)).fetchall()
        return {"codex": True, "claude": True, "agy": False, **{p: bool(enabled) for p, enabled in rows}}

    def set_install(self, email: str, provider: str, enabled: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO connect_policy(email,provider,install) VALUES(?,?,?) "
                               "ON CONFLICT(email,provider) DO UPDATE SET install=excluded.install",
                               (email.strip().lower(), provider, enabled))

    def agy_availability(self, email: str) -> str:
        if os.getenv("RDAX_AGY_TERMS_CONFIRMED") != "1":
            return "setup_required"
        with self._lock:
            row = self._conn.execute(
                "SELECT enabled FROM connect_policy WHERE email=? AND provider='agy'",
                (email.strip().lower(),),
            ).fetchone()
        return "blocked" if row is not None and not row["enabled"] else "ready"

    def allowed(self, email: str, engine: str) -> bool:
        if engine == "agy":
            return self.agy_availability(email) == "ready"
        with self._lock:
            return engine in (*ENGINES, "claude") and not self._conn.execute(
                "SELECT 1 FROM subscription_blocks WHERE email=? AND engine=?",
                (email.strip().lower(), engine)).fetchone()

    def set_allowed(self, email: str, engine: str, allowed: bool) -> None:
        with self._lock, self._conn:
            if engine == "agy":
                self._conn.execute("INSERT INTO connect_policy(email,provider,enabled) VALUES(?,?,?) "
                                   "ON CONFLICT(email,provider) DO UPDATE SET enabled=excluded.enabled",
                                   (email.strip().lower(), engine, allowed))
                return
            sql = ("DELETE FROM subscription_blocks WHERE email=? AND engine=?" if allowed else
                   "INSERT OR IGNORE INTO subscription_blocks VALUES(?,?)")
            self._conn.execute(sql, (email.strip().lower(), engine))

    def close(self) -> None:
        self._conn.close()

    def get(self, email: str) -> dict[str, Any]:
        with self._lock:
            r = self._conn.execute("SELECT * FROM worker_prefs WHERE user_email = ?", ((email or "").lower(),)).fetchone()
        return dict(r) if r else {"user_email": (email or "").lower(), "preferred_engine": "", "enabled": 1, "updated_at": ""}

    @retry_locked
    def put(self, email: str, *, preferred_engine: Optional[str] = None, enabled: Optional[bool] = None) -> dict[str, Any]:
        cur = self.get(email)
        eng = cur["preferred_engine"] if preferred_engine is None else (preferred_engine or "")
        if eng and eng not in ENGINES:
            if eng in ("claude", "anthropic"):
                raise ValueError("「내 AI 연결」은 GPT(Codex) · Gemini 만 지원합니다. Claude 는 선택할 수 없습니다.")
            raise ValueError(f"엔진은 {', '.join(ENGINES)} 중 하나입니다.")
        en = int(cur["enabled"] if enabled is None else bool(enabled))
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO worker_prefs(user_email, preferred_engine, enabled, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_email) DO UPDATE SET preferred_engine = excluded.preferred_engine, "
                "enabled = excluded.enabled, updated_at = excluded.updated_at",
                ((email or "").lower(), eng, en, now_iso()))
        return self.get(email)


class WorkerHub:
    def __init__(self, *, prefs: Optional[WorkerPrefs] = None, broadcast: Optional[Callable[[dict[str, Any]], None]] = None,
                 enabled: bool = True, timeout_s: float = 300.0, mcp_url_fn: Optional[Callable[[], str]] = None):
        self.prefs = prefs
        self.broadcast = broadcast or (lambda ev: None)
        self.enabled = enabled
        self.timeout_s = timeout_s
        self.mcp_url_fn = mcp_url_fn or (lambda: "")
        self._conns: dict[str, list[WorkerConn]] = {}
        self._streams: dict[str, asyncio.Queue] = {}
        self._quiet_jobs: set[str] = set()
        self._pending: dict[str, tuple[asyncio.Future, WorkerConn]] = {}
        self._dead_until: dict[str, float] = {}

    # ------------------------------------------------------------ 연결 관리
    def register(self, conn: WorkerConn) -> None:
        email = conn.email.lower()
        self._conns.setdefault(email, []).append(conn)
        self._dead_until.pop(email, None)
        log.info("eztem-worker 연결: %s (%s, %s)", email, conn.hostname, ",".join(conn.engines) or "엔진 없음")
        self.broadcast({"type": "worker", "email": email, "online": True,
                        "message": f"{email} 님의 AI 워커가 연결되었습니다 ({', '.join(ENGINE_SHORT.get(e, e) for e in conn.engines)})"})

    def unregister(self, conn: WorkerConn) -> None:
        email = conn.email.lower()
        lst = [c for c in self._conns.get(email, []) if c.conn_id != conn.conn_id]
        if lst:
            self._conns[email] = lst
        else:
            self._conns.pop(email, None)
        for jid, (fut, c) in list(self._pending.items()):
            if c.conn_id == conn.conn_id and not fut.done():
                fut.set_exception(WorkerError("워커 연결이 끊어졌습니다."))
        log.info("eztem-worker 연결 끊김: %s", email)
        self.broadcast({"type": "worker", "email": email, "online": bool(lst), "message": f"{email} 님의 AI 워커 연결이 끊겼습니다"})

    def connections(self, email: str) -> list[WorkerConn]:
        return list(self._conns.get((email or "").lower(), []))

    def online_emails(self) -> set[str]:
        return {e for e, lst in self._conns.items() if lst}

    def status(self, email: str) -> dict[str, Any]:
        conns = self.connections(email)
        pref = self.prefs.get(email) if self.prefs else {"preferred_engine": "", "enabled": 1}
        engines = sorted({e for c in conns for e in c.engines}, key=lambda e: ENGINES.index(e) if e in ENGINES else 9)
        active = self.pick_engine(email, "")
        return {"online": bool(conns), "enabled": bool(pref.get("enabled", 1)) and self.enabled,
                "server_enabled": self.enabled, "engines": engines,
                "preferred_engine": pref.get("preferred_engine") or "",
                "active_engine": active or "", "active_label": ENGINE_SHORT.get(active or "", ""),
                "connections": [c.info() for c in conns]}

    def all_status(self) -> list[dict[str, Any]]:
        return [{"email": e, **self.status(e)} for e in sorted(self.online_emails())]

    # ------------------------------------------------------------ 라우팅
    def pick_engine(self, email: str, provider: str) -> Optional[str]:
        conns = self.connections(email)
        if not conns:
            return None
        engines = [e for c in conns for e in c.engines if e in ENGINES and (not self.prefs or self.prefs.allowed(email, e))]
        if not engines:
            return None
        pref = (self.prefs.get(email).get("preferred_engine") if self.prefs else "") or ""
        if pref in engines:
            return pref
        same = PROVIDER_ENGINE.get(provider or "")
        if same in engines:
            return same
        default = next((c.default_engine for c in conns if c.default_engine in engines), "")
        return default or engines[0]

    def available(self, email: str) -> bool:
        if not self.enabled or not email:
            return False
        if self.prefs is not None and not self.prefs.get(email).get("enabled", 1):
            return False
        until = self._dead_until.get(email.lower())
        if until and time.monotonic() < until:
            return False
        return bool(self.connections(email)) and self.pick_engine(email, "") is not None

    def mark_dead(self, email: str, seconds: float = 120.0) -> None:
        self._dead_until[email.lower()] = time.monotonic() + seconds

    async def run(self, email: str, *, system: str, prompt: str, provider: str = "", model: str = "",
                  timeout_s: Optional[float] = None, project_id: str = "", on_chunk: Optional[Callable[[str], Awaitable[None]]] = None,
                  private_file: str = "", quiet: bool = False) -> tuple[str, dict[str, Any]]:
        """그 팀원의 워커로 프롬프트를 보내고 최종 텍스트를 받는다. 실패하면 WorkerError."""
        conns = self.connections(email)
        if private_file:
            conns = [conn for conn in conns if conn.bridge_root]
            if len(conns) > 1:
                raise WorkerError("개인 자료를 읽을 PC의 워커만 연결해 주세요.")
        engine = self.pick_engine(email, provider)
        if private_file and conns and engine not in conns[0].engines:
            engine = conns[0].default_engine or next(iter(conns[0].engines), None)
        if engine and (engine not in ENGINES or (self.prefs and not self.prefs.allowed(email, engine))):
            raise WorkerError("관리자가 이 개인 구독 사용을 제한했습니다.")
        if not conns or not engine:
            raise WorkerError("연결된 워커가 없습니다.")
        conn = min((c for c in conns if engine in c.engines), key=lambda c: c.jobs, default=conns[0])
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        timeout = timeout_s or self.timeout_s
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[job_id] = (fut, conn)
        project_id = project_id or _PROJECT.get()
        conn.jobs += 1
        started = time.monotonic()
        label = ENGINE_SHORT.get(engine, engine)
        stream_task = None
        if on_chunk is not None:
            queue: asyncio.Queue = asyncio.Queue(maxsize=256)
            self._streams[job_id] = queue

            async def stream() -> None:
                while (chunk := await queue.get()) is not None:
                    await on_chunk(chunk)

            stream_task = asyncio.create_task(stream())
        if quiet:
            self._quiet_jobs.add(job_id)
        else:
            self.broadcast({"type": "progress", "project_id": project_id, "source": "worker", "email": email,
                            "message": f"[내 {label} 구독] {email.split('@')[0]} 님 PC 에서 분석 시작"})
        try:
            job = {"type": "job", "job_id": job_id, "engine": engine, "system": system, "prompt": prompt,
                   "model": "", "timeout_s": int(timeout), "mcp_url": self.mcp_url_fn(), "project_id": project_id}
            if quiet or on_chunk is not None or private_file:
                job.update(stream=on_chunk is not None, private_file=private_file, quiet=quiet)
            await conn.send(job)
            text, meta = await asyncio.wait_for(fut, timeout + 15)
            if stream_task is not None:
                async def finish_stream() -> None:
                    await queue.put(None)
                    await stream_task
                try:
                    await asyncio.wait_for(finish_stream(), 20)
                except asyncio.TimeoutError:
                    log.debug("워커 스트림 전송 대기 시간이 지났습니다.")
                except Exception:
                    log.debug("워커 스트림을 마치지 못했습니다.", exc_info=True)
        except asyncio.TimeoutError as exc:
            conn.failed += 1
            try:
                await conn.send({"type": "cancel", "job_id": job_id})
            except Exception:  # noqa: BLE001
                pass
            raise WorkerError(f"워커 응답 시간 초과 ({int(timeout)}초)") from exc
        except WorkerError:
            conn.failed += 1
            raise
        except Exception as exc:  # noqa: BLE001
            conn.failed += 1
            raise WorkerError(f"워커 전송 실패: {exc}") from exc
        finally:
            conn.jobs = max(0, conn.jobs - 1)
            self._pending.pop(job_id, None)
            self._quiet_jobs.discard(job_id)
            self._streams.pop(job_id, None)
            if stream_task is not None and not stream_task.done():
                stream_task.cancel()
                await asyncio.gather(stream_task, return_exceptions=True)
        conn.done += 1
        dur = int((time.monotonic() - started) * 1000)
        if not quiet:
            self.broadcast({"type": "progress", "project_id": project_id, "source": "worker", "email": email,
                            "message": f"[내 {label} 구독] 분석 완료 ({dur / 1000:.0f}초)"})
        usage = {"provider": "worker", "model": f"{engine}-subscription", "input_tokens": 0, "output_tokens": 0,
                 "engine": engine, "duration_ms": meta.get("duration_ms", dur), "via": "worker"}
        return text, usage

    # ------------------------------------------------------------ 워커 → 서버 메시지
    def on_message(self, conn: WorkerConn, msg: dict[str, Any]) -> None:
        conn.last_seen = time.monotonic()
        kind = msg.get("type")
        if kind == "bridge_status":
            files = msg.get("mirrored_ids")
            if conn.bridge_root and isinstance(files, list):
                conn.mirrored_ids = tuple(f for f in files[-12:] if isinstance(f, str) and len(f) <= 40)
            return
        jid = str(msg.get("job_id") or "")
        pending = self._pending.get(jid)
        if not pending or pending[1] is not conn or pending[0].done():
            return
        if kind == "chunk":
            queue = self._streams.get(jid)
            if queue is not None and not queue.full():
                queue.put_nowait(str(msg.get("text") or "")[:12000])
        elif kind == "event" and jid not in self._quiet_jobs:
            text = str(msg.get("text") or "").strip()
            if text:
                self.broadcast({"type": "progress", "project_id": _PROJECT.get() or msg.get("project_id", ""),
                                "source": "worker", "email": conn.email,
                                "message": f"[{ENGINE_SHORT.get(msg.get('engine', ''), '워커')}] {text[:160]}"})
        elif kind == "result":
            text = str(msg.get("text") or "")
            if not text.strip():
                pending[0].set_exception(WorkerError("워커가 빈 결과를 돌려주었습니다."))
            else:
                pending[0].set_result((text, {"duration_ms": msg.get("duration_ms"), "engine": msg.get("engine")}))
        elif kind == "error":
            pending[0].set_exception(WorkerError(str(msg.get("message") or "워커 실행 실패")[:300]))


async def serve_worker_socket(ws: Any, hub: WorkerHub, email: str, *, server_version: str = "") -> None:
    """FastAPI WebSocket 핸들러 본체 (이미 accept 된 ws). 연결이 끊길 때까지 돈다."""
    send_lock = asyncio.Lock()

    async def send(obj: dict[str, Any]) -> None:
        async with send_lock:
            await ws.send_json(obj)

    try:
        hello = await asyncio.wait_for(ws.receive_json(), 20)
    except Exception:  # noqa: BLE001
        await ws.close(code=1002)
        return
    if not isinstance(hello, dict) or hello.get("type") != "hello":
        await ws.close(code=1002)
        return
    engines = [e for e in (hello.get("engines") or []) if e in ENGINES]
    conn = WorkerConn(email=email.lower(), send=send, engines=engines,
                      default_engine=hello.get("default_engine") if hello.get("default_engine") in engines else "",
                      hostname=str(hello.get("hostname") or "")[:60], version=str(hello.get("version") or "")[:20],
                      bridge_root=str(hello.get("bridge_root") or "")[:240])
    await send({"type": "welcome", "email": conn.email, "server_version": server_version,
                "preferred_engine": (hub.prefs.get(email).get("preferred_engine") if hub.prefs else "") or ""})
    hub.register(conn)

    async def pinger() -> None:
        while True:
            await asyncio.sleep(PING_INTERVAL_S)
            await send({"type": "ping", "t": now_iso()})

    ping_task = asyncio.create_task(pinger())
    try:
        while True:
            msg = await ws.receive_json()
            if isinstance(msg, dict):
                if msg.get("type") == "hello":  # 엔진 목록 갱신 (CLI 새로 설치 등)
                    conn.engines = [e for e in (msg.get("engines") or []) if e in ENGINES]
                hub.on_message(conn, msg)
    except Exception:  # noqa: BLE001  WebSocketDisconnect 포함
        pass
    finally:
        ping_task.cancel()
        hub.unregister(conn)
