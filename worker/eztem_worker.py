"""eztem-worker 1.7 folder bridge. No provider credentials or model execution."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import platform
import random
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
if not __package__ and str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

VERSION = "0.9.0"
log = logging.getLogger("eztem-worker")


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class Worker:
    def __init__(self, server: str, token: str, *, engine: str = "", max_jobs: int = 1, timeout_s: float = 600,
                 bridge: Any = None):
        self.server = server
        self.token = token
        self.default_engine = engine
        self.max_jobs = max(1, max_jobs)
        self.timeout_s = timeout_s
        self.bridge = bridge
        self.engines = []
        self._sem = asyncio.Semaphore(self.max_jobs)
        self._tasks: dict[str, asyncio.Task] = {}
        self._ws: Any = None
        self._send_lock = asyncio.Lock()

    async def send(self, obj: dict[str, Any]) -> None:
        if self._ws is None:
            return
        async with self._send_lock:
            await self._ws.send(json.dumps(obj, ensure_ascii=False))

    def hello(self) -> dict[str, Any]:
        self.engines = []
        default = self.default_engine if self.default_engine in self.engines else (self.engines[0] if self.engines else "")
        return {"type": "hello", "engines": self.engines, "default_engine": default, "version": VERSION,
                "hostname": platform.node(), "os": platform.system(),
                "bridge_root": str(self.bridge.root) if self.bridge else ""}

    async def handle(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "welcome":
            pref = msg.get("preferred_engine") or ""
            log.info("서버 연결됨: %s (서버 %s)%s", msg.get("email"), msg.get("server_version"),
                     f" · 기본 엔진 {pref}" if pref else "")
            if self.bridge:
                self.bridge.refresh.set()
        elif kind == "file_sync_available" and self.bridge:
            self.bridge.refresh.set()
        elif kind == "ping":
            await self.send({"type": "pong"})
            if self.bridge:
                await self.send({"type": "bridge_status", "mirrored_ids": list(self.bridge.recent_mirror)})
        elif kind == "job":
            await self.send({"type": "error", "job_id": msg.get("job_id"), "message": "폴더 전용 워커입니다."})

    async def connect_once(self) -> None:
        import websockets

        headers = {"Authorization": f"Bearer {self.token}", "User-Agent": f"eztem-worker/{VERSION}"}
        async with websockets.connect(
            self.server, additional_headers=headers, max_size=32 * 1024 * 1024,
            ping_interval=20, ping_timeout=30, open_timeout=20,
        ) as ws:
            self._ws = ws
            try:
                await self.send(self.hello())
                async for raw in ws:
                    try:
                        msg = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(msg, dict):
                        await self.handle(msg)
            finally:
                self._ws = None
                tasks = list(self._tasks.values())
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                self._tasks.clear()

    async def run_forever(self) -> None:
        delay = 2.0
        while True:
            started = time.monotonic()
            try:
                await self.connect_once()
                log.warning("서버 연결이 닫혔습니다.")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                text = str(exc)
                if "1008" in text or "403" in text or "401" in text:
                    log.error("토큰이 거부되었습니다. 대시보드 [내 AI 연결] 에서 새 토큰을 발급해 --token 으로 넣으세요. (%s)", text[:120])
                else:
                    log.warning("서버 연결 실패: %s", text[:200])
            finally:
                self._ws = None
            if time.monotonic() - started > 60:
                delay = 2.0
            wait = delay + random.uniform(0, 1)
            log.info("%.0f초 후 다시 연결합니다…", wait)
            await asyncio.sleep(wait)
            delay = min(delay * 2, 60)


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    load_dotenv(HERE / ".env")
    ap = argparse.ArgumentParser(description="eztem-worker: 개인 폴더 브리지")
    ap.add_argument("--server", default=os.getenv("EZTEM_SERVER", ""), help="wss://mcp.ziaco.dev/ws/worker")
    ap.add_argument("--token", default=os.getenv("EZTEM_TOKEN", ""), help="대시보드 [내 AI 연결] 에서 발급한 개인 토큰")
    ap.add_argument("--work-root", default=os.getenv("EZTEM_WORK_ROOT", ""))
    ap.add_argument("--mirror-max-mb", type=int, default=int(os.getenv("EZTEM_MIRROR_MAX_MB", "50")))
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    if not args.server or not args.token:
        ap.error("--server 와 --token 이 필요합니다 (대시보드 [내 AI 연결] 의 1줄 명령을 복사하세요).")
    try:
        import websockets  # noqa: F401
    except ImportError:
        print("websockets 패키지가 없습니다. 먼저 실행하세요:  python -m pip install websockets")
        return 1
    bridge = None
    if args.server:
        if __package__:
            from .folder_bridge import DEFAULT_ROOT, FolderBridge
        else:
            from folder_bridge import DEFAULT_ROOT, FolderBridge

        bridge = FolderBridge(Path(args.work_root) if args.work_root else DEFAULT_ROOT, args.server, args.token.strip(),
                              max_mb=max(1, args.mirror_max_mb))
        bridge.setup()
    worker = Worker(args.server, args.token.strip(), bridge=bridge)

    async def run() -> None:
        async with asyncio.TaskGroup() as jobs:
            jobs.create_task(worker.run_forever())
            if bridge:
                jobs.create_task(bridge.run())
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        log.info("종료합니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
