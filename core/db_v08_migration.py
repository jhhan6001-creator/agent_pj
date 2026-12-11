"""v0.8 DB 마이그레이션 (명세서 v0.8 6장 · 7장 Step 1).

- projects.lifecycle_stage : 'INCUBATING'(탐색방) → 'IDEA'(아이디어방) 로 일괄 전환
- user_llm_credentials     : 팀원 개인 API 키 (BYOK, Fernet 암호화 저장)
- user_mcp_tokens          : 팀원별 개인 MCP 토큰 (X-User-Token, 원문 대신 SHA-256 해시만 저장)
- execution_events.billed_to: 비용을 누가 냈는지 ('team' = 팀 공용 키, 이메일 = 그 팀원의 개인 키)

처음 올릴 때(PRAGMA user_version < 9) data/backups/ 에 DB 백업을 먼저 만들고 한 트랜잭션(BEGIN IMMEDIATE)
안에서 끝낸다. 실패하면 ROLLBACK 되어 원래 DB 그대로 남는다. 이미 적용됐으면 아무것도 바꾸지 않는다.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 9

NEW_COLUMNS: dict[str, dict[str, str]] = {
    "execution_events": {"billed_to": "TEXT NOT NULL DEFAULT 'team'"},
}

V08_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_llm_credentials (
    user_email        TEXT NOT NULL,
    provider          TEXT NOT NULL,
    encrypted_api_key TEXT NOT NULL,
    key_last4         TEXT NOT NULL DEFAULT '',
    preferred_model   TEXT NOT NULL DEFAULT '',
    is_active         INTEGER NOT NULL DEFAULT 1,
    last_test_ok      INTEGER,
    last_test_at      TEXT DEFAULT '',
    last_error        TEXT DEFAULT '',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    PRIMARY KEY (user_email, provider)
);
CREATE TABLE IF NOT EXISTS user_mcp_tokens (
    token_id     TEXT PRIMARY KEY,
    user_email   TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE,
    token_prefix TEXT NOT NULL DEFAULT '',
    label        TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    last_used_at TEXT DEFAULT '',
    revoked_at   TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_mcp_tokens_user ON user_mcp_tokens(user_email);
"""

INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_exec_billed ON execution_events(billed_to, created_at)",
)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def backup_db(db_path: Path) -> Path:
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"{db_path.stem}_before_v0.8_{stamp}.db"
    n = 1
    while target.exists():
        target = backup_dir / f"{db_path.stem}_before_v0.8_{stamp}_{n}.db"
        n += 1
    src = sqlite3.connect(str(db_path), timeout=30)
    dest = sqlite3.connect(str(target))
    try:
        src.backup(dest)
    finally:
        dest.close()
        src.close()
    return target


def ensure_v08_tables(conn: sqlite3.Connection) -> None:
    for stmt in V08_SCHEMA.split(";"):
        if stmt.strip():
            conn.execute(stmt)


def migrate(db_path: Path | str, *, backup: bool = True) -> dict[str, Any]:
    """v0.8 마이그레이션 (v0.6 → v0.62 → v0.7 → v0.8 순서). 이미 적용됐으면 아무것도 바꾸지 않는다."""
    from .db_v07_migration import migrate as migrate_v07

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    migrate_v07(db_path, backup=backup)  # user_version 8 까지 먼저
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
    result: dict[str, Any] = {"db": str(db_path), "from_version": 0, "to_version": SCHEMA_VERSION,
                              "backup": None, "added_columns": [], "created_tables": [], "renamed_ideas": 0,
                              "changed": False}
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
            ensure_v08_tables(conn)
            result["created_tables"] = sorted(_tables(conn) - tables)
            for table, cols in NEW_COLUMNS.items():
                if table not in _tables(conn):
                    continue  # execution_events 는 Telemetry 가 처음 만들 때 이 컬럼까지 같이 만든다
                have = _columns(conn, table)
                for name, ddl in cols.items():
                    if name not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                        result["added_columns"].append(f"{table}.{name}")
            if "projects" in tables and "lifecycle_stage" in _columns(conn, "projects"):
                cur = conn.execute("UPDATE projects SET lifecycle_stage = 'IDEA' WHERE lifecycle_stage = 'INCUBATING'")
                result["renamed_ideas"] = cur.rowcount
            if "execution_events" in _tables(conn):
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


def ensure_billed_to(conn: sqlite3.Connection) -> None:
    """Telemetry 가 execution_events 를 v0.8 이후에 처음 만든 경우 billed_to 컬럼을 보충한다."""
    if "execution_events" in _tables(conn) and "billed_to" not in _columns(conn, "execution_events"):
        conn.execute("ALTER TABLE execution_events ADD COLUMN billed_to TEXT NOT NULL DEFAULT 'team'")
        for stmt in INDEXES:
            conn.execute(stmt)


def check(db_path: Path | str) -> dict[str, Any]:
    db_path = Path(db_path)
    if not db_path.exists():
        return {"db": str(db_path), "exists": False}
    conn = sqlite3.connect(str(db_path))
    try:
        tables = _tables(conn)
        info: dict[str, Any] = {"db": str(db_path), "exists": True,
                                "version": conn.execute("PRAGMA user_version").fetchone()[0]}
        info["missing_tables"] = [t for t in ("user_llm_credentials", "user_mcp_tokens") if t not in tables]
        info["missing_columns"] = [f"{t}.{c}" for t, cols in NEW_COLUMNS.items() if t in tables
                                   for c in cols if c not in _columns(conn, t)]
        if "projects" in tables and "lifecycle_stage" in _columns(conn, "projects"):
            rows = conn.execute("SELECT lifecycle_stage, COUNT(*) FROM projects GROUP BY lifecycle_stage").fetchall()
            info["lifecycle_counts"] = {r[0]: r[1] for r in rows}
        if "user_llm_credentials" in tables:
            info["credentials_count"] = conn.execute(
                "SELECT COUNT(*) FROM user_llm_credentials WHERE is_active = 1").fetchone()[0]
        if "user_mcp_tokens" in tables:
            info["mcp_tokens_count"] = conn.execute(
                "SELECT COUNT(*) FROM user_mcp_tokens WHERE revoked_at = ''").fetchone()[0]
        return info
    finally:
        conn.close()
