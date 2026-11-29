"""Migration 6 (multi-user foundation) on a version 5 database. All rows here are SYNTHETIC."""
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
SCHEMA = ROOT / "schema.sql"


def apply_through(conn, last_version):
    """Runs migrations 1..last_version in order, the way the app does, including callable steps."""
    import migrations

    for version in range(1, last_version + 1):
        for statement in migrations.MIGRATIONS[version]:
            if callable(statement):
                statement(conn)
            else:
                conn.execute(statement)
    conn.execute(f"PRAGMA user_version = {last_version}")
    conn.commit()


def version_five_database(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA.read_text())
    apply_through(conn, 5)
    conn.execute(
        "INSERT INTO film_reviews (created_at, mode, context, frame_count, feedback, report_json, discipline) "
        "VALUES ('2026-09-01T10:00:00', 'upload', 'SYNTHETIC context', 4, 'SYNTHETIC feedback', ?, 'bjj')",
        (json.dumps({"discipline": "bjj", "technical_findings": [], "drills": []}),),
    )
    conn.execute(
        "INSERT INTO film_reviews (created_at, mode, frame_count, feedback, discipline) "
        "VALUES ('2026-08-01T10:00:00', 'upload', 4, 'SYNTHETIC feedback only', 'mma')"
    )
    conn.execute(
        "INSERT INTO videos (owner, storage_name, display_name, mime, size_bytes, duration_seconds, sha256, "
        "created_at, expires_at) VALUES ('owner', 'synthetic_clip.mp4', 'synthetic.mp4', 'video/mp4', 10, 4.0, "
        "'00', '2026-09-01T10:00:00+00:00', '2026-09-08T10:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO drill_practice (drill_key, drill_name, practiced_on, note, created_at) "
        "VALUES ('bjj|Guard retention|synthetic', 'Synthetic drill', '2026-09-02', 'SYNTHETIC note', '2026-09-02')"
    )
    conn.execute(
        "INSERT INTO auth_sessions (session_hash, owner, created_at, expires_at) "
        "VALUES ('0000synthetic', 'owner', '2026-09-01T10:00:00+00:00', '2026-09-01T22:00:00+00:00')"
    )
    conn.commit()
    return conn


TABLES = ("film_reviews", "videos", "drill_practice", "auth_sessions")


def counts(conn):
    return {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLES}


def feedback_fingerprint(conn):
    rows = conn.execute("SELECT review_id, feedback, COALESCE(report_json, '') FROM film_reviews ORDER BY review_id")
    return hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest()


def test_upgrade_keeps_every_row_and_attaches_it_to_the_operator(tmp_path):
    from migrations import migrate

    conn = version_five_database(tmp_path / "v5.db")
    before_counts = counts(conn)
    before_fingerprint = feedback_fingerprint(conn)

    assert migrate(conn) == 6
    assert counts(conn) == before_counts
    assert feedback_fingerprint(conn) == before_fingerprint
    for table in TABLES:
        nulls = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id IS NULL").fetchone()[0]
        assert nulls == 0, table
        owners = {row[0] for row in conn.execute(f"SELECT DISTINCT user_id FROM {table}")}
        assert owners == {1}, table


def test_the_operator_becomes_a_legacy_user_without_a_password(tmp_path):
    from migrations import migrate

    conn = version_five_database(tmp_path / "v5.db")
    migrate(conn)
    row = conn.execute("SELECT id, email, password_hash, is_legacy FROM users WHERE id = 1").fetchone()
    assert row[0] == 1
    assert row[1] is None
    assert row[2] is None
    assert row[3] == 1


def test_the_operator_gets_one_default_athlete_profile(tmp_path):
    from migrations import migrate

    conn = version_five_database(tmp_path / "v5.db")
    migrate(conn)
    assert conn.execute("SELECT COUNT(*) FROM athletes WHERE user_id = 1").fetchone()[0] == 1


def test_a_second_migrate_run_changes_nothing(tmp_path):
    from migrations import migrate

    conn = version_five_database(tmp_path / "v5.db")
    migrate(conn)
    before = counts(conn)
    migrate(conn)
    assert counts(conn) == before
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM athletes").fetchone()[0] == 1


def test_a_failed_upgrade_rolls_back_and_leaves_version_five(tmp_path):
    from migrations import migrate

    conn = version_five_database(tmp_path / "v5.db")
    # A trigger makes the ownership backfill fail partway through, the way a real fault would.
    conn.execute(
        "CREATE TRIGGER fail_backfill BEFORE UPDATE OF user_id ON film_reviews "
        "BEGIN SELECT RAISE(ABORT, 'simulated fault during migration 6'); END"
    )
    conn.commit()
    with pytest.raises(sqlite3.DatabaseError):
        migrate(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
    film_columns = {row[1] for row in conn.execute("PRAGMA table_info(film_reviews)")}
    assert "user_id" not in film_columns
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone() is None
    assert counts(conn) == counts(version_five_database(tmp_path / "v5_again.db"))


def test_the_integrity_check_flags_a_personal_row_without_an_owner(tmp_path):
    import analytics
    from migrations import migrate

    conn = version_five_database(tmp_path / "v5.db")
    migrate(conn)
    assert analytics.integrity_problems(conn) == []
    conn.execute("INSERT INTO film_reviews (created_at, mode, frame_count, feedback) "
                 "VALUES ('2026-10-01T10:00:00', 'upload', 4, 'SYNTHETIC orphan')")
    conn.commit()
    assert any("no owner" in problem for problem in analytics.integrity_problems(conn))
