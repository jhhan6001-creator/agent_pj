"""v1.7.1 personal Connect model preferences (SQLite schema v13)."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .db_v085_migration import backup_db
from .db_v092_migration import migrate as migrate_v092

SCHEMA_VERSION = 13
COLUMNS = {
    "gpt_model": "TEXT NOT NULL DEFAULT 'gpt-5.5'",
    "gpt_effort": "TEXT NOT NULL DEFAULT 'medium' CHECK (gpt_effort IN ('low','medium','high'))",
    "claude_model": "TEXT NOT NULL DEFAULT 'claude-sonnet-5-5'",
    "claude_effort": "TEXT NOT NULL DEFAULT 'medium' CHECK (claude_effort IN ('low','medium','high'))",
}


def migrate(db_path: Path | str, *, backup: bool = True) -> dict[str, Any]:
    db_path = Path(db_path)
    migrate_v092(db_path, backup=backup)
    with closing(sqlite3.connect(db_path, timeout=30, isolation_level=None)) as conn:
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        result: dict[str, Any] = {"db": str(db_path), "from_version": version,
                                  "to_version": max(version, SCHEMA_VERSION),
                                  "changed": version < SCHEMA_VERSION, "backup": None,
                                  "added_columns": []}
        if version < SCHEMA_VERSION:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "worker_prefs" not in tables:
                raise RuntimeError("worker_prefs table is missing after v0.92 migration")
            if backup and "projects" in tables and conn.execute("SELECT 1 FROM projects LIMIT 1").fetchone():
                result["backup"] = str(backup_db(db_path, version="1.7.1"))
            existing = {row[1] for row in conn.execute("PRAGMA table_info(worker_prefs)")}
            for name, definition in COLUMNS.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE worker_prefs ADD COLUMN {name} {definition}")
                    result["added_columns"].append(name)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
        return result


def check(db_path: Path | str) -> dict[str, Any]:
    db_path = Path(db_path)
    if not db_path.exists():
        return {"db": str(db_path), "exists": False}
    with closing(sqlite3.connect(db_path)) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        columns = {row[1] for row in conn.execute("PRAGMA table_info(worker_prefs)")}
    return {"db": str(db_path), "exists": True, "version": version,
            "missing_columns": sorted(set(COLUMNS) - columns)}
