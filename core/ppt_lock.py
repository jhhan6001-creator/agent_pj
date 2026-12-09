"""v0.61: MS PowerPoint COM 전역 락 (명세서 v0.61 2.3).

PPT Vision QA(ppt_builder 서버)와 .pptx RAG 파싱(rag 서버)은 서로 다른 프로세스에서 POWERPNT.EXE 를 부른다.
두 과제가 동시에 COM 을 쓰면 PowerPoint 가 충돌하거나 백그라운드 좀비로 멈추므로, 모든 COM 구간을

    with ppt_com_lock():                 # 프로세스 간 파일 락(data/locks/ppt_com.lock) + 스레드 락
        with com_session(pythoncom):     # CoInitialize ... finally CoUninitialize
            ...

로 감싸 한 번에 1건씩 순서대로(Queue) 처리한다. 프레젠테이션 Close()/Quit() 는 호출하는 쪽 finally 에서 보장한다.
락 파일은 Windows 는 msvcrt.locking, 그 외는 fcntl.flock 을 쓴다. 프로세스가 죽으면 OS 가 락을 자동으로 푼다.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

log = logging.getLogger("rdax.ppt_lock")

DEFAULT_TIMEOUT_S = 900.0          # 앞 작업(최대 수 분)을 기다리는 최대 시간
_POLL_S = 0.5
_thread_lock = threading.Lock()


class PptLockTimeout(TimeoutError):
    pass


def lock_path(data_dir: Optional[Path] = None) -> Path:
    if data_dir is None:
        env = os.environ.get("DATA_DIR", "").strip()
        data_dir = Path(env) if env else Path(__file__).resolve().parent.parent / "data"
    d = Path(data_dir) / "locks"
    d.mkdir(parents=True, exist_ok=True)
    return d / "ppt_com.lock"


def _try_lock(fh: Any) -> bool:
    if os.name == "nt":
        import msvcrt

        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl

    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fh: Any) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextmanager
def ppt_com_lock(data_dir: Optional[Path] = None, timeout: float = DEFAULT_TIMEOUT_S) -> Iterator[Path]:
    """PowerPoint COM 사용 구간 전역 직렬화. timeout 안에 차례가 안 오면 PptLockTimeout."""
    deadline = time.monotonic() + max(0.0, timeout)
    if not _thread_lock.acquire(timeout=max(0.0, timeout)):
        raise PptLockTimeout("PowerPoint 작업 대기 시간 초과 (같은 프로세스의 앞 작업이 끝나지 않음)")
    path = lock_path(data_dir)
    fh = None
    try:
        fh = open(path, "a+b")
        if os.path.getsize(path) == 0:  # msvcrt.locking 은 1바이트 영역을 잠근다
            fh.write(b"0")
            fh.flush()
        waited = False
        while not _try_lock(fh):
            if not waited:
                log.info("다른 PowerPoint 작업이 진행 중이라 차례를 기다립니다...")
                waited = True
            if time.monotonic() >= deadline:
                raise PptLockTimeout(f"PowerPoint 작업 대기 시간 초과 ({timeout:.0f}초). 멈춘 POWERPNT.EXE 가 있는지 확인하세요.")
            time.sleep(_POLL_S)
        try:
            yield path
        finally:
            _unlock(fh)
    finally:
        if fh is not None:
            fh.close()
        _thread_lock.release()


@contextmanager
def com_session(pythoncom: Any) -> Iterator[None]:
    """스레드 진입 시 CoInitialize, 끝나면(예외여도) CoUninitialize."""
    pythoncom.CoInitialize()
    try:
        yield
    finally:
        pythoncom.CoUninitialize()
