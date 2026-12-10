"""v0.7 DB 마이그레이션 (명세서 v0.7 5장).

- projects            : lifecycle_stage, track_type, project_code, brief_json
- research_evidences  : Researcher 5-Subagent 근거 매트릭스 (Evidence Grade A/B/C)
- improvement_proposals: 파이프라인 개선 4대 버킷 (RETRIEVAL/RESEARCH/PLANNING/ENGINEERING)
- golden_cases        : 모범 과제 (AI Intake 의 Few-shot 기준선)
- slack_names         : v0.63 Slack 이름 캐시 (대시보드에 채널·사용자 Raw ID 대신 이름 표시)

처음 올릴 때(PRAGMA user_version < 8) data/backups/ 에 DB 백업을 먼저 만들고 한 트랜잭션(BEGIN IMMEDIATE)
안에서 끝낸다. 실패하면 ROLLBACK 되어 원래 DB 그대로 남는다. 이미 적용됐으면 아무것도 바꾸지 않는다.
기존 과제는 lifecycle_stage='ACTIVE', track_type='integrated_poc' (지금까지의 풀코스와 같은 트랙)으로 남는다.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 8

NEW_COLUMNS: dict[str, dict[str, str]] = {
    "projects": {
        "lifecycle_stage": "TEXT NOT NULL DEFAULT 'ACTIVE'",
        "track_type": "TEXT NOT NULL DEFAULT 'integrated_poc'",
        "project_code": "TEXT DEFAULT ''",
        "brief_json": "TEXT DEFAULT '{}'",
    },
}

V07_SCHEMA = """
CREATE TABLE IF NOT EXISTS research_evidences (
    id                       TEXT PRIMARY KEY,
    project_id               TEXT NOT NULL,
    rq_topic                 TEXT NOT NULL DEFAULT '',
    claim_summary            TEXT NOT NULL DEFAULT '',
    quantitative_data        TEXT NOT NULL DEFAULT '',
    source_type              TEXT NOT NULL DEFAULT 'web',
    source_ref               TEXT NOT NULL DEFAULT '',
    evidence_grade           TEXT NOT NULL DEFAULT 'C',
    verified_by_sub_verifier INTEGER NOT NULL DEFAULT 0,
    created_at               TEXT NOT NULL,
    run_id                   TEXT DEFAULT '',
    artifact_id              TEXT DEFAULT '',
    sub_agent                TEXT DEFAULT '',
    source_title             TEXT DEFAULT '',
    verifier_note            TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_evidences_project ON research_evidences(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_evidences_grade ON research_evidences(evidence_grade);
CREATE TABLE IF NOT EXISTS improvement_proposals (
    id                   TEXT PRIMARY KEY,
    bucket               TEXT NOT NULL,
    project_id           TEXT NOT NULL DEFAULT '',
    run_id               TEXT NOT NULL DEFAULT '',
    symptom              TEXT NOT NULL DEFAULT '',
    proposed_action_json TEXT NOT NULL DEFAULT '{}',
    status               TEXT NOT NULL DEFAULT 'proposed',
    created_at           TEXT NOT NULL,
    source               TEXT DEFAULT '',
    decided_at           TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_improvements_status ON improvement_proposals(status, bucket);
CREATE TABLE IF NOT EXISTS golden_cases (
    id                   TEXT PRIMARY KEY,
    project_id           TEXT NOT NULL,
    track_type           TEXT NOT NULL,
    title                TEXT NOT NULL DEFAULT '',
    brief_snapshot_json  TEXT NOT NULL DEFAULT '{}',
    actual_duration_days INTEGER NOT NULL DEFAULT 0,
    key_lessons          TEXT NOT NULL DEFAULT '',
    created_at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_golden_track ON golden_cases(track_type);
CREATE TABLE IF NOT EXISTS slack_names (
    slack_id   TEXT PRIMARY KEY,
    kind       TEXT NOT NULL,
    name       TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_projects_lifecycle ON projects(lifecycle_stage)",
)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def backup_db(db_path: Path) -> Path:
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"{db_path.stem}_before_v0.7_{stamp}.db"
    n = 1
    while target.exists():
        target = backup_dir / f"{db_path.stem}_before_v0.7_{stamp}_{n}.db"
        n += 1
    src = sqlite3.connect(str(db_path), timeout=30)
    dest = sqlite3.connect(str(target))
    try:
        src.backup(dest)
    finally:
        dest.close()
        src.close()
    return target


def ensure_v07_tables(conn: sqlite3.Connection) -> None:
    for stmt in V07_SCHEMA.split(";"):
        if stmt.strip():
            conn.execute(stmt)


def migrate(db_path: Path | str, *, backup: bool = True) -> dict[str, Any]:
    """v0.7 마이그레이션 (v0.6 → v0.62 → v0.7 순서). 이미 적용됐으면 아무것도 바꾸지 않는다."""
    from .db_v62_migration import migrate as migrate_v62

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    migrate_v62(db_path, backup=backup)  # user_version 7 까지 먼저
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
    result: dict[str, Any] = {"db": str(db_path), "from_version": 0, "to_version": SCHEMA_VERSION,
                              "backup": None, "added_columns": [], "created_tables": [], "changed": False}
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
            has_projects = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] if "projects" in _tables(conn) else 0
            if backup and has_projects:
                result["backup"] = str(backup_db(db_path))
            before = _tables(conn)
            ensure_v07_tables(conn)
            result["created_tables"] = sorted(_tables(conn) - before)
            for table, cols in NEW_COLUMNS.items():
                have = _columns(conn, table)
                for name, ddl in cols.items():
                    if name not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                        result["added_columns"].append(f"{table}.{name}")
            for stmt in INDEXES:
                conn.execute(stmt)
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
                                "version": conn.execute("PRAGMA user_version").fetchone()[0]}
        info["missing_columns"] = [f"{t}.{c}" for t, cols in NEW_COLUMNS.items() if t in tables
                                   for c in cols if c not in _columns(conn, t)]
        info["missing_tables"] = [t for t in ("research_evidences", "improvement_proposals", "golden_cases",
                                              "slack_names") if t not in tables]
        if "projects" in tables and "lifecycle_stage" in _columns(conn, "projects"):
            info["projects"] = [
                {"project_id": r[0], "lifecycle_stage": r[1], "track_type": r[2], "project_code": r[3] or ""}
                for r in conn.execute("SELECT project_id, lifecycle_stage, track_type, project_code FROM projects "
                                      "ORDER BY project_id").fetchall()]
        for t in ("research_evidences", "improvement_proposals", "golden_cases"):
            if t in tables:
                info[f"{t}_count"] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return info
    finally:
        conn.close()
