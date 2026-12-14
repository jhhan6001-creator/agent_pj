"""Release identity captured once at process startup."""
import re
import subprocess
import tomllib
from pathlib import Path

from pydantic import BaseModel

_manifest = tomllib.loads(Path(__file__).with_suffix(".toml").read_text(encoding="utf-8"))
PLATFORM = _manifest["platform"]
ENGINE = _manifest["engine"]
CONNECT = _manifest["connect"]


def _revision() -> str | None:
    root = Path(__file__).resolve().parents[1]
    if not (root / ".git").exists():
        return None
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, stderr=subprocess.DEVNULL,
            text=True, timeout=2,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return sha if re.fullmatch("[0-9a-f]{40,64}", sha) else None


class Release(BaseModel, frozen=True):
    platform_version: str
    engine_version: str
    build: str | None


CURRENT = Release(platform_version=PLATFORM, engine_version=ENGINE, build=_revision())
