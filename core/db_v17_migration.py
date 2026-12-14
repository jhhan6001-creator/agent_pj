"""Retire inactive provider metadata without modifying historical research or billing."""
from contextlib import closing
from .db_utils import connect


def retire_provider(path):
    changed = {}
    with closing(connect(path)) as db, db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, column in (
            ("user_llm_credentials", "provider"), ("user_cli_profiles", "engine"),
            ("worker_prefs", "preferred_engine"), ("connect_provider_status", "provider"),
            ("subscription_blocks", "engine"),
        ):
            if table not in tables:
                continue
            action = "UPDATE worker_prefs SET preferred_engine=''" if table == "worker_prefs" else f"DELETE FROM {table}"
            changed[table] = db.execute(
                f"{action} WHERE lower({column}) IN ('gemini','gemini_cli','google')").rowcount
    return changed
