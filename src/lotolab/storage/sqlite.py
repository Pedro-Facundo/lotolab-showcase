"""Persistência SQLite da LotoLab.

O banco guarda o estado atual de cada concurso e também revisões brutas imutáveis
identificadas por SHA-256. Isso permite detectar correções posteriores da fonte sem
perder a trilha de auditoria.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from lotolab.domain import Draw
from lotolab.storage.migrations import read_schema_version
from lotolab.storage.schema import (
    SCHEMA_VERSION,
    SchemaError,
    SchemaMigrationRequired,
    SchemaTooNewError,
)


LATEST_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL,
    description TEXT NOT NULL,
    code_revision TEXT
);

CREATE TABLE IF NOT EXISTS draws (
    contest_number INTEGER PRIMARY KEY,
    draw_date TEXT NOT NULL,
    accumulated INTEGER,
    revenue TEXT,
    special_indicator INTEGER,
    source_url TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    captured_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS draw_numbers (
    contest_number INTEGER NOT NULL,
    number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 25),
    sorted_position INTEGER NOT NULL CHECK(sorted_position BETWEEN 1 AND 15),
    draw_position INTEGER,
    PRIMARY KEY (contest_number, number),
    UNIQUE (contest_number, sorted_position),
    FOREIGN KEY (contest_number) REFERENCES draws(contest_number)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS prize_tiers (
    contest_number INTEGER NOT NULL,
    hits INTEGER NOT NULL CHECK(hits BETWEEN 11 AND 15),
    winners INTEGER NOT NULL CHECK(winners >= 0),
    prize TEXT,
    PRIMARY KEY (contest_number, hits),
    FOREIGN KEY (contest_number) REFERENCES draws(contest_number)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS source_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contest_number INTEGER NOT NULL,
    source_hash TEXT NOT NULL,
    source_url TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    UNIQUE (contest_number, source_hash)
);

CREATE INDEX IF NOT EXISTS idx_draws_date
    ON draws(draw_date);
CREATE INDEX IF NOT EXISTS idx_revisions_contest
    ON source_revisions(contest_number, captured_at);
"""


class SQLiteStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.connect() as conn:
            current = read_schema_version(conn)
            if current is None:
                tables = {
                    str(row[0])
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                    if str(row[0]) != "sqlite_sequence"
                }
                if tables:
                    raise SchemaError(
                        "banco possui tabelas mas não possui schema_version reconhecível"
                    )
                conn.executescript(LATEST_SCHEMA_SQL)
                now = datetime.now(timezone.utc).isoformat()
                conn.execute(
                    "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
                conn.execute(
                    """
                    INSERT INTO schema_migrations(version, applied_at, description, code_revision)
                    VALUES (?, ?, ?, NULL)
                    """,
                    (SCHEMA_VERSION, now, "fresh schema baseline"),
                )
                return

            if current > SCHEMA_VERSION:
                raise SchemaTooNewError(
                    f"banco schema={current} é mais novo que software schema={SCHEMA_VERSION}"
                )
            if current < SCHEMA_VERSION:
                raise SchemaMigrationRequired(
                    f"banco schema={current}; software requer schema={SCHEMA_VERSION}; "
                    "execute migração controlada antes de usar"
                )

            # Mesma versão: CREATE IF NOT EXISTS apenas repara objetos auxiliares
            # esperados pela versão atual, sem alterar o número do schema.
            conn.executescript(LATEST_SCHEMA_SQL)

    def save_draw(self, draw: Draw) -> bool:
        """Persiste um concurso.

        Retorna True quando o estado atual foi inserido/alterado. Uma nova captura
        com o mesmo hash é idempotente e retorna False.
        """
        with self.connect() as conn:
            current = conn.execute(
                "SELECT source_hash FROM draws WHERE contest_number = ?",
                (draw.contest_number,),
            ).fetchone()

            conn.execute(
                """
                INSERT OR IGNORE INTO source_revisions(
                    contest_number, source_hash, source_url, captured_at, payload_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    draw.contest_number,
                    draw.source_hash,
                    draw.source_url,
                    draw.captured_at.isoformat(),
                    draw.raw_payload,
                ),
            )

            if current is not None and current["source_hash"] == draw.source_hash:
                return False

            conn.execute(
                """
                INSERT INTO draws(
                    contest_number, draw_date, accumulated, revenue,
                    special_indicator, source_url, source_hash, captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(contest_number) DO UPDATE SET
                    draw_date = excluded.draw_date,
                    accumulated = excluded.accumulated,
                    revenue = excluded.revenue,
                    special_indicator = excluded.special_indicator,
                    source_url = excluded.source_url,
                    source_hash = excluded.source_hash,
                    captured_at = excluded.captured_at
                """,
                (
                    draw.contest_number,
                    draw.draw_date.isoformat(),
                    None if draw.accumulated is None else int(draw.accumulated),
                    None if draw.revenue is None else str(draw.revenue),
                    draw.special_indicator,
                    draw.source_url,
                    draw.source_hash,
                    draw.captured_at.isoformat(),
                ),
            )

            conn.execute(
                "DELETE FROM draw_numbers WHERE contest_number = ?",
                (draw.contest_number,),
            )
            draw_positions = (
                {number: pos for pos, number in enumerate(draw.draw_order, start=1)}
                if draw.draw_order is not None
                else {}
            )
            conn.executemany(
                """
                INSERT INTO draw_numbers(
                    contest_number, number, sorted_position, draw_position
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        draw.contest_number,
                        number,
                        sorted_position,
                        draw_positions.get(number),
                    )
                    for sorted_position, number in enumerate(draw.numbers, start=1)
                ],
            )

            conn.execute(
                "DELETE FROM prize_tiers WHERE contest_number = ?",
                (draw.contest_number,),
            )
            conn.executemany(
                """
                INSERT INTO prize_tiers(contest_number, hits, winners, prize)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        draw.contest_number,
                        tier.hits,
                        tier.winners,
                        None if tier.prize is None else str(tier.prize),
                    )
                    for tier in draw.prize_tiers
                ],
            )
            return True

    def latest_contest_number(self) -> int | None:
        with self.connect() as conn:
            row = conn.execute("SELECT MAX(contest_number) AS n FROM draws").fetchone()
            return None if row is None or row["n"] is None else int(row["n"])

    def contest_numbers(self, start: int, end: int) -> set[int]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT contest_number FROM draws
                WHERE contest_number BETWEEN ? AND ?
                """,
                (start, end),
            ).fetchall()
            return {int(row["contest_number"]) for row in rows}

    def missing_contests(self, start: int, end: int) -> list[int]:
        present = self.contest_numbers(start, end)
        return [n for n in range(start, end + 1) if n not in present]

    def revision_count(self, contest_number: int) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM source_revisions WHERE contest_number = ?",
                (contest_number,),
            ).fetchone()
            return int(row["n"])

    def stats(self) -> dict[str, int | None]:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       MIN(contest_number) AS first_contest,
                       MAX(contest_number) AS last_contest
                FROM draws
                """
            ).fetchone()
            revisions = conn.execute(
                "SELECT COUNT(*) AS total FROM source_revisions"
            ).fetchone()
            return {
                "total": int(row["total"]),
                "first_contest": row["first_contest"],
                "last_contest": row["last_contest"],
                "revisions": int(revisions["total"]),
            }
