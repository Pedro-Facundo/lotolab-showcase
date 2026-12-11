"""Ledger append-only para diagnósticos e benchmarks pré-registrados."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from lotolab.research.plan import PLAN_ID, PLAN_VERSION, research_plan_v1_fingerprint


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _validate_sha256(value: str, *, name: str) -> None:
    if len(value) != 64:
        raise ValueError(f"{name} deve ser SHA-256")
    try:
        int(value, 16)
    except ValueError as exc:
        raise ValueError(f"{name} deve ser hexadecimal") from exc


@dataclass(frozen=True, slots=True)
class ResearchRecord:
    experiment_type: str
    created_at: datetime
    plan_id: str
    plan_version: str
    plan_fingerprint: str
    history_first_contest: int
    history_last_contest: int
    history_fingerprint: str
    code_revision: str | None
    parameters: dict[str, Any]
    result: dict[str, Any]
    experiment_key: str
    result_hash: str
    payload_json: str
    payload_hash: str

    @classmethod
    def create(
        cls,
        *,
        experiment_type: str,
        history_first_contest: int,
        history_last_contest: int,
        history_fingerprint: str,
        parameters: Mapping[str, Any],
        result: Mapping[str, Any],
        code_revision: str | None = None,
        created_at: datetime | None = None,
    ) -> "ResearchRecord":
        if not experiment_type:
            raise ValueError("experiment_type é obrigatório")
        if history_first_contest <= 0 or history_last_contest < history_first_contest:
            raise ValueError("faixa histórica inválida")
        _validate_sha256(history_fingerprint, name="history_fingerprint")

        timestamp = created_at or datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            raise ValueError("created_at deve possuir timezone")

        # A representação persistida é JSON. Normalizar aqui evita que tuplas
        # Python e listas JSON representem semanticamente a mesma coisa com tipos
        # diferentes durante a verificação posterior.
        parameters_dict = json.loads(_canonical_json(dict(parameters)))
        result_dict = json.loads(_canonical_json(dict(result)))
        plan_sha = research_plan_v1_fingerprint()
        identity = {
            "experiment_type": experiment_type,
            "plan": {
                "id": PLAN_ID,
                "version": PLAN_VERSION,
                "fingerprint_sha256": plan_sha,
            },
            "history": {
                "first_contest": history_first_contest,
                "last_contest": history_last_contest,
                "fingerprint_sha256": history_fingerprint,
            },
            "code_revision": code_revision,
            "parameters": parameters_dict,
        }
        experiment_key = _sha256_text(_canonical_json(identity))
        result_hash = _sha256_text(_canonical_json(result_dict))
        payload = {
            **identity,
            "experiment_key": experiment_key,
            "result_hash": result_hash,
            "created_at": timestamp.isoformat(),
            "result": result_dict,
        }
        payload_json = _canonical_json(payload)
        return cls(
            experiment_type=experiment_type,
            created_at=timestamp,
            plan_id=PLAN_ID,
            plan_version=PLAN_VERSION,
            plan_fingerprint=plan_sha,
            history_first_contest=history_first_contest,
            history_last_contest=history_last_contest,
            history_fingerprint=history_fingerprint,
            code_revision=code_revision,
            parameters=parameters_dict,
            result=result_dict,
            experiment_key=experiment_key,
            result_hash=result_hash,
            payload_json=payload_json,
            payload_hash=_sha256_text(payload_json),
        )

    def verify(self) -> bool:
        if _sha256_text(self.payload_json) != self.payload_hash:
            return False
        try:
            payload = json.loads(self.payload_json)
            identity = {
                "experiment_type": payload["experiment_type"],
                "plan": payload["plan"],
                "history": payload["history"],
                "code_revision": payload.get("code_revision"),
                "parameters": payload["parameters"],
            }
            calculated_key = _sha256_text(_canonical_json(identity))
            calculated_result = _sha256_text(_canonical_json(payload["result"]))
            history = payload["history"]
            plan = payload["plan"]
            return (
                calculated_key == self.experiment_key == payload["experiment_key"]
                and calculated_result == self.result_hash == payload["result_hash"]
                and str(payload["experiment_type"]) == self.experiment_type
                and str(plan["id"]) == self.plan_id
                and str(plan["version"]) == self.plan_version
                and str(plan["fingerprint_sha256"]) == self.plan_fingerprint
                and int(history["first_contest"]) == self.history_first_contest
                and int(history["last_contest"]) == self.history_last_contest
                and str(history["fingerprint_sha256"]) == self.history_fingerprint
                and payload.get("code_revision") == self.code_revision
                and payload["parameters"] == self.parameters
                and payload["result"] == self.result
                and str(payload["created_at"]) == self.created_at.isoformat()
                and self.plan_fingerprint == research_plan_v1_fingerprint()
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return False


class ResearchLedger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS research_records (
                    payload_hash TEXT PRIMARY KEY,
                    experiment_key TEXT NOT NULL UNIQUE,
                    result_hash TEXT NOT NULL,
                    experiment_type TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    plan_version TEXT NOT NULL,
                    plan_fingerprint TEXT NOT NULL,
                    history_first_contest INTEGER NOT NULL,
                    history_last_contest INTEGER NOT NULL,
                    history_fingerprint TEXT NOT NULL,
                    code_revision TEXT,
                    parameters_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    CHECK(history_first_contest > 0),
                    CHECK(history_last_contest >= history_first_contest)
                );

                CREATE INDEX IF NOT EXISTS idx_research_records_type
                    ON research_records(experiment_type, created_at);
                CREATE INDEX IF NOT EXISTS idx_research_records_history
                    ON research_records(history_fingerprint, created_at);

                CREATE TRIGGER IF NOT EXISTS research_records_no_update
                BEFORE UPDATE ON research_records
                BEGIN
                    SELECT RAISE(ABORT, 'research ledger is append-only');
                END;

                CREATE TRIGGER IF NOT EXISTS research_records_no_delete
                BEFORE DELETE ON research_records
                BEGIN
                    SELECT RAISE(ABORT, 'research ledger is append-only');
                END;
                """
            )
            conn.commit()
        finally:
            conn.close()

    def save(self, record: ResearchRecord) -> bool:
        if not record.verify():
            raise ValueError("hash ou semântica do research record não confere")
        self.initialize()
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            existing = conn.execute(
                "SELECT result_hash FROM research_records WHERE experiment_key = ?",
                (record.experiment_key,),
            ).fetchone()
            if existing is not None:
                if str(existing["result_hash"]) != record.result_hash:
                    raise RuntimeError(
                        "mesma chave de pesquisa produziu resultado diferente; "
                        "possível não-determinismo ou mudança não versionada"
                    )
                return False
            conn.execute(
                """
                INSERT INTO research_records(
                    payload_hash, experiment_key, result_hash, experiment_type,
                    created_at, plan_id, plan_version, plan_fingerprint,
                    history_first_contest, history_last_contest, history_fingerprint,
                    code_revision, parameters_json, result_json, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.payload_hash,
                    record.experiment_key,
                    record.result_hash,
                    record.experiment_type,
                    record.created_at.isoformat(),
                    record.plan_id,
                    record.plan_version,
                    record.plan_fingerprint,
                    record.history_first_contest,
                    record.history_last_contest,
                    record.history_fingerprint,
                    record.code_revision,
                    _canonical_json(record.parameters),
                    _canonical_json(record.result),
                    record.payload_json,
                ),
            )
            conn.commit()
            return True
        finally:
            conn.close()


def verify_research_records(path: str | Path) -> dict[str, int]:
    db = Path(path).resolve()
    if not db.is_file():
        raise FileNotFoundError(db)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_records'"
        ).fetchone()
        if table is None:
            return {"verified": 0, "invalid_hashes": 0, "invalid_semantics": 0}
        rows = conn.execute("SELECT * FROM research_records").fetchall()
    finally:
        conn.close()

    invalid_hashes = 0
    invalid_semantics = 0
    for row in rows:
        payload_json = str(row["payload_json"])
        if _sha256_text(payload_json) != str(row["payload_hash"]):
            invalid_hashes += 1
            continue
        try:
            payload = json.loads(payload_json)
            identity = {
                "experiment_type": payload["experiment_type"],
                "plan": payload["plan"],
                "history": payload["history"],
                "code_revision": payload.get("code_revision"),
                "parameters": payload["parameters"],
            }
            key = _sha256_text(_canonical_json(identity))
            result_hash = _sha256_text(_canonical_json(payload["result"]))
            history = payload["history"]
            plan = payload["plan"]
            if (
                key != str(row["experiment_key"])
                or key != str(payload["experiment_key"])
                or result_hash != str(row["result_hash"])
                or result_hash != str(payload["result_hash"])
                or str(payload["experiment_type"]) != str(row["experiment_type"])
                or str(payload["created_at"]) != str(row["created_at"])
                or str(plan["id"]) != str(row["plan_id"])
                or str(plan["version"]) != str(row["plan_version"])
                or str(plan["fingerprint_sha256"]) != str(row["plan_fingerprint"])
                or str(plan["fingerprint_sha256"]) != research_plan_v1_fingerprint()
                or int(history["first_contest"]) != int(row["history_first_contest"])
                or int(history["last_contest"]) != int(row["history_last_contest"])
                or str(history["fingerprint_sha256"]) != str(row["history_fingerprint"])
                or payload.get("code_revision") != row["code_revision"]
                or payload["parameters"] != json.loads(str(row["parameters_json"]))
                or payload["result"] != json.loads(str(row["result_json"]))
            ):
                invalid_semantics += 1
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            invalid_semantics += 1
    return {
        "verified": len(rows),
        "invalid_hashes": invalid_hashes,
        "invalid_semantics": invalid_semantics,
    }
