"""rd-ax-core 24시간 감시·자동 복구기 (명세서 v0.5 4.1).

    python scripts/supervisor.py            # MCP 게이트웨이 + 본체(run.py --mode all) 를 띄우고 계속 감시
    python scripts/supervisor.py --mock     # API 키 없이 (모의 LLM) 동작 확인
    python scripts/supervisor.py --status   # 실행 중인 supervisor 상태와 /health 응답 보기
    python scripts/supervisor.py --stop     # 실행 중인 supervisor 와 하위 프로세스를 모두 정상 종료

동작 규칙
  1. mcp_gateway(scripts/start_mcp_servers.py)를 먼저 켜고, 3초(포트가 열릴 때까지 최대 90초) 뒤 core_engine 을 켠다.
  2. 10초마다 두 프로세스의 생존 여부와 헬스체크를 본다.
     - core_engine : GET http://127.0.0.1:8000/health (타임아웃 5초)
     - mcp_gateway : 8001~8008 포트가 모두 열려 있는지 (v0.61)
  3. 프로세스가 죽었거나 헬스체크가 3회 연속 실패하면 프로세스 트리를 정리하고 5초 뒤 다시 켠다.
     (계속 바로 죽으면 대기 시간을 5초 → 10초 → … 최대 5분으로 늘린다)
  4. PowerPoint COM 렌더링이 5분 넘게 멈춘 경우(우리가 띄운 PowerPoint 만) 또는 POWERPNT.EXE 가
     5분 넘게 '응답 없음'이면 그 프로세스만 정리한다.
  5. 모든 기록은 logs/supervisor.log (10MB × 5개 회전). 하위 프로세스 출력은 logs/core_engine.log, logs/mcp_gateway.log.

작업 스케줄러(scripts/register_task_scheduler.ps1)가 로그온 때 scripts/start_rd_ax_24h.bat 으로 이 파일을 실행한다.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IS_WINDOWS = sys.platform == "win32"
LOG_DIR = ROOT / "logs"
LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_BACKUPS = 5
PPT_HANG_S = 300

log = logging.getLogger("rdax.supervisor")


# ------------------------------------------------------------------ 로그
def _rotating(path: Path) -> RotatingFileHandler:
    path.parent.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(path, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    return h


def setup_logging(log_dir: Path, console: bool = True) -> None:
    log.setLevel(logging.INFO)
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    log.addHandler(_rotating(log_dir / "supervisor.log"))
    if console:
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        log.addHandler(sh)
    log.propagate = False


# ------------------------------------------------------------------ 프로세스 유틸
def kill_tree(proc: subprocess.Popen, timeout: float = 10) -> None:
    """프로세스와 그 자식들(MCP 서버 9개 등)을 모두 종료."""
    if proc.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=30)
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                proc.terminate()
        proc.wait(timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        try:
            if not IS_WINDOWS:
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if IS_WINDOWS:  # Windows 에서 os.kill(pid, 0) 은 프로세스를 종료시키므로 쓰면 안 된다
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                 capture_output=True, text=True, timeout=15).stdout
        except (OSError, subprocess.TimeoutExpired):
            return True
        return f'"{pid}"' in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def http_ok(url: str, timeout: float = 5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 (로컬 주소 고정)
            return 200 <= r.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


# ------------------------------------------------------------------ 관리 대상 프로세스
@dataclass
class ManagedProcess:
    name: str
    cmd: list[str]
    health: Optional[Callable[[], bool]] = None
    env: Optional[dict[str, str]] = None
    cwd: Path = ROOT
    startup_grace_s: float = 90          # 시작 직후 헬스체크 실패는 이 시간 동안 세지 않는다
    log_dir: Path = LOG_DIR

    proc: Optional[subprocess.Popen] = None
    started_at: float = 0.0
    fails: int = 0
    restarts: int = 0
    quick_crashes: int = 0
    next_start_at: Optional[float] = None
    last_health: Optional[bool] = None
    healthy_once: bool = False           # 한 번이라도 정상 응답했으면 기동 유예 없이 바로 실패를 센다
    last_exit: Optional[int] = None
    _reader: Optional[threading.Thread] = field(default=None, repr=False)
    _logger: Optional[logging.Logger] = field(default=None, repr=False)

    def _out_logger(self) -> logging.Logger:
        if self._logger is None:
            lg = logging.getLogger(f"rdax.supervisor.child.{self.name}.{id(self)}")
            lg.setLevel(logging.INFO)
            lg.propagate = False
            h = _rotating(self.log_dir / f"{self.name}.log")
            h.setFormatter(logging.Formatter("%(message)s"))
            lg.addHandler(h)
            self._logger = lg
        return self._logger

    def close_logs(self) -> None:
        if self._logger is not None:
            for h in list(self._logger.handlers):
                self._logger.removeHandler(h)
                h.close()
            self._logger = None

    def _pump(self, stream: Any, out: logging.Logger) -> None:
        for raw in iter(stream.readline, b""):
            out.info(raw.decode("utf-8", errors="replace").rstrip())
        stream.close()

    def start(self) -> None:
        kwargs: dict[str, Any] = {}
        if IS_WINDOWS:
            # 콘솔 Ctrl+C 가 하위 프로세스에 직접 가지 않도록 별도 그룹 (종료는 supervisor 가 정리)
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kwargs["start_new_session"] = True
        out = self._out_logger()
        out.info("===== %s 시작 (%s) =====", self.name, time.strftime("%Y-%m-%d %H:%M:%S"))
        self.proc = subprocess.Popen(self.cmd, cwd=str(self.cwd), env=self.env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kwargs)
        self._reader = threading.Thread(target=self._pump, args=(self.proc.stdout, out), daemon=True)
        self._reader.start()
        self.started_at = time.time()
        self.fails = 0
        self.next_start_at = None
        self.last_health = None
        self.healthy_once = False
        log.info("▶ %s 시작 (PID %d)", self.name, self.proc.pid)

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        if self.proc is not None:
            kill_tree(self.proc)
            self.last_exit = self.proc.returncode
            if self._reader is not None:
                self._reader.join(timeout=5)

    def status(self) -> dict[str, Any]:
        return {"name": self.name, "pid": self.proc.pid if self.alive() else None, "alive": self.alive(),
                "started_at": self.started_at, "restarts": self.restarts, "health_fails": self.fails,
                "last_health": self.last_health, "last_exit": self.last_exit,
                "next_start_at": self.next_start_at}


# ------------------------------------------------------------------ PowerPoint 좀비 정리 (Windows)
def _powerpoint_processes() -> list[dict[str, str]]:
    """[{pid, status}] — status 는 Running / Not Responding / Unknown."""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq POWERPNT.EXE", "/V", "/FO", "CSV", "/NH"],
                             capture_output=True, timeout=20).stdout.decode("mbcs" if IS_WINDOWS else "utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return []
    import csv

    procs = []
    for row in csv.reader(out.splitlines()):
        if len(row) >= 6 and row[0].upper() == "POWERPNT.EXE":
            procs.append({"pid": row[1], "status": row[5]})
    return procs


def _not_responding(status: str) -> bool:
    s = status.lower().replace(" ", "")
    return "notresponding" in s or "응답없음" in s


class PowerPointJanitor:
    def __init__(self, data_dir: Path, hang_s: float = PPT_HANG_S,
                 lister: Callable[[], list[dict[str, str]]] = _powerpoint_processes,
                 killer: Optional[Callable[[str], None]] = None,
                 alive: Callable[[int], bool] = pid_alive) -> None:
        self.data_dir = data_dir
        self.hang_s = hang_s
        self.lister = lister
        self.killer = killer or self._kill
        self.alive = alive
        self._hung_since: dict[str, float] = {}

    @staticmethod
    def _kill(pid: str) -> None:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=30)

    def check(self, now: Optional[float] = None) -> list[str]:
        """정리한 POWERPNT.EXE PID 목록."""
        from core.ppt_watch import stale_markers

        now = time.time() if now is None else now
        killed: list[str] = []
        procs = self.lister()
        # (1) 렌더링이 5분 넘게 끝나지 않았는데, 우리가 띄운 PowerPoint 인 경우 → 모두 정리
        stale = stale_markers(self.data_dir, self.hang_s, now)
        ours = [m for m in stale if m.get("was_running") is not True]
        if ours and procs:
            for p in procs:
                log.warning("🧹 PowerPoint 렌더링이 %d분 넘게 멈춤 → POWERPNT.EXE(PID %s) 정리",
                            int(self.hang_s // 60), p["pid"])
                self.killer(p["pid"])
                killed.append(p["pid"])
        for m in stale:  # 정리했거나, 렌더링 프로세스가 이미 죽은 표시는 지운다
            if m in ours and (killed or not procs) or not self.alive(int(m.get("pid", 0))):
                try:
                    Path(m["path"]).unlink()
                except OSError:
                    pass
        # (2) '응답 없음' 상태가 5분 넘게 계속되는 POWERPNT.EXE
        seen = set()
        for p in procs:
            if p["pid"] in killed:
                continue
            if _not_responding(p["status"]):
                seen.add(p["pid"])
                since = self._hung_since.setdefault(p["pid"], now)
                if now - since >= self.hang_s:
                    log.warning("🧹 POWERPNT.EXE(PID %s) 가 %d분 넘게 응답 없음 → 정리", p["pid"], int(self.hang_s // 60))
                    self.killer(p["pid"])
                    killed.append(p["pid"])
                    seen.discard(p["pid"])
        self._hung_since = {k: v for k, v in self._hung_since.items() if k in seen}
        return killed


# ------------------------------------------------------------------ supervisor
class Supervisor:
    def __init__(self, procs: list[ManagedProcess], *, interval_s: float = 10, fail_threshold: int = 3,
                 restart_delay_s: float = 5, max_backoff_s: float = 300, first_delay_s: float = 3,
                 wait_ready: Optional[Callable[[], bool]] = None, ready_timeout_s: float = 90,
                 janitor: Optional[PowerPointJanitor] = None, log_dir: Path = LOG_DIR) -> None:
        self.procs = procs
        self.interval_s = interval_s
        self.fail_threshold = fail_threshold
        self.restart_delay_s = restart_delay_s
        self.max_backoff_s = max_backoff_s
        self.first_delay_s = first_delay_s
        self.wait_ready = wait_ready
        self.ready_timeout_s = ready_timeout_s
        self.janitor = janitor
        self.log_dir = log_dir
        self.stop_file = log_dir / "supervisor.stop"
        self.status_file = log_dir / "supervisor_status.json"
        self._stopping = False

    # 1. 순서대로 기동: 게이트웨이 → (3초 + 포트 준비) → 본체
    def start_all(self) -> None:
        for i, p in enumerate(self.procs):
            if i > 0:
                time.sleep(self.first_delay_s)
                if i == 1 and self.wait_ready is not None:
                    deadline = time.time() + self.ready_timeout_s
                    while not self.wait_ready() and time.time() < deadline and self.procs[0].alive():
                        time.sleep(0.5)
                    if not self.wait_ready():
                        log.warning("⚠️ MCP 게이트웨이 포트가 아직 다 열리지 않았지만 본체를 시작합니다.")
            p.start()

    def _schedule_restart(self, p: ManagedProcess, reason: str, now: float) -> None:
        ran = now - p.started_at if p.started_at else 0
        p.quick_crashes = p.quick_crashes + 1 if ran < 60 else 0
        delay = min(self.restart_delay_s * (2 ** max(0, p.quick_crashes - 1)), self.max_backoff_s)
        p.next_start_at = now + delay
        log.warning("⚠️ %s %s → %.0f초 뒤 재시작%s", p.name, reason, delay,
                    f" (연속 {p.quick_crashes}번 바로 종료됨)" if p.quick_crashes > 1 else "")

    def tick(self, now: Optional[float] = None) -> None:
        """한 번 점검 (테스트에서 직접 호출)."""
        now = time.time() if now is None else now
        for p in self.procs:
            if p.next_start_at is not None:
                if now >= p.next_start_at:
                    p.restarts += 1
                    log.info("🔄 %s 재시작 (%d번째)", p.name, p.restarts)
                    p.start()
                continue
            if p.proc is None:
                continue
            if not p.alive():
                p.last_exit = p.proc.returncode
                self._schedule_restart(p, f"종료됨 (종료 코드 {p.last_exit})", now)
                continue
            if p.health is None:
                continue
            ok = p.health()
            p.last_health = ok
            if ok:
                p.healthy_once = True
                if p.fails:
                    log.info("✅ %s 헬스체크 회복", p.name)
                p.fails = 0
                if now - p.started_at > 60:
                    p.quick_crashes = 0
                continue
            if not p.healthy_once and now - p.started_at < p.startup_grace_s:
                continue  # 아직 기동 중
            p.fails += 1
            log.warning("⚠️ %s 헬스체크 실패 %d/%d", p.name, p.fails, self.fail_threshold)
            if p.fails >= self.fail_threshold:
                log.error("❌ %s 헬스체크 %d회 연속 실패 → 강제 종료", p.name, p.fails)
                p.stop()
                self._schedule_restart(p, "응답 없음", now)
        if self.janitor is not None:
            try:
                self.janitor.check(now)
            except Exception:  # noqa: BLE001
                log.exception("PowerPoint 정리 중 오류")
        self.write_status()

    def write_status(self) -> None:
        try:
            self.status_file.write_text(json.dumps({"pid": os.getpid(), "updated_at": time.time(),
                                                    "processes": [p.status() for p in self.procs]},
                                                   ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def stop_all(self) -> None:
        for p in reversed(self.procs):  # 본체 먼저, 게이트웨이 나중
            if p.alive():
                log.info("■ %s 종료", p.name)
            p.stop()
            p.close_logs()
        self.write_status()

    def request_stop(self, *_: Any) -> None:
        self._stopping = True

    def run(self, max_seconds: Optional[float] = None) -> int:
        try:
            self.stop_file.unlink()
        except OSError:
            pass
        end = time.time() + max_seconds if max_seconds else None
        log.info("=== rd-ax-core supervisor 시작 (PID %d, 점검 주기 %.0f초) ===", os.getpid(), self.interval_s)
        try:
            self.start_all()
            next_check = time.time() + self.interval_s
            while not self._stopping:
                if self.stop_file.exists():
                    log.info("정지 요청(--stop)을 받았습니다.")
                    break
                if end is not None and time.time() >= end:
                    break
                now = time.time()
                due = [p.next_start_at for p in self.procs if p.next_start_at is not None]
                if now >= next_check or any(now >= d for d in due):
                    self.tick(now)
                    if now >= next_check:
                        next_check = now + self.interval_s
                time.sleep(0.2)
        except KeyboardInterrupt:
            log.info("Ctrl+C — 종료합니다.")
        finally:
            self.stop_all()
            try:
                self.stop_file.unlink()
            except OSError:
                pass
            log.info("=== supervisor 종료 ===")
        return 0


# ------------------------------------------------------------------ 단일 실행 잠금
class SingleInstance:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._fh: Any = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a+", encoding="utf-8")
        try:
            if IS_WINDOWS:
                import msvcrt

                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._fh.close()
            self._fh = None
            return False
        return True

    def release(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            finally:
                self._fh = None


# ------------------------------------------------------------------ 진입점
def build(args: argparse.Namespace) -> Supervisor:
    from core.config import load_settings
    from core.mcp_client import SERVERS, port_open, server_port

    settings = load_settings(args.env, mock=True if args.mock else None)
    settings.ensure_dirs()
    py = sys.executable
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    mock = ["--mock"] if args.mock else []
    env_arg = ["--env", args.env] if args.env else []
    ports = [server_port(settings, n) for n in SERVERS]

    def mcp_ready() -> bool:
        return all(port_open(settings.mcp_host, p, 0.5) for p in ports)

    procs: list[ManagedProcess] = []
    core_env = dict(env)
    if not args.no_mcp:
        procs.append(ManagedProcess("mcp_gateway", [py, str(ROOT / "scripts" / "start_mcp_servers.py"), *mock, *env_arg],
                                    health=mcp_ready, env=env, startup_grace_s=90))
        # 게이트웨이가 잠깐 꺼져 있어도 본체가 stdio MCP 를 따로 띄워 Qdrant 잠금이 충돌하지 않도록 HTTP 고정
        core_env["MCP_TRANSPORT"] = "http"
    health_url = f"http://127.0.0.1:{settings.dashboard_port}/health"
    procs.append(ManagedProcess("core_engine", [py, str(ROOT / "run.py"), "--mode", args.mode, *mock, *env_arg],
                                health=lambda: http_ok(health_url, args.health_timeout), env=core_env,
                                startup_grace_s=args.startup_grace))
    janitor = PowerPointJanitor(settings.data_dir) if IS_WINDOWS and not args.no_ppt_janitor else None
    return Supervisor(procs, interval_s=args.interval, fail_threshold=args.fail_threshold,
                      restart_delay_s=args.restart_delay, wait_ready=mcp_ready if not args.no_mcp else None,
                      janitor=janitor)


def show_status(args: argparse.Namespace) -> int:
    from core.config import load_settings

    settings = load_settings(args.env)
    status_file = LOG_DIR / "supervisor_status.json"
    if status_file.exists():
        data = json.loads(status_file.read_text(encoding="utf-8"))
        age = time.time() - data.get("updated_at", 0)
        print(f"supervisor PID {data.get('pid')} — 마지막 점검 {age:.0f}초 전" + ("  (⚠️ 멈췄거나 꺼진 것 같습니다)" if age > 60 else ""))
        for p in data.get("processes", []):
            mark = "✅" if p.get("alive") else "❌"
            print(f"  {mark} {p['name']:<12} PID {p.get('pid')}  재시작 {p.get('restarts')}회  헬스 {p.get('last_health')}")
    else:
        print("supervisor 상태 파일이 없습니다 (한 번도 실행되지 않음).")
    url = f"http://127.0.0.1:{settings.dashboard_port}/health"
    try:
        with urllib.request.urlopen(url, timeout=5) as r:  # noqa: S310
            print(f"\n{url}\n{json.dumps(json.loads(r.read()), ensure_ascii=False, indent=2)}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"\n{url} 응답 없음: {exc}")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="rd-ax-core 24시간 감시·자동 복구기 (v0.5)")
    p.add_argument("--mock", action="store_true", help="모의 LLM 으로 실행 (API 키 불필요)")
    p.add_argument("--env", default=None, help=".env 파일 경로")
    p.add_argument("--mode", default="all", choices=["all", "api"], help="본체 실행 모드 (기본 all)")
    p.add_argument("--no-mcp", action="store_true", help="MCP 게이트웨이를 띄우지 않음")
    p.add_argument("--no-ppt-janitor", action="store_true", help="PowerPoint 멈춤 정리 끄기")
    p.add_argument("--interval", type=float, default=10, help="점검 주기(초)")
    p.add_argument("--health-timeout", type=float, default=5, help="헬스체크 타임아웃(초)")
    p.add_argument("--fail-threshold", type=int, default=3, help="연속 헬스체크 실패 허용 횟수")
    p.add_argument("--restart-delay", type=float, default=5, help="재시작 대기(초)")
    p.add_argument("--startup-grace", type=float, default=120, help="본체 기동 유예(초)")
    p.add_argument("--status", action="store_true", help="상태만 보고 종료")
    p.add_argument("--stop", action="store_true", help="실행 중인 supervisor 에 정지 요청")
    args = p.parse_args(argv)

    if args.status:
        return show_status(args)
    if args.stop:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        (LOG_DIR / "supervisor.stop").write_text(str(time.time()), encoding="utf-8")
        print("정지 요청을 보냈습니다. 10초 안에 모든 프로세스가 종료됩니다.")
        return 0

    setup_logging(LOG_DIR)
    lock = SingleInstance(LOG_DIR / "supervisor.lock")
    if not lock.acquire():
        log.info("supervisor 가 이미 실행 중입니다. (중복 실행 방지) 상태 확인: python scripts/supervisor.py --status")
        return 0
    try:
        sup = build(args)
        try:
            signal.signal(signal.SIGTERM, sup.request_stop)
            if IS_WINDOWS:
                signal.signal(signal.SIGBREAK, sup.request_stop)  # type: ignore[attr-defined]
        except (ValueError, AttributeError):
            pass
        return sup.run()
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
