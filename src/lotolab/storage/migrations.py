"""Migrações transacionais do SQLite operacional.

Migrações são aplicadas em ordem e cada versão só é marcada depois que a função
correspondente conclui dentro da mesma transação.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from lotolab.storage.schema import SCHEMA_VERSION, SchemaError, SchemaTooNewError


MigrationFn = Callable[[sqlite3.Connection], None]


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    description: str
    apply: MigrationFn


def _migration_2(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL,
            description TEXT NOT NULL,
            code_revision TEXT
        )
        """
    )


MIGRATIONS: dict[int, Migration] = {
    2: Migration(2, "adicionar trilha de auditoria de migrações", _migration_2),
}


def read_schema_version(conn: sqlite3.Connection) -> int | None:
    table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'"
    ).fetchone()
    if table is None:
        return None
    row = conn.execute(
        "SELECT value FROM schema_meta WHERE key='schema_version'"
    ).fetchone()
    if row is None:
        return None
    try:
        return int(row[0])
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"schema_version inválida: {row[0]!r}") from exc


def database_schema_version(path: str | Path) -> int | None:
    db = Path(path)
    if not db.is_file():
        raise FileNotFoundError(db)
    conn = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    try:
        return read_schema_version(conn)
    finally:
        conn.close()


def migrate_database(
    path: str | Path,
    *,
    code_revision: str | None = None,
    target_version: int = SCHEMA_VERSION,
) -> tuple[int, ...]:
    """Migra banco existente até `target_version`.

    Não cria banco do zero. Fresh install continua responsabilidade do initializer.
    """
    db = Path(path)
    if not db.is_file():
        raise FileNotFoundError(db)
    if target_version > SCHEMA_VERSION:
        raise SchemaError(
            f"target_version={target_version} excede versão suportada {SCHEMA_VERSION}"
        )

    conn = sqlite3.connect(db)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        current = read_schema_version(conn)
        if current is None:
            raise SchemaError("banco existente não possui schema_version reconhecível")
        if current > SCHEMA_VERSION:
            raise SchemaTooNewError(
                f"banco schema={current} é mais novo que software schema={SCHEMA_VERSION}"
            )
        if current > target_version:
            raise SchemaError(
                f"downgrade de schema não suportado: atual={current}, alvo={target_version}"
            )

        applied: list[int] = []
        conn.execute("BEGIN IMMEDIATE")
        try:
            for version in range(current + 1, target_version + 1):
                migration = MIGRATIONS.get(version)
                if migration is None:
                    raise SchemaError(f"migração ausente para versão {version}")
                migration.apply(conn)
                now = datetime.now(timezone.utc).isoformat()
                # A própria migração v2 cria a tabela antes deste insert.
                conn.execute(
                    """
                    INSERT INTO schema_migrations(version, applied_at, description, code_revision)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(version) DO NOTHING
                    """,
                    (version, now, migration.description, code_revision),
                )
                conn.execute(
                    "UPDATE schema_meta SET value=? WHERE key='schema_version'",
                    (str(version),),
                )
                applied.append(version)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return tuple(applied)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Schema/migrações SQLite da LotoLab")
    parser.add_argument("--db", type=Path, default=Path("data/lotolab.db"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    migrate = sub.add_parser("migrate")
    migrate.add_argument("--code-revision", required=True)
    args = parser.parse_args(argv)

    try:
        before = database_schema_version(args.db)
        if args.command == "status":
            print(
                json.dumps(
                    {
                        "database_schema": before,
                        "software_schema": SCHEMA_VERSION,
                        "migration_required": before is not None and before < SCHEMA_VERSION,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0 if before is not None and before <= SCHEMA_VERSION else 2

        applied = migrate_database(
            args.db,
            code_revision=args.code_revision,
        )
        after = database_schema_version(args.db)
        print(
            json.dumps(
                {
                    "before": before,
                    "after": after,
                    "software_schema": SCHEMA_VERSION,
                    "applied": list(applied),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if after == SCHEMA_VERSION else 2
    except (FileNotFoundError, SchemaError, sqlite3.DatabaseError) as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
