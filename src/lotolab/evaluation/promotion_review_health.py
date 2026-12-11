"""Auditoria read-only do ledger de revisões de promoção."""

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


def verify_promotion_reviews(path: str | Path) -> dict[str, int | bool]:
    db = Path(path).resolve()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        table = conn.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type='table' AND name='champion_promotion_reviews'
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
            SELECT review_key, result_hash, policy_version, plan_id,
                   challenger_model_id, challenger_model_version,
                   family_evaluation_key, paired_contests, evidence_fingerprint,
                   status, created_at, payload_json, payload_hash
            FROM champion_promotion_reviews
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
            decision_payload = payload["decision"]
            key_payload = {
                "policy_version": payload["policy_version"],
                "plan_id": payload["plan_id"],
                "challenger_model_id": payload["challenger_model_id"],
                "challenger_model_version": payload["challenger_model_version"],
                "family_evaluation_key": payload["family_evaluation_key"],
                "paired_contests": payload["paired_contests"],
                "evidence_fingerprint": payload["evidence_fingerprint"],
            }
            calculated_key = _sha256_text(_canonical_json(key_payload))
            calculated_result = _sha256_text(_canonical_json(decision_payload))
            if (
                calculated_key != str(row["review_key"])
                or calculated_key != str(payload["review_key"])
                or calculated_result != str(row["result_hash"])
                or calculated_result != str(payload["result_hash"])
                or str(payload["policy_version"]) != str(row["policy_version"])
                or str(payload["plan_id"]) != str(row["plan_id"])
                or str(payload["challenger_model_id"]) != str(row["challenger_model_id"])
                or str(payload["challenger_model_version"])
                != str(row["challenger_model_version"])
                or str(payload["family_evaluation_key"])
                != str(row["family_evaluation_key"])
                or int(payload["paired_contests"]) != int(row["paired_contests"])
                or str(payload["evidence_fingerprint"])
                != str(row["evidence_fingerprint"])
                or str(payload["status"]) != str(row["status"])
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
