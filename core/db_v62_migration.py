"""v0.62 DB 마이그레이션 (명세서 v0.62 3.1 / 3.3 / 4.3).

- projects        : is_test, latest_run_id, latest_intent, latest_run_status, latest_run_updated_at
- rag_catalog     : is_test
- execution_events: is_test
- learned_rules   : evidence_count, source_run_id  (+ 옛 상태값 pending → proposed)

처음 올릴 때(PRAGMA user_version < 7) data/backups/ 에 DB 백업을 먼저 만들고, 한 트랜잭션(BEGIN IMMEDIATE)
안에서 컬럼 추가 + 백필을 끝낸다. 중간에 실패하면 ROLLBACK 되어 원래 DB 그대로 남는다. 이미 적용됐으면 아무것도
바꾸지 않는다. 데이터는 지우지 않는다 (테스트 과제는 is_test=1 로 표시만).

백필:
- project_id 가 실제 Slack 채널 ID(^[CGD][A-Z0-9]{8,}$)가 아니면서 test/mock/demo/sample 을 포함 → is_test=1
- rag_catalog 의 source_file 이 rf-demo.* 이거나 테스트 과제 문서 → is_test=1
- execution_events 는 그 과제의 is_test 를 따른다
- projects.latest_* 는 pipeline_runs 의 가장 최근 실행으로 1회 복구 (running 으로 남은 것은 interrupted)

Qdrant 페이로드의 is_test 는 rd_rag 서버만 Qdrant 폴더를 열 수 있으므로 migrate_v062.py 가
rd_rag.apply_test_flags 도구를 불러 따로 맞춘다 (search_knowledge 는 카탈로그 기준으로도 한 번 더 거른다).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 7

NEW_COLUMNS: dict[str, dict[str, str]] = {
    "projects": {
        "is_test": "INTEGER NOT NULL DEFAULT 0",
        "latest_run_id": "TEXT DEFAULT ''",
        "latest_intent": "TEXT DEFAULT ''",
        "latest_run_status": "TEXT DEFAULT ''",
        "latest_run_updated_at": "TEXT DEFAULT ''",
    },
    "rag_catalog": {"is_test": "INTEGER NOT NULL DEFAULT 0"},
    "execution_events": {"is_test": "INTEGER NOT NULL DEFAULT 0"},
    "learned_rules": {
        "evidence_count": "INTEGER NOT NULL DEFAULT 1",
        "source_run_id": "TEXT DEFAULT ''",
    },
}

# pipeline_runs.status → projects.latest_run_status (표준값)
RUN_STATUS_MAP = {
    "running": "interrupted",   # 예전 프로세스가 죽으면서 남은 실행
    "gate": "waiting_approval",
    "error": "failed",
    "blocked": "failed",
    "completed": "completed",
    "direct": "completed",
    "cancelled": "cancelled",
    "interrupted": "interrupted",
}

INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_projects_is_test ON projects(is_test)",
    "CREATE INDEX IF NOT EXISTS idx_rag_catalog_is_test ON rag_catalog(is_test)",
)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def backup_db(db_path: Path) -> Path:
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"{db_path.stem}_before_v0.62_{stamp}.db"
    n = 1
    while target.exists():
        target = backup_dir / f"{db_path.stem}_before_v0.62_{stamp}_{n}.db"
        n += 1
    src = sqlite3.connect(str(db_path), timeout=30)
    dest = sqlite3.connect(str(target))
    try:
        src.backup(dest)
    finally:
        dest.close()
        src.close()
    return target


def _ensure_tables(conn: sqlite3.Connection) -> None:
    """새 DB 이거나 일부 테이블이 아직 없으면 먼저 만든다 (각 모듈의 CREATE 문 재사용)."""
    from .blackboard import _SCHEMA as BB_SCHEMA
    from .db_v6_migration import V6_SCHEMA
    from .telemetry import _SCHEMA as TEL_SCHEMA

    for stmt in (BB_SCHEMA + ";" + TEL_SCHEMA + ";" + V6_SCHEMA).split(";"):
        if stmt.strip():
            conn.execute(stmt)


def backfill(conn: sqlite3.Connection) -> dict[str, int]:
    """테스트 표시 + latest_* 복구. 여러 번 돌려도 결과가 같다."""
    from .blackboard import is_test_project, is_test_source

    out = {"test_projects": 0, "test_rag_docs": 0, "test_events": 0, "latest_restored": 0, "rules_renamed": 0}
    tables = _tables(conn)
    test_ids: set[str] = set()
    if "projects" in tables:
        for (pid,) in conn.execute("SELECT project_id FROM projects").fetchall():
            if is_test_project(pid, use_env=False):
                test_ids.add(pid)
                out["test_projects"] += conn.execute(
                    "UPDATE projects SET is_test = 1 WHERE project_id = ? AND is_test = 0", (pid,)).rowcount or 0
    if "rag_catalog" in tables:
        for doc_id, pid, src in conn.execute("SELECT doc_id, project_id, source_file FROM rag_catalog").fetchall():
            if pid in test_ids or is_test_source(src, pid):
                out["test_rag_docs"] += conn.execute(
                    "UPDATE rag_catalog SET is_test = 1 WHERE doc_id = ? AND is_test = 0", (doc_id,)).rowcount or 0
    if "execution_events" in tables:
        ev_pids = {r[0] for r in conn.execute("SELECT DISTINCT project_id FROM execution_events").fetchall()}
        for pid in ev_pids:
            if pid in test_ids or is_test_project(pid, use_env=False):
                out["test_events"] += conn.execute(
                    "UPDATE execution_events SET is_test = 1 WHERE project_id = ? AND is_test = 0", (pid,)).rowcount or 0
    if "projects" in tables and "pipeline_runs" in tables:
        rows = conn.execute("SELECT project_id FROM projects WHERE COALESCE(latest_run_id, '') = ''").fetchall()
        for (pid,) in rows:
            run = conn.execute(
                "SELECT run_id, intent, status, started_at, finished_at FROM pipeline_runs WHERE project_id = ? "
                "ORDER BY started_at DESC, rowid DESC LIMIT 1", (pid,)).fetchone()
            if not run:
                continue
            run_id, intent, status, started, finished = run
            last_ev = None
            if "execution_events" in tables:
                last_ev = conn.execute("SELECT MAX(created_at) FROM execution_events WHERE run_id = ?",
                                       (run_id,)).fetchone()[0]
            updated = finished or last_ev or started or ""
            conn.execute(
                "UPDATE projects SET latest_run_id = ?, latest_intent = ?, latest_run_status = ?, "
                "latest_run_updated_at = ? WHERE project_id = ?",
                (run_id, (intent or "")[:120], RUN_STATUS_MAP.get(status, status or ""), updated, pid))
            out["latest_restored"] += 1
        # 예전 프로세스가 죽으면서 running 으로 남은 실행 기록도 interrupted 로 정리
        conn.execute("UPDATE pipeline_runs SET status = 'interrupted', finished_at = COALESCE(finished_at, ?) "
                     "WHERE status = 'running'", (datetime.now(timezone.utc).isoformat(),))
    if "learned_rules" in tables:
        out["rules_renamed"] = conn.execute(
            "UPDATE learned_rules SET status = 'proposed' WHERE status = 'pending'").rowcount or 0
    return out


def migrate(db_path: Path | str, *, backup: bool = True) -> dict[str, Any]:
    """v0.62 마이그레이션. 이미 적용됐으면 아무것도 바꾸지 않는다."""
    from .db_v6_migration import migrate as migrate_v6

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    migrate_v6(db_path, backup=backup)  # v0.6 단계가 먼저 (user_version 6)
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
    result: dict[str, Any] = {"db": str(db_path), "from_version": 0, "to_version": SCHEMA_VERSION,
                              "backup": None, "added_columns": [], "backfill": {}, "changed": False}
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
            has_rows = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
                                    "AND name NOT LIKE 'sqlite_%'").fetchone()[0]
            if backup and has_rows:
                result["backup"] = str(backup_db(db_path))
            _ensure_tables(conn)
            for table, cols in NEW_COLUMNS.items():
                have = _columns(conn, table)
                for name, ddl in cols.items():
                    if name not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                        result["added_columns"].append(f"{table}.{name}")
            for stmt in INDEXES:
                conn.execute(stmt)
            result["backfill"] = backfill(conn)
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
        missing = [f"{t}.{c}" for t, cols in NEW_COLUMNS.items() if t in tables
                   for c in cols if c not in _columns(conn, t)]
        info["missing_columns"] = missing
        if "projects" in tables and "is_test" in _columns(conn, "projects"):
            info["projects"] = [
                {"project_id": r[0], "is_test": r[1], "latest_run_status": r[2] or "", "latest_run_id": r[3] or ""}
                for r in conn.execute("SELECT project_id, is_test, latest_run_status, latest_run_id FROM projects "
                                      "ORDER BY is_test, project_id").fetchall()]
        if "rag_catalog" in tables and "is_test" in _columns(conn, "rag_catalog"):
            info["rag_test_docs"] = conn.execute("SELECT COUNT(*) FROM rag_catalog WHERE is_test = 1").fetchone()[0]
            info["rag_docs"] = conn.execute("SELECT COUNT(*) FROM rag_catalog").fetchone()[0]
        return info
    finally:
        conn.close()
