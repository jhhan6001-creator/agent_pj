"""v0.6 SQLite 마이그레이션 (명세서 v0.6 3장).

    python -m core.db_v6_migration            # data/blackboard.db 를 v0.6 구조로 올린다 (여러 번 실행해도 안전)
    python -m core.db_v6_migration --check    # 바꾸지 않고 현재 상태만 보기

- 신규 테이블: users / team_activity_logs / milestones_and_meetings / rag_catalog
  (+ 운영용 project_flags: 과제 비공개 표시, share_links: 부분 공유 링크)
- 기존 artifacts 테이블에 sub_category / visibility 컬럼 추가 (기존 행은 그대로, 기본값만 채움)
- 처음 올릴 때(PRAGMA user_version < 6) data/backups/ 에 DB 백업을 먼저 만든다.
- 여러 프로세스(본체 + MCP 서버 9개)가 동시에 켜져도 BEGIN IMMEDIATE 잠금으로 한 번만 실행된다.

Blackboard / OpsStore 를 열 때 자동으로 호출되므로 따로 실행하지 않아도 된다.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 6

V6_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    email          TEXT PRIMARY KEY,
    slack_user_id  TEXT NOT NULL DEFAULT '',
    display_name   TEXT NOT NULL DEFAULT '',
    discipline     TEXT NOT NULL DEFAULT 'planner',
    role           TEXT NOT NULL DEFAULT 'member',
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_slack ON users(slack_user_id);
CREATE TABLE IF NOT EXISTS team_activity_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    slack_user_id  TEXT NOT NULL DEFAULT '',
    user_name      TEXT NOT NULL DEFAULT '',
    discipline     TEXT NOT NULL DEFAULT '',
    project_id     TEXT NOT NULL DEFAULT '',
    channel_name   TEXT NOT NULL DEFAULT '',
    action_type    TEXT NOT NULL DEFAULT 'message',
    summary        TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_time ON team_activity_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_activity_user ON team_activity_logs(slack_user_id, created_at);
CREATE TABLE IF NOT EXISTS milestones_and_meetings (
    id               TEXT PRIMARY KEY,
    item_type        TEXT NOT NULL,
    project_id       TEXT NOT NULL DEFAULT '',
    title            TEXT NOT NULL,
    owner_discipline TEXT NOT NULL DEFAULT '',
    attendees_json   TEXT NOT NULL DEFAULT '[]',
    due_date         TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL DEFAULT 'open',
    agenda_or_notes  TEXT NOT NULL DEFAULT '',
    source           TEXT NOT NULL DEFAULT 'manual',
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mm_project ON milestones_and_meetings(project_id, item_type, status);
CREATE TABLE IF NOT EXISTS rag_catalog (
    doc_id       TEXT PRIMARY KEY,
    tier         TEXT NOT NULL,
    category     TEXT NOT NULL DEFAULT 'other',
    project_id   TEXT NOT NULL DEFAULT '',
    domain       TEXT NOT NULL DEFAULT 'general',
    source_file  TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active',
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    hit_count    INTEGER NOT NULL DEFAULT 0,
    updated_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rag_catalog_cat ON rag_catalog(tier, category);
CREATE TABLE IF NOT EXISTS project_flags (
    project_id  TEXT PRIMARY KEY,
    is_private  INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS share_links (
    token          TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    artifact_ids   TEXT NOT NULL DEFAULT '[]',
    project_id     TEXT NOT NULL DEFAULT '',
    html_path      TEXT NOT NULL,
    md_path        TEXT NOT NULL DEFAULT '',
    created_by     TEXT NOT NULL DEFAULT '',
    removed_lines  INTEGER NOT NULL DEFAULT 0,
    expires_at     TEXT NOT NULL,
    revoked        INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL
);
"""

# 기존 artifacts 테이블에 추가할 컬럼
ARTIFACT_COLUMNS = {
    "sub_category": "TEXT NOT NULL DEFAULT ''",
    "visibility": "TEXT NOT NULL DEFAULT 'team'",
}

# 에이전트 산출물 종류 → 기본 세부 분류
DEFAULT_SUB_CATEGORY = {
    "research": "tech_research", "business": "business_case", "prd": "prd", "hw": "circuit_review",
    "fw": "firmware_review", "me": "mechanical_review", "wbs": "wbs_plan", "ppt": "exec_ppt",
}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _has_user_tables(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()
    return bool(row and row[0])


def backup_db(db_path: Path) -> Path:
    """sqlite3 온라인 백업 API 로 사본을 만든다 (WAL 에 있는 최신 내용까지 포함).
    잠금을 쥔 마이그레이션 연결과 별도의 읽기 연결로 복사한다."""
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"{db_path.stem}_before_v0.6_{stamp}.db"
    n = 1
    while target.exists():
        target = backup_dir / f"{db_path.stem}_before_v0.6_{stamp}_{n}.db"
        n += 1
    src = sqlite3.connect(str(db_path), timeout=30)
    dest = sqlite3.connect(str(target))
    try:
        src.backup(dest)
    finally:
        dest.close()
        src.close()
    return target


def migrate(db_path: Path | str, *, backup: bool = True) -> dict[str, Any]:
    """v0.6 마이그레이션. 이미 적용됐으면 아무것도 바꾸지 않는다. 결과 요약 dict 를 돌려준다."""
    from .blackboard import _SCHEMA as BLACKBOARD_SCHEMA  # artifacts 테이블이 없으면 먼저 만든다

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    existed = db_path.exists() and db_path.stat().st_size > 0
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
    result: dict[str, Any] = {"db": str(db_path), "from_version": 0, "to_version": SCHEMA_VERSION,
                              "backup": None, "added_columns": [], "backfilled": 0, "changed": False}
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        result["from_version"] = version
        if version >= SCHEMA_VERSION:
            return result
        conn.execute("BEGIN IMMEDIATE")  # 다른 프로세스가 동시에 올리지 못하게 잠금
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version >= SCHEMA_VERSION:  # 기다리는 사이 다른 프로세스가 끝냄
                conn.execute("COMMIT")
                result["from_version"] = version
                return result
            if backup and existed and _has_user_tables(conn):
                result["backup"] = str(backup_db(db_path))
            for stmt in BLACKBOARD_SCHEMA.split(";") + V6_SCHEMA.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            cols = _columns(conn, "artifacts")
            for name, ddl in ARTIFACT_COLUMNS.items():
                if name not in cols:
                    conn.execute(f"ALTER TABLE artifacts ADD COLUMN {name} {ddl}")
                    result["added_columns"].append(name)
            for art_type, sub in DEFAULT_SUB_CATEGORY.items():
                cur = conn.execute("UPDATE artifacts SET sub_category = ? WHERE artifact_type = ? AND sub_category = ''",
                                   (sub, art_type))
                result["backfilled"] += cur.rowcount or 0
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
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        counts = {}
        for t in ("projects", "artifacts", "users", "team_activity_logs", "milestones_and_meetings", "rag_catalog"):
            if t in tables:
                counts[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return {"db": str(db_path), "exists": True, "version": conn.execute("PRAGMA user_version").fetchone()[0],
                "artifact_columns": sorted(_columns(conn, "artifacts")) if "artifacts" in tables else [],
                "rows": counts}
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from core.config import load_settings

    p = argparse.ArgumentParser(description="rd-ax-core v0.6 DB 마이그레이션")
    p.add_argument("--env", default=None)
    p.add_argument("--check", action="store_true", help="바꾸지 않고 현재 상태만 출력")
    args = p.parse_args(argv)
    settings = load_settings(args.env)
    if args.check:
        info = check(settings.db_path)
        for k, v in info.items():
            print(f"{k}: {v}")
        return 0
    res = migrate(settings.db_path)
    if not res["changed"]:
        print(f"✅ 이미 v0.6 구조입니다 ({res['db']})")
    else:
        print(f"✅ v0.6 마이그레이션 완료: {res['db']}")
        if res["backup"]:
            print(f"   백업: {res['backup']}")
        if res["added_columns"]:
            print(f"   artifacts 컬럼 추가: {', '.join(res['added_columns'])} (기존 {res['backfilled']}건 분류 채움)")
    for k, v in check(settings.db_path).get("rows", {}).items():
        print(f"   {k}: {v}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
