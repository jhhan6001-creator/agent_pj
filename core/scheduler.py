"""Platform 4.40.0 · 정시 발송 스케줄러 (ADR 052).

AX 가 팀원에게 「먼저 가져다주는」 일(아침 브리핑, 주간보고 입력 요청, 보류 알림 발송)을 정해진 시각에 실행한다.

- 시각은 KST 로 해석하고, 평일 전용 작업은 주말과 `config/holidays_kr.yaml` 의 공휴일을 건너뛴다.
- 실행 기록은 SQLite `scheduled_runs` 에 (job_id, run_key) 고유 키로 남긴다. 같은 날 같은 작업은 한 번만 돈다.
  서버가 재시작돼도 이미 돈 작업은 다시 돌지 않고, 놓친 작업은 `catch_up_minutes` 안이면 늦게라도 한 번 돈다.
- 작업마다 켜기 · 끄기를 `scheduler_jobs` 에 저장한다(관리자). 끈 작업은 기록 없이 건너뛴다.
- 이 모듈은 Slack 을 모른다. 작업 함수가 무엇을 보낼지 정하고, 스케줄러는 「언제 · 한 번만」을 맡는다.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked
from .work_calendar import HOLIDAYS, KST

log = logging.getLogger("rdax.scheduler")

WEEKDAYS = (0, 1, 2, 3, 4)
DAILY = (0, 1, 2, 3, 4, 5, 6)
DAY_NAMES = "월화수목금토일"

JobFn = Callable[[datetime], Awaitable[Any]]


def is_workday(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def now_kst() -> datetime:
    return datetime.now(KST)


@dataclass
class Job:
    """정시 작업. at 이 있으면 그 시각에 하루 한 번, every_minutes 가 있으면 그 간격으로 돈다."""
    job_id: str
    label: str
    fn: JobFn
    at: Optional[time] = None
    days: tuple[int, ...] = WEEKDAYS
    skip_holidays: bool = True
    every_minutes: int = 0
    catch_up_minutes: int = 120
    default_enabled: bool = True
    mandatory: bool = False  # 끌 수 없는 작업 (예: 보류 알림 발송)

    def __post_init__(self) -> None:
        if (self.at is None) == (self.every_minutes <= 0):
            raise ValueError(f"{self.job_id}: at 과 every_minutes 중 하나만 정해야 합니다.")

    def run_key(self, now: datetime) -> Optional[str]:
        """지금 돌아야 하면 그 회차의 고유 키, 아니면 None."""
        now = now.astimezone(KST)
        today = now.date()
        if now.weekday() not in self.days:
            return None
        if self.skip_holidays and today.isoformat() in HOLIDAYS:
            return None
        if self.every_minutes > 0:
            slot = (now.hour * 60 + now.minute) // self.every_minutes
            return f"{today.isoformat()}#{slot}"
        due = datetime.combine(today, self.at, KST)  # type: ignore[arg-type]
        if now < due or now - due > timedelta(minutes=self.catch_up_minutes):
            return None
        return today.isoformat()

    def describe(self) -> str:
        if self.every_minutes > 0:
            return f"{self.every_minutes}분마다"
        days = "평일" if self.days == WEEKDAYS else ("매일" if self.days == DAILY else
                                                    "·".join(DAY_NAMES[d] for d in self.days))
        return f"{days} {self.at.strftime('%H:%M')}"  # type: ignore[union-attr]


@dataclass
class _State:
    jobs: dict[str, Job] = field(default_factory=dict)


class Scheduler:
    """단일 프로세스 정시 작업 실행기. start() 를 여러 번 불러도 루프는 하나만 돈다."""

    TICK_SECONDS = 20

    def __init__(self, db_path: Path, *, enabled: bool = True, clock: Callable[[], datetime] = now_kst):
        self._lock = threading.RLock()
        self._conn = db_connect(Path(db_path))
        self._state = _State()
        self._task: Optional[asyncio.Task] = None
        self._running: set[str] = set()
        self.enabled = enabled
        self.clock = clock
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS scheduled_runs (
                    job_id      TEXT NOT NULL,
                    run_key     TEXT NOT NULL,
                    status      TEXT NOT NULL DEFAULT 'running',
                    started_at  TEXT NOT NULL,
                    finished_at TEXT NOT NULL DEFAULT '',
                    detail      TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (job_id, run_key)
                );
                CREATE INDEX IF NOT EXISTS idx_scheduled_runs_started ON scheduled_runs(job_id, started_at);
                CREATE TABLE IF NOT EXISTS scheduler_jobs (
                    job_id      TEXT PRIMARY KEY,
                    enabled     INTEGER NOT NULL,
                    updated_by  TEXT NOT NULL DEFAULT '',
                    updated_at  TEXT NOT NULL
                );
            """)

    # ------------------------------------------------------------------ 등록 · 설정
    def register(self, job: Job) -> Job:
        self._state.jobs[job.job_id] = job
        return job

    def jobs(self) -> list[Job]:
        return list(self._state.jobs.values())

    def get(self, job_id: str) -> Optional[Job]:
        return self._state.jobs.get(job_id)

    def is_enabled(self, job_id: str) -> bool:
        job = self.get(job_id)
        if job is None:
            return False
        if job.mandatory:
            return True
        with self._lock:
            row = self._conn.execute("SELECT enabled FROM scheduler_jobs WHERE job_id=?", (job_id,)).fetchone()
        return job.default_enabled if row is None else bool(row["enabled"])

    @retry_locked
    def set_enabled(self, job_id: str, enabled: bool, *, by: str = "") -> bool:
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if job.mandatory and not enabled:
            raise ValueError(f"「{job.label}」은 끌 수 없는 작업입니다.")
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO scheduler_jobs(job_id, enabled, updated_by, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(job_id) DO UPDATE SET enabled=excluded.enabled, updated_by=excluded.updated_by, "
                "updated_at=excluded.updated_at",
                (job_id, 1 if enabled else 0, by[:120], datetime.now(timezone.utc).isoformat()))
        return enabled

    # ------------------------------------------------------------------ 실행 기록
    @retry_locked
    def _claim(self, job_id: str, run_key: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO scheduled_runs(job_id, run_key, status, started_at) VALUES (?, ?, 'running', ?)",
                (job_id, run_key, datetime.now(timezone.utc).isoformat()))
            return cur.rowcount == 1

    @retry_locked
    def _finish(self, job_id: str, run_key: str, status: str, detail: str = "") -> None:
        with self._lock, self._conn:
            self._conn.execute("UPDATE scheduled_runs SET status=?, finished_at=?, detail=? WHERE job_id=? AND run_key=?",
                               (status, datetime.now(timezone.utc).isoformat(), detail[:500], job_id, run_key))

    def last_runs(self, job_id: str, limit: int = 5) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM scheduled_runs WHERE job_id=? ORDER BY started_at DESC LIMIT ?",
                                      (job_id, max(1, min(limit, 50)))).fetchall()
        return [dict(r) for r in rows]

    def status(self) -> list[dict[str, Any]]:
        out = []
        for job in self.jobs():
            runs = self.last_runs(job.job_id, 1)
            out.append({"job_id": job.job_id, "label": job.label, "schedule": job.describe(),
                        "enabled": self.is_enabled(job.job_id), "mandatory": job.mandatory,
                        "last_run": runs[0] if runs else None})
        return out

    # ------------------------------------------------------------------ 루프
    async def tick(self, now: Optional[datetime] = None) -> list[str]:
        """지금 돌아야 할 작업을 한 번씩 실행한다. 실행한 job_id 목록을 돌려준다 (시험에서 직접 부른다)."""
        now = (now or self.clock()).astimezone(KST)
        ran: list[str] = []
        for job in self.jobs():
            key = job.run_key(now)
            if key is None or job.job_id in self._running or not self.is_enabled(job.job_id):
                continue
            if not self._claim(job.job_id, key):
                continue
            ran.append(job.job_id)
            self._running.add(job.job_id)
            try:
                result = await job.fn(now)
                self._finish(job.job_id, key, "done", str(result or "")[:500])
            except Exception as exc:  # noqa: BLE001
                log.warning("정시 작업 실패: %s", job.job_id, exc_info=True)
                self._finish(job.job_id, key, "failed", str(exc) or exc.__class__.__name__)
            finally:
                self._running.discard(job.job_id)
        return ran

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.warning("스케줄러 회차 실패", exc_info=True)
            await asyncio.sleep(self.TICK_SECONDS)

    def start(self) -> bool:
        if not self.enabled or (self._task is not None and not self._task.done()):
            return False
        self._task = asyncio.create_task(self._loop(), name="rdax-scheduler")
        log.info("정시 발송 스케줄러 시작: %s", ", ".join(f"{j.job_id}({j.describe()})" for j in self.jobs()))
        return True

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def close(self) -> None:
        self._conn.close()


def parse_hhmm(value: str, default: str) -> time:
    try:
        hh, mm = (value or default).strip().split(":")
        return time(int(hh), int(mm))
    except (ValueError, AttributeError):
        hh, mm = default.split(":")
        return time(int(hh), int(mm))


def next_workday_at(now: datetime, at: time, *, include_today: bool = True) -> datetime:
    """now 이후 첫 근무일의 at 시각 (KST)."""
    now = now.astimezone(KST)
    d = now.date()
    for _ in range(15):
        candidate = datetime.combine(d, at, KST)
        if is_workday(d) and (candidate > now or (include_today and candidate == now)):
            return candidate
        d += timedelta(days=1)
    return datetime.combine(d, at, KST)


def iter_ids(values: Iterable[str]) -> list[str]:
    return [v for v in dict.fromkeys(v.strip() for v in values) if v]
