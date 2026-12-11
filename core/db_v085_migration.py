"""v0.85 DB 마이그레이션 (명세서 v0.85 3.1 · 7장 Step 1).

- project_bottlenecks : 병목·지연 사유 (타 부서 협조 · 외주 회신 · 부품 수급 · 내부 기술 · 의사결정 대기)
- worker_prefs        : 팀원별 개인 구독 워커(eztem-worker) 기본 엔진 선택 (claude / codex / gemini)

처음 올릴 때(PRAGMA user_version < 10) data/backups/ 에 DB 백업을 먼저 만들고 한 트랜잭션 안에서 끝낸다.
이미 적용됐으면 아무것도 바꾸지 않는다. v0.6 → v0.62 → v0.7 → v0.8 순서로 먼저 올린다.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 10

V085_SCHEMA = """
CREATE TABLE IF NOT EXISTS project_bottlenecks (
    id                    TEXT PRIMARY KEY,
    project_id            TEXT NOT NULL DEFAULT '',
    milestone_id          TEXT,
    category              TEXT NOT NULL DEFAULT 'cross_team',
    title                 TEXT NOT NULL,
    counterparty          TEXT NOT NULL DEFAULT '',
    impact_summary        TEXT NOT NULL DEFAULT '',
    owner_email           TEXT NOT NULL DEFAULT '',
    reported_by           TEXT NOT NULL DEFAULT '',
    source                TEXT NOT NULL DEFAULT 'manual',
    reported_at           TEXT NOT NULL,
    expected_resolve_date TEXT NOT NULL DEFAULT '',
    status                TEXT NOT NULL DEFAULT 'open',
    resolved_at           TEXT NOT NULL DEFAULT '',
    resolution_note       TEXT NOT NULL DEFAULT '',
    updated_at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bottleneck_project ON project_bottlenecks(project_id, status);
CREATE INDEX IF NOT EXISTS idx_bottleneck_status ON project_bottlenecks(status, reported_at);
CREATE TABLE IF NOT EXISTS worker_prefs (
    user_email       TEXT PRIMARY KEY,
    preferred_engine TEXT NOT NULL DEFAULT '',
    enabled          INTEGER NOT NULL DEFAULT 1,
    updated_at       TEXT NOT NULL
)
"""

TABLES = ("project_bottlenecks", "worker_prefs")


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def backup_db(db_path: Path, *, version: str = "0.85") -> Path:
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"{db_path.stem}_before_v{version}_{stamp}.db"
    n = 1
    while target.exists():
        target = backup_dir / f"{db_path.stem}_before_v{version}_{stamp}_{n}.db"
        n += 1
    src = sqlite3.connect(str(db_path), timeout=30)
    dest = sqlite3.connect(str(target))
    try:
        src.backup(dest)
    finally:
        dest.close()
        src.close()
    return target


def ensure_v085_tables(conn: sqlite3.Connection) -> None:
    for stmt in V085_SCHEMA.split(";"):
        if stmt.strip():
            conn.execute(stmt)


def migrate(db_path: Path | str, *, backup: bool = True) -> dict[str, Any]:
    from .db_v08_migration import migrate as migrate_v08

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    migrate_v08(db_path, backup=backup)  # user_version 9 까지 먼저
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
    result: dict[str, Any] = {"db": str(db_path), "from_version": 0, "to_version": SCHEMA_VERSION,
                              "backup": None, "created_tables": [], "changed": False}
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        result["from_version"] = version
        if version >= SCHEMA_VERSION:
            return result
        conn.execute("BEGIN IMMEDIATE")
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version >= SCHEMA_VERSION:
                conn.execute("COMMIT")
                result["from_version"] = version
                return result
            tables = _tables(conn)
            has_projects = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] if "projects" in tables else 0
            if backup and has_projects:
                result["backup"] = str(backup_db(db_path))
            ensure_v085_tables(conn)
            result["created_tables"] = sorted(_tables(conn) - tables)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute("COMMIT")
            result["changed"] = True
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return result


def check(db_path: Path | str) -> dict[str, Any]:
    db_path = Path(db_path)
    if not db_path.exists():
        return {"db": str(db_path), "exists": False}
    conn = sqlite3.connect(str(db_path))
    try:
        tables = _tables(conn)
        info: dict[str, Any] = {"db": str(db_path), "exists": True,
                                "version": conn.execute("PRAGMA user_version").fetchone()[0],
                                "missing_tables": [t for t in TABLES if t not in tables]}
        if "project_bottlenecks" in tables:
            rows = conn.execute("SELECT status, COUNT(*) FROM project_bottlenecks GROUP BY status").fetchall()
            info["bottleneck_counts"] = {r[0]: r[1] for r in rows}
        return info
    finally:
        conn.close()
