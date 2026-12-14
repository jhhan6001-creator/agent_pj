import sqlite3

import pytest

from core.db_v13_migration import check, migrate
from core.db_v085_migration import migrate as migrate_v085


def test_v13_adds_connect_model_preferences_and_preserves_existing_worker_settings(tmp_path):
    db = tmp_path / "blackboard.db"
    migrate_v085(db, backup=False)
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO worker_prefs(user_email,preferred_engine,enabled,updated_at) "
                     "VALUES('member@example.test','codex',0,'before')")

    result = migrate(db, backup=False)
    assert result["changed"]
    assert result["added_columns"] == ["gpt_model", "gpt_effort", "claude_model", "claude_effort"]
    assert check(db)["missing_columns"] == []
    with sqlite3.connect(db) as conn:
        row = conn.execute("SELECT preferred_engine,enabled,gpt_model,gpt_effort,claude_model,claude_effort "
                           "FROM worker_prefs WHERE user_email='member@example.test'").fetchone()
        assert row == ("codex", 0, "gpt-5.5", "medium", "claude-sonnet-5-5", "medium")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE worker_prefs SET claude_effort='xhigh' WHERE user_email='member@example.test'")
    assert not migrate(db, backup=False)["changed"]
