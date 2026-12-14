"""일일 자동 백업 (명세서 v0.61 3.3).

    python scripts/backup.py              # 지금 바로 백업 1회 (BACKUP_DIR/rd-ax_YYYY-MM-DD/ 에 저장)
    python scripts/backup.py --list       # 백업 목록 보기
    python scripts/backup.py --dry-run    # 무엇을 백업할지만 출력

백업 대상
  - data/blackboard.db            : SQLite `VACUUM INTO` 로 잠금 충돌 없이 일관된 스냅샷 (본체가 켜져 있어도 안전)
  - data/qdrant_local/            : RAG 벡터 저장소. 안의 *.sqlite 는 SQLite 백업 API 로, 나머지는 파일 복사 (.lock 제외)
  - workspace/                    : 과제별 산출물·첨부·파싱 페이지
  - config/permissions.json, data/permissions.json, data/ingest_manifest.json
  (.env 는 비밀 키가 들어 있어 기본으로는 백업하지 않습니다. 필요하면 --include-env)

저장 위치: .env 의 BACKUP_DIR (예: 사내 NAS, OneDrive/Google Drive 동기화 폴더). 없으면 프로젝트 폴더/backups.
보관 기간: 최근 BACKUP_KEEP_DAYS(기본 14)일. 그보다 오래된 rd-ax_* 폴더는 자동 삭제.

매일 새벽 3시 자동 실행 등록 (PowerShell):
    powershell -ExecutionPolicy Bypass -File scripts\\register_backup_task.ps1
복원 방법: docs/v0_61_PC_확인_가이드.md 의 '백업에서 복원하기' 참고.
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Settings, load_settings  # noqa: E402

log = logging.getLogger("rdax.backup")
PREFIX = "rd-ax_"
SKIP_NAMES = {".lock", "__pycache__", ".DS_Store", "Thumbs.db"}


def backup_root(settings: Settings) -> Path:
    return Path(settings.backup_dir) if settings.backup_dir else ROOT / "backups"


def vacuum_into(src: Path, dest: Path) -> int:
    """SQLite 온라인 스냅샷. 다른 프로세스가 쓰는 중이어도 일관된 사본을 만든다."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    conn = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True, timeout=30)
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("VACUUM INTO ?", (str(dest),))
    except sqlite3.OperationalError:
        # 아주 오래된 SQLite 거나 읽기 전용 열기가 안 되면 백업 API 로 대체
        conn.close()
        conn = sqlite3.connect(str(src), timeout=30)
        target = sqlite3.connect(str(dest))
        try:
            conn.backup(target)
        finally:
            target.close()
    finally:
        conn.close()
    return dest.stat().st_size


def _is_sqlite(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def copy_tree(src: Path, dest: Path, *, sqlite_safe: bool = False) -> dict[str, int]:
    """폴더 복사. 잠긴 파일은 건너뛰고 기록한다. sqlite_safe 면 SQLite 파일은 vacuum_into 로 복사."""
    stats = {"files": 0, "bytes": 0, "skipped": 0}
    if not src.exists():
        return stats
    for path in src.rglob("*"):
        rel = path.relative_to(src)
        if any(part in SKIP_NAMES for part in rel.parts):
            continue
        target = dest / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if sqlite_safe and path.suffix in (".sqlite", ".db") and _is_sqlite(path):
                stats["bytes"] += vacuum_into(path, target)
            else:
                shutil.copy2(path, target)
                stats["bytes"] += target.stat().st_size
            stats["files"] += 1
        except (OSError, sqlite3.Error) as exc:
            stats["skipped"] += 1
            log.warning("복사 건너뜀 (사용 중이거나 권한 없음): %s (%s)", path, exc)
    return stats


def _new_target(root: Path) -> Path:
    day = datetime.now().strftime("%Y-%m-%d")
    target = root / f"{PREFIX}{day}"
    if target.exists():  # 같은 날 두 번째 백업은 시각을 붙인다
        target = root / f"{PREFIX}{day}_{datetime.now().strftime('%H%M%S')}"
    return target


def run_backup(settings: Settings, *, include_env: bool = False, dry_run: bool = False,
               keep_days: Optional[int] = None) -> dict[str, Any]:
    print("복구 전 CREDENTIAL_MASTER_KEY 또는 data/secrets/credential_master.key의 별도 보관을 확인하세요.", file=sys.stderr)
    root = backup_root(settings)
    target = _new_target(root)
    plan: list[tuple[str, Path]] = [
        ("blackboard.db", settings.db_path),
        ("qdrant_local", Path(settings.qdrant_path)),
        ("workspace", settings.workspace_dir),
        ("config/permissions.json", ROOT / "config" / "permissions.json"),
        ("data/permissions.json", settings.permissions_path),
        ("data/ingest_manifest.json", settings.data_dir / "ingest_manifest.json"),
    ]
    if include_env:
        plan.append((".env", ROOT / ".env"))
    result: dict[str, Any] = {"target": str(target), "items": {}, "removed_old": [], "dry_run": dry_run}
    if dry_run:
        result["items"] = {name: {"source": str(src), "exists": src.exists()} for name, src in plan}
        return result

    started = time.time()
    tmp = target.with_name(target.name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    for name, src in plan:
        if not src.exists():
            result["items"][name] = {"skipped": "없음"}
            continue
        dest = tmp / name
        if name.endswith(".db"):
            result["items"][name] = {"bytes": vacuum_into(src, dest), "method": "VACUUM INTO"}
        elif src.is_dir():
            result["items"][name] = copy_tree(src, dest, sqlite_safe=(name == "qdrant_local"))
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            result["items"][name] = {"bytes": dest.stat().st_size}
    result["seconds"] = round(time.time() - started, 1)
    (tmp / "backup_manifest.json").write_text(
        json.dumps({**result, "target": str(target), "created_at": datetime.now().isoformat()}, ensure_ascii=False,
                   indent=2), encoding="utf-8")
    tmp.rename(target)  # 다 끝난 백업만 rd-ax_날짜 이름을 갖는다 (중간에 꺼져도 .partial 로 남음)
    result["removed_old"] = prune(root, keep_days if keep_days is not None else settings.backup_keep_days)
    return result


def list_backups(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith(PREFIX) and not p.name.endswith(".partial"))


def prune(root: Path, keep_days: int) -> list[str]:
    """keep_days 일보다 오래된 백업 폴더를 지운다. 가장 최근 백업 1개는 항상 남긴다."""
    if keep_days <= 0:
        return []
    cutoff = datetime.now() - timedelta(days=keep_days)
    backups = list_backups(root)
    removed = []
    for p in backups[:-1]:
        try:
            day = datetime.strptime(p.name[len(PREFIX):len(PREFIX) + 10], "%Y-%m-%d")
        except ValueError:
            continue
        if day < cutoff:
            shutil.rmtree(p, ignore_errors=True)
            removed.append(p.name)
    for p in root.glob(f"{PREFIX}*.partial"):  # 하루 넘게 남은 미완성 백업 정리
        if time.time() - p.stat().st_mtime > 86400:
            shutil.rmtree(p, ignore_errors=True)
    return removed


def _human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}TB"


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="rd-ax-core 일일 백업 (blackboard.db · qdrant_local · workspace · 권한표)")
    p.add_argument("--env", default=None, help=".env 파일 경로")
    p.add_argument("--list", action="store_true", help="백업 목록 보기")
    p.add_argument("--dry-run", action="store_true", help="실제로 복사하지 않고 대상만 출력")
    p.add_argument("--include-env", action="store_true", help=".env(비밀 키 포함)도 함께 백업")
    p.add_argument("--keep-days", type=int, default=None, help="보관 일수 (기본 BACKUP_KEEP_DAYS 또는 14)")
    args = p.parse_args(argv)

    settings = load_settings(args.env)
    log_dir = ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(log_dir / "backup.log", encoding="utf-8"),
                                  logging.StreamHandler(sys.stdout)])
    root = backup_root(settings)
    if args.list:
        backups = list_backups(root)
        print(f"백업 폴더: {root}")
        for b in backups:
            print(f"  - {b.name}")
        if not backups:
            print("  (아직 백업이 없습니다)")
        return 0
    try:
        res = run_backup(settings, include_env=args.include_env, dry_run=args.dry_run, keep_days=args.keep_days)
    except Exception as exc:  # noqa: BLE001
        log.exception("백업 실패")
        print(f"❌ 백업 실패: {exc}")
        return 1
    if args.dry_run:
        print(f"[dry-run] 백업 위치: {res['target']}")
        for name, info in res["items"].items():
            print(f"  {'✅' if info['exists'] else '⏭ '} {name:<28} ← {info['source']}")
        return 0
    total = sum(int(v.get("bytes", 0)) for v in res["items"].values())
    skipped = sum(int(v.get("skipped", 0)) for v in res["items"].values() if isinstance(v.get("skipped"), int))
    log.info("백업 완료: %s (%s, %.1f초, 건너뛴 파일 %d개)", res["target"], _human(total), res["seconds"], skipped)
    print(f"✅ 백업 완료: {res['target']} ({_human(total)}, {res['seconds']}초)")
    if skipped:
        print(f"⚠️  사용 중이라 건너뛴 파일 {skipped}개 (logs/backup.log 참고)")
    if res["removed_old"]:
        print(f"🧹 오래된 백업 정리: {', '.join(res['removed_old'])}")
    if not settings.backup_dir:
        print("ℹ️  BACKUP_DIR 이 없어 프로젝트 폴더/backups 에 저장했습니다. PC 고장 대비로 .env 에 "
              "BACKUP_DIR=OneDrive나 NAS 폴더 경로 를 넣는 것을 권장합니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
