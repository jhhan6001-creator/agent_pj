"""eztem-worker — 팀원 PC 용 초경량 개인 구독 워커 (이지템 선행연구팀 AX v0.85).

내 PC 에 로그인된 Claude Code / Codex / Gemini CLI(월정액 구독)로 팀 AX 의 분석 작업을 대신 실행합니다.
→ 내가 Slack · 대시보드에서 요청한 작업은 추가 API 비용 0원으로 처리됩니다.

    python eztem_worker.py --server wss://mcp.ziaco.dev/ws/worker --token <개인토큰>
    python eztem_worker.py --check            # 이 PC 에서 쓸 수 있는 CLI 확인
    python eztem_worker.py --test claude      # 서버 없이 CLI 한 번 호출해 보기

- 서버와는 아웃바운드 WebSocket 하나만 씁니다 (사내 방화벽·공유기 설정 불필요). 끊기면 자동 재연결.
- 토큰은 대시보드 [내 AI 연결] 에서 발급합니다. --token 대신 같은 폴더의 .env 에 EZTEM_TOKEN=... / EZTEM_SERVER=... 를 넣어도 됩니다.
- 필요한 패키지: pip install websockets
"""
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

if __package__:
    from .adapters import AdapterError, detect_engines, get_adapter
else:
    from adapters import AdapterError, detect_engines, get_adapter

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
        self.engines = detect_engines()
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
        self.engines = detect_engines()
        default = self.default_engine if self.default_engine in self.engines else (self.engines[0] if self.engines else "")
        return {"type": "hello", "engines": self.engines, "default_engine": default, "version": VERSION,
                "hostname": platform.node(), "os": platform.system(),
                "bridge_root": str(self.bridge.root) if self.bridge else ""}

    async def run_job(self, job: dict[str, Any]) -> None:
        jid = job.get("job_id", "")
        engine = job.get("engine") or self.default_engine or (self.engines[0] if self.engines else "")
        started = time.monotonic()
        async with self._sem:
            log.info("작업 시작 %s (%s)", jid, engine)

            async def on_event(text: str) -> None:
                await self.send({"type": "event", "job_id": jid, "engine": engine, "text": text,
                                 "project_id": job.get("project_id", "")})
            try:
                adapter = get_adapter(engine, job.get("model") or "")
                prompt = job.get("prompt", "")
                private_file = job.get("private_file", "")
                if private_file:
                    if self.bridge is None:
                        raise AdapterError("이 PC의 폴더 브릿지가 꺼져 있습니다.")
                    context = await asyncio.to_thread(self.bridge.read_private, private_file)
                    prompt += f"\n\n<private_reference>\n{context}\n</private_reference>"
                async def on_chunk(text: str) -> None:
                    await self.send({"type": "chunk", "job_id": jid, "engine": engine, "text": text})

                with tempfile.TemporaryDirectory(prefix="eztem_job_") as workdir:
                    text = await adapter.run(
                        prompt, system=job.get("system", ""), workdir=workdir,
                        timeout_s=min(float(job.get("timeout_s") or self.timeout_s), self.timeout_s),
                        on_event=None if job.get("quiet") else on_event,
                        on_chunk=on_chunk if job.get("stream") else None,
                        inference_only=bool(job.get("quiet") or job.get("stream") or private_file),
                    )
                if private_file:
                    normalized = re.sub(r"\s+", " ", context)
                    answer = re.sub(r"\s+", " ", text)
                    if any(normalized[i:i + 90] in answer for i in range(0, len(normalized) - 89, 30)):
                        await self.send({"type": "error", "job_id": jid,
                                         "message": "개인 문서 원문이 응답에 포함되어 공유용 분석을 중단했습니다."})
                        return
                await self.send({"type": "result", "job_id": jid, "engine": engine, "text": text,
                                 "duration_ms": int((time.monotonic() - started) * 1000)})
                log.info("작업 완료 %s (%.0f초, %d자)", jid, time.monotonic() - started, len(text))
            except asyncio.CancelledError:
                await self.send({"type": "error", "job_id": jid, "message": "작업이 취소되었습니다."})
                raise
            except AdapterError as exc:
                message = "개인 워커 모델 실행에 실패했습니다." if job.get("quiet") else str(exc)
                log.warning("작업 실패 %s: %s", jid, message)
                await self.send({"type": "error", "job_id": jid, "message": message})
            except (ValueError, OSError) as exc:
                message = str(exc) if isinstance(exc, ValueError) else "지정한 로컬 파일을 읽을 수 없습니다."
                await self.send({"type": "error", "job_id": jid, "message": message})
            except Exception:  # noqa: BLE001
                log.warning("워커 작업 실패 %s", jid)
                await self.send({"type": "error", "job_id": jid, "message": "워커 실행에 실패했습니다."})
            finally:
                self._tasks.pop(jid, None)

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
            jid = msg.get("job_id", "")
            self._tasks[jid] = asyncio.create_task(self.run_job(msg))
        elif kind == "cancel":
            t = self._tasks.get(msg.get("job_id", ""))
            if t:
                t.cancel()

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


async def self_test(engine: str) -> int:
    adapter = get_adapter(engine)
    if not adapter.available:
        print(f"[실패] {engine} CLI 를 찾지 못했습니다.")
        return 1

    async def show(t: str) -> None:
        print(f"  · {t}")
    try:
        text = await adapter.run("연결 테스트입니다. 'OK' 두 글자만 답하세요.", on_event=show, timeout_s=180)
    except AdapterError as exc:
        print(f"[실패] {exc}")
        return 1
    print(f"[성공] {engine} 응답: {text[:200]}")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    load_dotenv(HERE / ".env")
    ap = argparse.ArgumentParser(description="eztem-worker: 내 PC 의 구독 CLI 로 팀 AX 작업 실행")
    ap.add_argument("--server", default=os.getenv("EZTEM_SERVER", ""), help="wss://mcp.ziaco.dev/ws/worker")
    ap.add_argument("--token", default=os.getenv("EZTEM_TOKEN", ""), help="대시보드 [내 AI 연결] 에서 발급한 개인 토큰")
    ap.add_argument("--engine", default=os.getenv("EZTEM_ENGINE", ""), choices=["", "claude", "codex", "gemini"],
                    help="기본 엔진 (대시보드에서 고른 값이 우선)")
    ap.add_argument("--max-jobs", type=int, default=int(os.getenv("EZTEM_MAX_JOBS", "1")), help="동시에 실행할 작업 수")
    ap.add_argument("--timeout", type=float, default=float(os.getenv("EZTEM_TIMEOUT", "600")), help="작업 1건 최대 초")
    ap.add_argument("--work-root", default=os.getenv("EZTEM_WORK_ROOT", ""))
    ap.add_argument("--mirror-max-mb", type=int, default=int(os.getenv("EZTEM_MIRROR_MAX_MB", "50")))
    ap.add_argument("--no-folder-bridge", action="store_true")
    ap.add_argument("--check", action="store_true", help="쓸 수 있는 CLI 만 확인하고 끝")
    ap.add_argument("--test", choices=["claude", "codex", "gemini"], help="서버 없이 CLI 한 번 호출")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    if args.check:
        engines = detect_engines()
        for e in ("claude", "codex", "gemini"):
            a = get_adapter(e)
            print(f"  {'✔' if a.available else '✘'} {e:7s} {a.binary_path or '(설치 안 됨)'}")
        print("쓸 수 있는 엔진:", ", ".join(engines) or "없음 — Claude Code / Codex / Gemini CLI 중 하나를 설치·로그인하세요.")
        return 0 if engines else 1
    if args.test:
        return asyncio.run(self_test(args.test))
    if not args.server or not args.token:
        ap.error("--server 와 --token 이 필요합니다 (대시보드 [내 AI 연결] 의 1줄 명령을 복사하세요).")
    try:
        import websockets  # noqa: F401
    except ImportError:
        print("websockets 패키지가 없습니다. 먼저 실행하세요:  python -m pip install websockets")
        return 1
    bridge = None
    if not args.no_folder_bridge:
        if __package__:
            from .folder_bridge import DEFAULT_ROOT, FolderBridge
        else:
            from folder_bridge import DEFAULT_ROOT, FolderBridge

        bridge = FolderBridge(Path(args.work_root) if args.work_root else DEFAULT_ROOT, args.server, args.token.strip(),
                              max_mb=max(1, args.mirror_max_mb))
        bridge.setup()
    worker = Worker(args.server, args.token.strip(), engine=args.engine, max_jobs=args.max_jobs,
                    timeout_s=args.timeout, bridge=bridge)

    async def run() -> None:
        async with asyncio.TaskGroup() as jobs:
            jobs.create_task(worker.run_forever())
            if bridge:
                jobs.create_task(bridge.run())
    if not worker.engines:
        log.warning("이 PC 에서 claude / codex / gemini CLI 를 찾지 못했습니다. 연결은 하지만 작업은 서버가 다른 경로로 처리합니다.")
    log.info("eztem-worker %s 시작 · 엔진: %s · 서버: %s", VERSION, ", ".join(worker.engines) or "없음", args.server)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        log.info("종료합니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
