"""v0.5: PowerPoint COM 렌더링 표시(marker) 파일 — supervisor 의 좀비 POWERPNT.EXE 정리용.

ppt_render.export_with_powerpoint 가 렌더링하는 동안 data/locks/ppt_render_<pid>_<n>.json 을 만들고
끝나면 지운다. 이 파일이 5분 넘게 남아 있으면 렌더링이 멈췄거나(행) 렌더링 프로세스가 죽은 것이다.
supervisor 는 이 경우에만, 그리고 우리가 띄운 PowerPoint(was_running=False)일 때만 POWERPNT.EXE 를 정리한다.
(사용자가 직접 열어 둔 PowerPoint 는 건드리지 않는다)
"""
from __future__ import annotations

import itertools
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

_counter = itertools.count(1)


def locks_dir(data_dir: Optional[Path] = None) -> Path:
    if data_dir is None:
        env = os.environ.get("DATA_DIR", "").strip()
        data_dir = Path(env) if env else Path(__file__).resolve().parent.parent / "data"
    return Path(data_dir) / "locks"


@contextmanager
def render_marker(data_dir: Optional[Path] = None) -> Iterator[dict[str, Any]]:
    """렌더링 구간을 표시한다. yield 한 dict 에 was_running 을 기록하면 파일에도 반영된다."""
    path: Optional[Path] = None
    info: dict[str, Any] = {"pid": os.getpid(), "started_at": time.time(), "was_running": None}
    try:
        d = locks_dir(data_dir)
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"ppt_render_{os.getpid()}_{next(_counter)}.json"
        path.write_text(json.dumps(info), encoding="utf-8")
    except OSError:
        path = None

    def save() -> None:
        if path is not None:
            try:
                path.write_text(json.dumps({k: v for k, v in info.items() if not k.startswith("_")}),
                                encoding="utf-8")
            except OSError:
                pass

    info["_save"] = save
    try:
        yield info
    finally:
        info.pop("_save", None)
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass


def mark_was_running(info: dict[str, Any], was_running: bool) -> None:
    info["was_running"] = was_running
    save = info.get("_save")
    if callable(save):
        save()


def stale_markers(data_dir: Optional[Path] = None, max_age_s: float = 300, now: Optional[float] = None) -> list[dict[str, Any]]:
    """max_age_s 보다 오래된 렌더링 표시 목록 (path 포함)."""
    now = time.time() if now is None else now
    out = []
    d = locks_dir(data_dir)
    if not d.exists():
        return out
    for f in d.glob("ppt_render_*.json"):
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if now - float(info.get("started_at", now)) >= max_age_s:
            out.append({**info, "path": f})
    return out
