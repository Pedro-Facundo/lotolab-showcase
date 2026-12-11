"""Auditoria read-only das avaliações familiares de Benchmark Suites."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path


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


def verify_suite_family_evaluations(path: str | Path) -> dict[str, int | bool]:
    """Recalcula hashes e campos semânticos sem escrever no SQLite."""
    db = Path(path).resolve()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        table = conn.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type='table' AND name='benchmark_suite_evaluations'
            """
        ).fetchone()
        if table is None:
            return {
                "present": False,
                "verified": 0,
                "invalid_hashes": 0,
                "invalid_semantics": 0,
            }

        rows = conn.execute(
            """
            SELECT evaluation_key, result_hash, evaluator_version,
                   suite_run_key, alpha, verdict, created_at,
                   payload_json, payload_hash
            FROM benchmark_suite_evaluations
            """
        ).fetchall()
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
            key_payload = {
                "evaluator_version": payload["evaluator_version"],
                "suite_run_key": payload["suite_run_key"],
                "alpha": payload["alpha"],
            }
            result_payload = {
                "verdict": payload["verdict"],
                "best_case_id": payload["best_case_id"],
                "holm_significant_cases": payload["holm_significant_cases"],
                "method": payload["method"],
                "cases": payload["cases"],
            }
            calculated_key = _sha256_text(_canonical_json(key_payload))
            calculated_result = _sha256_text(_canonical_json(result_payload))
            if (
                calculated_key != str(row["evaluation_key"])
                or calculated_key != str(payload["evaluation_key"])
                or calculated_result != str(row["result_hash"])
                or calculated_result != str(payload["result_hash"])
                or str(payload["evaluator_version"]) != str(row["evaluator_version"])
                or str(payload["suite_run_key"]) != str(row["suite_run_key"])
                or float(payload["alpha"]) != float(row["alpha"])
                or str(payload["verdict"]) != str(row["verdict"])
                or str(payload["created_at"]) != str(row["created_at"])
            ):
                invalid_semantics += 1
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            invalid_semantics += 1

    return {
        "present": True,
        "verified": len(rows),
        "invalid_hashes": invalid_hashes,
        "invalid_semantics": invalid_semantics,
    }
