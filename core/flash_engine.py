"""Platform 4.64.0: 서버에 설치한 기록 엔진(OpenOCD)을 보드가 꽂힌 PC 의 Connect 에 한 묶음으로 내준다 (ADR 066).

서버는 이 도구로 보드에 쓰지 않는다. 묶음은 같은 파일이면 언제나 같은 바이트이고, 그 SHA256 을 매니페스트와 Connect 소스에
똑같이 적어 둔다. 서버의 파일이 바뀌면 서버가 내주지 않고, 도중에 바뀌면 PC 가 풀지 않는다.
묶음 형식: 첫 줄 이름, 파일마다 「크기 공백 경로」 한 줄, 빈 줄, 이어서 파일 내용(경로순). 옮길 때는 gzip 으로 줄인다.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

from .toolchain_manager import INSTALLED_MARK

TOOL = "openocd"
HEAD = "RDAX-ENGINE/1"


class EngineMissing(RuntimeError):
    pass


def pack(root: Path) -> bytes:
    files = {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file() and p.name != INSTALLED_MARK}
    names = sorted(files)
    data = [files[n].read_bytes() for n in names]
    rows = [HEAD, *(f"{len(d)} {n}" for n, d in zip(names, data)), "", ""]
    return "\n".join(rows).encode("utf-8") + b"".join(data)


def _folder(manager: Any) -> tuple[Path, dict[str, Any]]:
    spec = manager.spec(TOOL)
    return manager.tools_dir / TOOL / str(spec["version"]), spec


def ready(manager: Any) -> bool:
    """고정한 판이 서버에 설치돼 있는지. 파일 내용은 내줄 때 다시 확인한다."""
    folder, spec = _folder(manager)
    try:
        mark = json.loads((folder / INSTALLED_MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return mark.get("sha256") == spec["artifacts"]["win32"]["sha256"]


def package(manager: Any) -> bytes:
    if not ready(manager):
        raise EngineMissing("서버에 기록 엔진이 없습니다. 관리자 「공학 툴체인」에서 OpenOCD를 설치해 주세요.")
    folder, spec = _folder(manager)
    raw = pack(folder)
    if hashlib.sha256(raw).hexdigest() != spec["bundle_sha256"]:
        raise EngineMissing("서버의 기록 엔진 파일이 고정한 값과 다릅니다. 관리자 「공학 툴체인」에서 OpenOCD를 다시 설치해 주세요.")
    return gzip.compress(raw, 6, mtime=0)
