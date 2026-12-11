"""Ledger append-only para experimentos científicos."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from lotolab.experiments.record import ExperimentRecord


class ExperimentLedger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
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
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS experiment_records (
                    payload_hash TEXT PRIMARY KEY,
                    experiment_key TEXT NOT NULL UNIQUE,
                    result_hash TEXT NOT NULL,
                    experiment_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    history_first_contest INTEGER NOT NULL,
                    history_last_contest INTEGER NOT NULL,
                    history_fingerprint TEXT NOT NULL,
                    code_revision TEXT,
                    observations INTEGER NOT NULL CHECK(observations > 0),
                    parameters_json TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    CHECK(history_first_contest > 0),
                    CHECK(history_last_contest >= history_first_contest)
                );

                CREATE INDEX IF NOT EXISTS idx_experiment_model
                    ON experiment_records(model_id, model_version, created_at);
                CREATE INDEX IF NOT EXISTS idx_experiment_history
                    ON experiment_records(history_fingerprint, created_at);

                CREATE TRIGGER IF NOT EXISTS experiment_records_no_update
                BEFORE UPDATE ON experiment_records
                BEGIN
                    SELECT RAISE(ABORT, 'experiment ledger is append-only');
                END;

                CREATE TRIGGER IF NOT EXISTS experiment_records_no_delete
                BEFORE DELETE ON experiment_records
                BEGIN
                    SELECT RAISE(ABORT, 'experiment ledger is append-only');
                END;
                """
            )

    def save(self, record: ExperimentRecord) -> bool:
        if not record.verify():
            raise ValueError("hash do experimento não confere")
        self.initialize()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT result_hash FROM experiment_records WHERE experiment_key = ?",
                (record.experiment_key,),
            ).fetchone()
            if existing is not None:
                if str(existing["result_hash"]) != record.result_hash:
                    raise RuntimeError(
                        "mesma chave de experimento produziu resultado diferente; "
                        "possível não-determinismo ou mudança não versionada"
                    )
                return False

            conn.execute(
                """
                INSERT INTO experiment_records(
                    payload_hash, experiment_key, result_hash, experiment_type,
                    created_at, model_id, model_version,
                    history_first_contest, history_last_contest, history_fingerprint,
                    code_revision, observations, parameters_json, metrics_json, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.payload_hash,
                    record.experiment_key,
                    record.result_hash,
                    record.experiment_type,
                    record.created_at.isoformat(),
                    record.model_id,
                    record.model_version,
                    record.history_first_contest,
                    record.history_last_contest,
                    record.history_fingerprint,
                    record.code_revision,
                    record.observations,
                    json.dumps(record.parameters, ensure_ascii=False, sort_keys=True, allow_nan=False),
                    json.dumps(record.metrics, ensure_ascii=False, sort_keys=True, allow_nan=False),
                    record.payload_json,
                ),
            )
            return True

    def summary(self) -> dict[str, object]:
        self.initialize()
        with self.connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM experiment_records").fetchone()[0])
            rows = conn.execute(
                """
                SELECT model_id, model_version, COUNT(*) experiments,
                       MAX(created_at) last_created
                FROM experiment_records
                GROUP BY model_id, model_version
                ORDER BY model_id, model_version
                """
            ).fetchall()
        return {
            "experiments": total,
            "models": [
                {
                    "model_id": row["model_id"],
                    "model_version": row["model_version"],
                    "experiments": int(row["experiments"]),
                    "last_created": row["last_created"],
                }
                for row in rows
            ],
        }

    def verify_all(self) -> dict[str, int]:
        self.initialize()
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT payload_hash, payload_json FROM experiment_records"
            ).fetchall()
        invalid = 0
        for row in rows:
            digest = hashlib.sha256(str(row["payload_json"]).encode("utf-8")).hexdigest()
            if digest != row["payload_hash"]:
                invalid += 1
        return {"verified": len(rows), "invalid": invalid}


def history_fingerprint(
    db_path: str | Path,
    *,
    start_contest: int | None = None,
    end_contest: int | None = None,
) -> tuple[str, int]:
    """Calcula SHA-256 sobre `contest_number + source_hash` do histórico atual."""
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)

    clauses: list[str] = []
    params: list[int] = []
    if start_contest is not None:
        clauses.append("contest_number >= ?")
        params.append(start_contest)
    if end_contest is not None:
        clauses.append("contest_number <= ?")
        params.append(end_contest)
    where = "" if not clauses else "WHERE " + " AND ".join(clauses)

    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        rows = conn.execute(
            f"SELECT contest_number, source_hash FROM draws {where} ORDER BY contest_number",
            params,
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        raise ValueError("histórico vazio para fingerprint")
    payload = "".join(f"{int(row['contest_number'])}:{row['source_hash']}\n" for row in rows)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest(), len(rows)
