"""v0.61: SQLite 공용 커넥션 헬퍼 (명세서 v0.61 2.2).

본체(FastAPI + Slack Bot)와 HTTP MCP 서버 8개가 같은 data/blackboard.db 에 동시에 쓰기 때문에
모든 연결은 아래 PRAGMA 를 강제로 건다.

    PRAGMA journal_mode=WAL;      # 읽기와 쓰기가 서로 막지 않음
    PRAGMA synchronous=NORMAL;    # WAL 에서 안전하면서 빠른 설정
    PRAGMA busy_timeout=5000;     # 다른 프로세스가 쓰는 중이면 5초까지 기다림

그래도 `database is locked` 가 나면 쓰기 작업을 최대 3회 지수 백오프(0.2s → 0.4s → 0.8s)로 다시 시도한다.

    conn = connect(db_path)
    with db_transaction(conn, lock):          # 잠금 + BEGIN IMMEDIATE + COMMIT/ROLLBACK
        conn.execute("INSERT ...")

    @retry_locked                              # 메서드 전체를 locked 오류 시 재시도
    def save(self, ...): ...
"""
from __future__ import annotations

import functools
import logging
import random
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, TypeVar

log = logging.getLogger("rdax.db")

BUSY_TIMEOUT_MS = 5000
WRITE_RETRIES = 3
RETRY_BASE_S = 0.2

F = TypeVar("F", bound=Callable[..., Any])


# ---------------------------------------------------------------- v0.62: 테스트 환경 물리 분리 (명세서 v0.62 3.2)
def is_test_env() -> bool:
    """RD_AX_ENV=test 이면 True. `--mock` 실행은 따로 지정하지 않으면 자동으로 test 환경이 된다."""
    import os

    return os.environ.get("RD_AX_ENV", "").strip().lower() == "test"


def blackboard_db_name() -> str:
    """운영: blackboard.db / 테스트(RD_AX_ENV=test): test_blackboard.db"""
    return "test_blackboard.db" if is_test_env() else "blackboard.db"


def qdrant_dir_name() -> str:
    """운영: qdrant_local / 테스트(RD_AX_ENV=test): qdrant_test"""
    return "qdrant_test" if is_test_env() else "qdrant_local"


def is_locked_error(exc: BaseException) -> bool:
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def apply_pragmas(conn: sqlite3.Connection) -> sqlite3.Connection:
    """WAL + synchronous=NORMAL + busy_timeout. (읽기 전용 미디어 등에서 실패해도 연결은 쓴다)"""
    for stmt in ("PRAGMA journal_mode=WAL;", "PRAGMA synchronous=NORMAL;", f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS};"):
        try:
            conn.execute(stmt)
        except sqlite3.DatabaseError as exc:  # noqa: PERF203
            log.debug("%s 실패: %s", stmt, exc)
    return conn


def connect(db_path: Path | str, *, check_same_thread: bool = False, row_factory: bool = True,
            isolation_level: Optional[str] = "") -> sqlite3.Connection:
    """PRAGMA 가 적용된 연결. isolation_level 은 sqlite3 기본값("") 그대로 쓰고, None 이면 autocommit."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=check_same_thread, timeout=BUSY_TIMEOUT_MS / 1000,
                           isolation_level=isolation_level)
    if row_factory:
        conn.row_factory = sqlite3.Row
    return apply_pragmas(conn)


def journal_mode(conn: sqlite3.Connection) -> str:
    return str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()


def _sleep_for(attempt: int) -> float:
    return RETRY_BASE_S * (2 ** attempt) + random.uniform(0, 0.05)


def retry_locked(fn: F) -> F:
    """`database is locked` 면 최대 3회 지수 백오프로 다시 실행하는 데코레이터 (동기 함수용)."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        for attempt in range(WRITE_RETRIES + 1):
            try:
                return fn(*args, **kwargs)
            except sqlite3.OperationalError as exc:
                if not is_locked_error(exc) or attempt >= WRITE_RETRIES:
                    raise
                delay = _sleep_for(attempt)
                log.warning("SQLite 잠금(%s) → %.2f초 후 재시도 %d/%d (%s)", exc, delay, attempt + 1, WRITE_RETRIES,
                            fn.__qualname__)
                time.sleep(delay)
        raise RuntimeError("unreachable")

    return wrapper  # type: ignore[return-value]


@contextmanager
def db_transaction(conn: sqlite3.Connection, lock: Optional[threading.RLock] = None,
                   immediate: bool = True) -> Iterator[sqlite3.Connection]:
    """쓰기 트랜잭션. 성공하면 COMMIT, 예외면 ROLLBACK. BEGIN 이 locked 로 실패하면 3회까지 다시 시도한다.

    본문 실행 중의 locked 오류까지 다시 돌리려면 바깥 함수에 @retry_locked 를 붙인다.
    """
    held = False
    if lock is not None:
        lock.acquire()
        held = True
    try:
        for attempt in range(WRITE_RETRIES + 1):
            try:
                if conn.in_transaction:
                    conn.commit()
                conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
                break
            except sqlite3.OperationalError as exc:
                if not is_locked_error(exc) or attempt >= WRITE_RETRIES:
                    raise
                time.sleep(_sleep_for(attempt))
        try:
            yield conn
        except BaseException:
            conn.rollback()
            raise
        else:
            conn.commit()
    finally:
        if held and lock is not None:
            lock.release()
