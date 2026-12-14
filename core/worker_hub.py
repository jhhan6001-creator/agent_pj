"""Folder bridge presence and per-user subscription policies. No model jobs."""
from __future__ import annotations

import asyncio
import contextvars
import logging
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

ENGINES = ("codex",)
ENGINE_LABELS = {"codex": "GPT (Codex · ChatGPT 구독)"}
ENGINE_SHORT = {"codex": "GPT (Codex)"}
PING_INTERVAL_S = 25.0  # Cloudflare 유휴 연결 끊김(100초) 방지

# 지금 실행 중인 과제 (대시보드 'AI 분석 작업 현황' 라이브 로그에 붙일 project_id)
_PROJECT: contextvars.ContextVar[str] = contextvars.ContextVar("rdax_worker_project", default="")


def set_current_project(project_id: str) -> None:
    _PROJECT.set(project_id or "")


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

        self._conn.execute("CREATE TABLE IF NOT EXISTS connect_route(email TEXT PRIMARY KEY, device TEXT NOT NULL)")

    def selected_pc(self, email: str) -> str:
        with self._lock:
            row = self._conn.execute("SELECT device FROM connect_route WHERE email=?", (email.strip().lower(),)).fetchone()
            return row[0] if row else ""

    def allowed(self, email: str, engine: str) -> bool:
        with self._lock:
            return engine in (*ENGINES, "claude") and not self._conn.execute(
                "SELECT 1 FROM subscription_blocks WHERE email=? AND engine=?",
                (email.strip().lower(), engine)).fetchone()

    def set_allowed(self, email: str, engine: str, allowed: bool) -> None:
        with self._lock, self._conn:
            sql = ("DELETE FROM subscription_blocks WHERE email=? AND engine=?" if allowed else
                   "INSERT OR IGNORE INTO subscription_blocks VALUES(?,?)")
            self._conn.execute(sql, (email.strip().lower(), engine))

    def close(self) -> None:
        self._conn.close()

    def get(self, email: str) -> dict[str, Any]:
        with self._lock:
            r = self._conn.execute("SELECT * FROM worker_prefs WHERE user_email = ?", ((email or "").lower(),)).fetchone()
        if r and r["preferred_engine"] not in ENGINES:
            return {**dict(r), "preferred_engine": ""}
        return dict(r) if r else {"user_email": (email or "").lower(), "preferred_engine": "", "enabled": 1, "updated_at": ""}

    @retry_locked
    def put(self, email: str, *, preferred_engine: Optional[str] = None, enabled: Optional[bool] = None) -> dict[str, Any]:
        cur = self.get(email)
        eng = cur["preferred_engine"] if preferred_engine is None else (preferred_engine or "")
        if eng and eng not in ENGINES:
            if eng in ("claude", "anthropic"):
                raise ValueError("「내 AI 연결」은 GPT(Codex) 만 지원합니다. Claude 는 선택할 수 없습니다.")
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
        conn.engines, conn.default_engine = [], ""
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
    def pick_engine(self, email: str, provider: str) -> None:
        return None

    def available(self, email: str) -> bool:
        return False

    def mark_dead(self, email: str, seconds: float = 120.0) -> None:
        self._dead_until[email.lower()] = time.monotonic() + seconds

    async def run(self, email: str, *, system: str, prompt: str, provider: str = "", model: str = "",
                  timeout_s: Optional[float] = None, project_id: str = "", on_chunk: Optional[Callable[[str], Awaitable[None]]] = None,
                  private_file: str = "", quiet: bool = False) -> tuple[str, dict[str, Any]]:
        raise WorkerError("폴더 브리지는 모델을 실행하지 않습니다. Connect를 사용하세요.")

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
    engines: list[str] = []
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
                    conn.engines = []
                hub.on_message(conn, msg)
    except Exception:  # noqa: BLE001  WebSocketDisconnect 포함
        pass
    finally:
        ping_task.cancel()
        hub.unregister(conn)
