"""Deploy the revision published to the GitHub production branch on the RD-AX Windows PC."""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import time
import tomllib
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

if __package__:
    from .supervisor import SingleInstance
else:
    from supervisor import SingleInstance

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
MARKER = LOG_DIR / "production-commit"
CORE_TASK = "RD-AX-Core-24H"
GIT_ORIGINS = {
    "https://github.com/jhhan6001-creator/agent_pj.git",
    "https://github.com/jhhan6001-creator/agent_pj",
    "git@github.com:jhhan6001-creator/agent_pj.git",
    "ssh://git@github.com/jhhan6001-creator/agent_pj.git",
}
log = logging.getLogger("rdax.deploy")
http = build_opener(ProxyHandler({}))


def run(*args: str, timeout: int = 60) -> str:
    process = subprocess.run(
        args, cwd=ROOT, check=False, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, env={**os.environ, "GIT_TERMINAL_PROMPT": "0",
                                             "PYTHONUTF8": "1", "PIP_NO_INPUT": "1"},
    )
    if process.returncode:
        log.error("%s failed (%s)\n%s", Path(args[0]).name, process.returncode,
                  (process.stderr or process.stdout)[-4000:])
        raise RuntimeError(f"{Path(args[0]).name} returned {process.returncode}")
    return process.stdout.strip()


def task() -> dict:
    command = (
        f"$task = Get-ScheduledTask -TaskName '{CORE_TASK}' -ErrorAction Stop; "
        "[pscustomobject]@{ state = $task.State.ToString(); "
        "actions = @($task.Actions | Select-Object WorkingDirectory, Arguments) } | ConvertTo-Json -Compress"
    )
    return json.loads(run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                          "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
                          + command))


def check_task() -> dict:
    scheduled = task()
    actions = scheduled["actions"]
    if (len(actions) != 1 or Path(actions[0]["WorkingDirectory"]).resolve() != ROOT
            or "start_rd_ax_24h.bat" not in actions[0]["Arguments"].lower()
            or scheduled["state"] == "Disabled"):
        raise RuntimeError(f"{CORE_TASK} must point to an enabled launcher in {ROOT}")
    return scheduled


def read_health(port: int) -> dict:
    try:
        with http.open(f"http://127.0.0.1:{port}/health", timeout=4) as response:
            return json.load(response)
    except (OSError, ValueError):
        return {}


def await_stop(port: int) -> None:
    until = time.monotonic() + 100
    while time.monotonic() < until:
        if task()["state"] not in ("Running", "Queued") and not read_health(port):
            return
        time.sleep(3)
    raise RuntimeError("The existing dashboard did not stop within 100 seconds")


def await_version(port: int, version: str, target: str) -> None:
    until = time.monotonic() + 150
    while time.monotonic() < until:
        health = read_health(port)
        if (health.get("status") == "ok" and health.get("env") == "prod"
                and health.get("version") == version and health.get("build") == target):
            return
        time.sleep(3)
    raise RuntimeError(f"The dashboard did not report production version {version} at revision {target[:12]} within 150 seconds")


def deploy(check_only: bool = False) -> None:
    from core.config import load_settings
    from core.db_v085_migration import backup_db

    if not (ROOT / ".env").is_file():
        raise RuntimeError("The production checkout needs its existing .env")
    settings = load_settings()
    if settings.mock_llm or settings.db_path.name != "blackboard.db":
        raise RuntimeError("The checkout is not configured to use the production database")
    if run("git", "remote", "get-url", "origin") not in GIT_ORIGINS:
        raise RuntimeError("origin must identify the RD-AX GitHub repository")
    check_task()
    if run("git", "status", "--porcelain"):
        raise RuntimeError("The production checkout has local changes")

    if not run("git", "ls-remote", "origin", "refs/heads/production"):
        log.info("GitHub has not published a verified production revision yet")
        return
    run("git", "fetch", "--no-tags", "origin", "refs/heads/production")
    target = run("git", "rev-parse", "FETCH_HEAD")
    if not re.fullmatch(r"[a-f0-9]{40}", target):
        raise RuntimeError("Unexpected production revision")
    previous = run("git", "rev-parse", "HEAD")
    run("git", "merge-base", "--is-ancestor", previous, target)
    log.info("Current revision %s, verified production %s", previous[:12], target[:12])
    if check_only or (previous == target and MARKER.exists() and MARKER.read_text().strip() == target):
        return

    port = settings.dashboard_port
    active = task()["state"] in ("Running", "Queued")
    changed = False
    try:
        if active or read_health(port):
            run(sys.executable, "scripts/supervisor.py", "--stop")
            await_stop(port)
        if previous != target and settings.db_path.exists():
            backup = backup_db(settings.db_path, version=f"deploy-{previous[:12]}")
            log.info("Database backup: %s", backup)
        run("git", "merge", "--ff-only", target)
        changed = True
        run(sys.executable, "-m", "pip", "install", "-r", "requirements.txt", timeout=900)
        run(sys.executable, "scripts/migrate_v092.py", timeout=180)
        version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        run("schtasks.exe", "/Run", "/TN", CORE_TASK)
        await_version(port, version, target)
    except Exception:
        if active and not changed and run("git", "rev-parse", "HEAD") == previous and task()["state"] == "Ready":
            run("schtasks.exe", "/Run", "/TN", CORE_TASK)
        raise
    stamp = MARKER.with_suffix(".tmp")
    stamp.write_text(target + "\n", encoding="utf-8")
    stamp.replace(MARKER)
    log.info("Running RD-AX %s at revision %s", version, target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the production source and task without deploying")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run this on the production Windows PC")
    LOG_DIR.mkdir(exist_ok=True)
    handler = RotatingFileHandler(LOG_DIR / "production-deploy.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[handler, logging.StreamHandler()])
    lock = SingleInstance(LOG_DIR / "production-deploy.lock")
    if not lock.acquire():
        log.info("Another deployment is already running")
        return 0
    try:
        deploy(check_only=args.check)
        return 0
    except Exception:
        log.exception("Production deployment failed")
        return 1
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
