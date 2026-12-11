"""Slack 스레드 과제와 폴더 브릿지의 상태를 저장한다."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from .db_v085_migration import backup_db, migrate as migrate_v085

SCHEMA_VERSION = 11
COLUMNS = ("main_channel_id", "thread_ts", "canvas_id")
STATEMENTS = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_projects_slack_thread "
    "ON projects(main_channel_id, thread_ts) WHERE main_channel_id <> '' AND thread_ts <> ''",
    """CREATE TABLE IF NOT EXISTS slack_thread_messages (
        channel TEXT NOT NULL, ts TEXT NOT NULL, thread_ts TEXT NOT NULL,
        user_id TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(channel, ts)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_slack_thread_messages ON slack_thread_messages(channel, thread_ts, ts)",
    """CREATE TABLE IF NOT EXISTS slack_thread_reactions (
        channel TEXT NOT NULL, ts TEXT NOT NULL, reaction TEXT NOT NULL, PRIMARY KEY(channel, ts, reaction)
    )""",
    """CREATE TABLE IF NOT EXISTS slack_bridge_files (
        file_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, path TEXT NOT NULL, name TEXT NOT NULL,
        size INTEGER NOT NULL, added_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS slack_bridge_uploads (
        destination TEXT NOT NULL, digest TEXT NOT NULL, owner TEXT NOT NULL, created_at TEXT NOT NULL,
        project_id TEXT NOT NULL DEFAULT '', file_id TEXT NOT NULL DEFAULT '', summary_ts TEXT NOT NULL DEFAULT '',
        indexed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(destination, digest)
    )""",
)
TABLES = ("slack_thread_messages", "slack_thread_reactions", "slack_bridge_files", "slack_bridge_uploads")


def migrate(db_path: Path | str, *, backup: bool = True) -> dict:
    db_path = Path(db_path)
    migrate_v085(db_path, backup=backup)
    with closing(sqlite3.connect(db_path, timeout=30, isolation_level=None)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        result = {"db": str(db_path), "from_version": version, "changed": version < SCHEMA_VERSION, "backup": None}
        if result["changed"]:
            if backup and conn.execute("SELECT 1 FROM projects LIMIT 1").fetchone():
                result["backup"] = str(backup_db(db_path, version="0.9"))
            columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
            for column in COLUMNS:
                if column not in columns:
                    conn.execute(f"ALTER TABLE projects ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            for statement in STATEMENTS:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
        return result


def check(db_path: Path | str) -> dict:
    db_path = Path(db_path)
    if not db_path.exists():
        return {"db": str(db_path), "exists": False}
    with closing(sqlite3.connect(db_path)) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {"db": str(db_path), "version": conn.execute("PRAGMA user_version").fetchone()[0],
                "missing_columns": sorted(set(COLUMNS) - columns), "missing_tables": sorted(set(TABLES) - tables)}
