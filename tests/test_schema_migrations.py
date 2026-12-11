import sqlite3

import pytest

from lotolab.storage.migrations import Migration, database_schema_version, migrate_database
from lotolab.storage.schema import (
    SCHEMA_VERSION,
    SchemaMigrationRequired,
    SchemaTooNewError,
)
from lotolab.storage.sqlite import SQLiteStore


def _legacy_v1(path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            INSERT INTO schema_meta(key, value) VALUES('schema_version', '1');

            CREATE TABLE draws (
                contest_number INTEGER PRIMARY KEY,
                draw_date TEXT NOT NULL,
                accumulated INTEGER,
                revenue TEXT,
                special_indicator INTEGER,
                source_url TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                captured_at TEXT NOT NULL
            );
            CREATE TABLE draw_numbers (
                contest_number INTEGER NOT NULL,
                number INTEGER NOT NULL,
                sorted_position INTEGER NOT NULL,
                draw_position INTEGER,
                PRIMARY KEY (contest_number, number)
            );
            CREATE TABLE prize_tiers (
                contest_number INTEGER NOT NULL,
                hits INTEGER NOT NULL,
                winners INTEGER NOT NULL,
                prize TEXT,
                PRIMARY KEY (contest_number, hits)
            );
            CREATE TABLE source_revisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contest_number INTEGER NOT NULL,
                source_hash TEXT NOT NULL,
                source_url TEXT NOT NULL,
                captured_at TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                UNIQUE (contest_number, source_hash)
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def test_fresh_database_is_created_at_current_schema(tmp_path) -> None:
    db = tmp_path / "fresh.db"
    SQLiteStore(db).initialize()

    assert database_schema_version(db) == SCHEMA_VERSION == 2
    conn = sqlite3.connect(db)
    try:
        row = conn.execute(
            "SELECT description FROM schema_migrations WHERE version=2"
        ).fetchone()
    finally:
        conn.close()
    assert row == ("fresh schema baseline",)


def test_v1_database_requires_explicit_migration_then_initializes(tmp_path) -> None:
    db = tmp_path / "legacy.db"
    _legacy_v1(db)

    with pytest.raises(SchemaMigrationRequired, match="execute migração controlada"):
        SQLiteStore(db).initialize()

    applied = migrate_database(db, code_revision="upgrade-test")
    assert applied == (2,)
    assert database_schema_version(db) == 2

    SQLiteStore(db).initialize()
    conn = sqlite3.connect(db)
    try:
        row = conn.execute(
            "SELECT description, code_revision FROM schema_migrations WHERE version=2"
        ).fetchone()
    finally:
        conn.close()
    assert row == ("adicionar trilha de auditoria de migrações", "upgrade-test")


def test_newer_database_is_refused(tmp_path) -> None:
    db = tmp_path / "future.db"
    conn = sqlite3.connect(db)
    try:
        conn.execute("CREATE TABLE schema_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO schema_meta VALUES('schema_version', '999')")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(SchemaTooNewError, match="mais novo"):
        SQLiteStore(db).initialize()


def test_failed_migration_rolls_back_schema_version(tmp_path, monkeypatch) -> None:
    db = tmp_path / "rollback.db"
    _legacy_v1(db)

    import lotolab.storage.migrations as migrations

    def fail(conn):
        conn.execute("CREATE TABLE should_rollback(value TEXT)")
        raise RuntimeError("falha simulada")

    monkeypatch.setitem(
        migrations.MIGRATIONS,
        2,
        Migration(2, "falha simulada", fail),
    )

    with pytest.raises(RuntimeError, match="falha simulada"):
        migrate_database(db, code_revision="broken")

    assert database_schema_version(db) == 1
    conn = sqlite3.connect(db)
    try:
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='should_rollback'"
        ).fetchone()
    finally:
        conn.close()
    assert table is None
