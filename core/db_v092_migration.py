"""v0.92 DB 마이그레이션: 서버 호스팅 「내 AI 연결」 프로필 표 + 「내 AI 연결」 영역 Claude 정리.

- user_cli_profiles : 팀원별 서버 격리 CLI 프로필 상태 (codex / gemini 만)
- worker_prefs.preferred_engine = 'claude' → '' (자동)
- user_llm_credentials 의 anthropic 개인 키 → is_active = 0 (행은 지우지 않는다)

처음 올릴 때(PRAGMA user_version < 12) data/backups/ 에 DB 백업을 먼저 만들고 한 트랜잭션 안에서 끝낸다.
이미 적용됐으면 아무것도 바꾸지 않는다. v0.9 (user_version 11) 까지 먼저 올린다.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .db_v085_migration import backup_db
from .db_v09_migration import migrate as migrate_v09

SCHEMA_VERSION = 12
TABLES = ("user_cli_profiles",)
STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS user_cli_profiles (
        user_email       TEXT NOT NULL,
        engine           TEXT NOT NULL CHECK (engine IN ('codex', 'gemini')),
        profile_hash     TEXT NOT NULL,
        status           TEXT NOT NULL DEFAULT 'disconnected',
        account_hint     TEXT NOT NULL DEFAULT '',
        last_verified_at TEXT NOT NULL DEFAULT '',
        last_used_at     TEXT NOT NULL DEFAULT '',
        last_error       TEXT NOT NULL DEFAULT '',
        updated_at       TEXT NOT NULL,
        PRIMARY KEY (user_email, engine)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_cli_profiles_status ON user_cli_profiles(status)",
)
CLEANUP = (
    "UPDATE worker_prefs SET preferred_engine = '' WHERE preferred_engine = 'claude'",
    "UPDATE user_llm_credentials SET is_active = 0 WHERE provider = 'anthropic'",
)


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def migrate(db_path: Path | str, *, backup: bool = True) -> dict[str, Any]:
    db_path = Path(db_path)
    migrate_v09(db_path, backup=backup)
    with closing(sqlite3.connect(db_path, timeout=30, isolation_level=None)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        result: dict[str, Any] = {"db": str(db_path), "from_version": version, "to_version": max(version, SCHEMA_VERSION),
                                  "changed": version < SCHEMA_VERSION, "backup": None, "cleaned": {}}
        if result["changed"]:
            tables = _tables(conn)
            if backup and "projects" in tables and conn.execute("SELECT 1 FROM projects LIMIT 1").fetchone():
                result["backup"] = str(backup_db(db_path, version="0.92"))
            for statement in STATEMENTS:
                conn.execute(statement)
            for statement, table in zip(CLEANUP, ("worker_prefs", "user_llm_credentials")):
                if table in tables:
                    result["cleaned"][table] = conn.execute(statement).rowcount
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
        return result


def check(db_path: Path | str) -> dict[str, Any]:
    db_path = Path(db_path)
    if not db_path.exists():
        return {"db": str(db_path), "exists": False}
    with closing(sqlite3.connect(db_path)) as conn:
        tables = _tables(conn)
        out: dict[str, Any] = {"db": str(db_path), "version": conn.execute("PRAGMA user_version").fetchone()[0],
                               "missing_tables": sorted(set(TABLES) - tables)}
        if "user_cli_profiles" in tables:
            out["expired_profiles"] = conn.execute(
                "SELECT COUNT(*) FROM user_cli_profiles WHERE status = 'expired'").fetchone()[0]
        return out
