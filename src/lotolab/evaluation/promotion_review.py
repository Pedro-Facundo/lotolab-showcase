"""Ledger append-only das revisões formais de promoção do Shadow Champion."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from lotolab.evaluation.promotion import (
    PromotionDecision,
    PromotionStatus,
    is_review_checkpoint,
)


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


@dataclass(frozen=True, slots=True)
class PromotionReviewRecord:
    review_key: str
    result_hash: str
    policy_version: str
    plan_id: str
    challenger_model_id: str
    challenger_model_version: str
    family_evaluation_key: str
    paired_contests: int
    evidence_fingerprint: str
    status: PromotionStatus
    created_at: datetime
    payload_json: str
    payload_hash: str

    @classmethod
    def from_decision(
        cls,
        decision: PromotionDecision,
        *,
        created_at: datetime | None = None,
    ) -> "PromotionReviewRecord":
        if decision.status not in {
            PromotionStatus.NOT_ELIGIBLE,
            PromotionStatus.ELIGIBLE_FOR_PLAN_CHANGE,
        }:
            raise ValueError("somente checkpoints formais concluídos podem ser registrados")
        if not is_review_checkpoint(decision.paired.paired_contests):
            raise ValueError("revisão não ocorreu em checkpoint pré-registrado")
        if not decision.challenger_model_version:
            raise ValueError("challenger_model_version ausente")
        fingerprint = decision.paired.evidence_fingerprint
        if not fingerprint or len(fingerprint) != 64:
            raise ValueError("evidence_fingerprint ausente/inválido")

        timestamp = created_at or datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            raise ValueError("created_at deve possuir timezone")

        decision_payload = decision.to_dict()
        result_hash = _sha256_text(_canonical_json(decision_payload))
        key_payload = {
            "policy_version": decision.policy_version,
            "plan_id": decision.plan_id,
            "challenger_model_id": decision.challenger_model_id,
            "challenger_model_version": decision.challenger_model_version,
            "family_evaluation_key": decision.family_evaluation_key,
            "paired_contests": decision.paired.paired_contests,
            "evidence_fingerprint": fingerprint,
        }
        review_key = _sha256_text(_canonical_json(key_payload))
        payload = {
            **key_payload,
            "review_key": review_key,
            "result_hash": result_hash,
            "status": decision.status.value,
            "created_at": timestamp.isoformat(),
            "decision": decision_payload,
        }
        payload_json = _canonical_json(payload)
        return cls(
            review_key=review_key,
            result_hash=result_hash,
            policy_version=decision.policy_version,
            plan_id=decision.plan_id,
            challenger_model_id=decision.challenger_model_id,
            challenger_model_version=decision.challenger_model_version,
            family_evaluation_key=decision.family_evaluation_key,
            paired_contests=decision.paired.paired_contests,
            evidence_fingerprint=fingerprint,
            status=decision.status,
            created_at=timestamp,
            payload_json=payload_json,
            payload_hash=_sha256_text(payload_json),
        )

    def verify(self) -> bool:
        if _sha256_text(self.payload_json) != self.payload_hash:
            return False
        try:
            payload = json.loads(self.payload_json)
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
            return (
                _sha256_text(_canonical_json(key_payload))
                == self.review_key
                == payload["review_key"]
                and _sha256_text(_canonical_json(decision_payload))
                == self.result_hash
                == payload["result_hash"]
                and str(payload["status"]) == self.status.value
                and str(payload["created_at"]) == self.created_at.isoformat()
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return False


class PromotionReviewLedger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def initialize(self) -> None:
        conn = sqlite3.connect(self.path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS champion_promotion_reviews (
                    review_key TEXT PRIMARY KEY,
                    result_hash TEXT NOT NULL,
                    policy_version TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    challenger_model_id TEXT NOT NULL,
                    challenger_model_version TEXT NOT NULL,
                    family_evaluation_key TEXT NOT NULL,
                    paired_contests INTEGER NOT NULL CHECK(paired_contests >= 100),
                    evidence_fingerprint TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    FOREIGN KEY(family_evaluation_key)
                        REFERENCES benchmark_suite_evaluations(evaluation_key)
                        ON DELETE RESTRICT
                );

                CREATE INDEX IF NOT EXISTS idx_promotion_reviews_candidate
                    ON champion_promotion_reviews(
                        plan_id, challenger_model_id, challenger_model_version, paired_contests
                    );

                CREATE TRIGGER IF NOT EXISTS champion_promotion_reviews_no_update
                BEFORE UPDATE ON champion_promotion_reviews
                BEGIN
                    SELECT RAISE(ABORT, 'champion promotion review ledger is append-only');
                END;

                CREATE TRIGGER IF NOT EXISTS champion_promotion_reviews_no_delete
                BEFORE DELETE ON champion_promotion_reviews
                BEGIN
                    SELECT RAISE(ABORT, 'champion promotion review ledger is append-only');
                END;
                """
            )
            conn.commit()
        finally:
            conn.close()

    def save(self, record: PromotionReviewRecord) -> bool:
        if not record.verify():
            raise ValueError("registro de revisão de promoção inválido")
        self.initialize()
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            existing = conn.execute(
                "SELECT result_hash FROM champion_promotion_reviews WHERE review_key=?",
                (record.review_key,),
            ).fetchone()
            if existing is not None:
                if str(existing["result_hash"]) != record.result_hash:
                    raise RuntimeError(
                        "mesma evidência de promoção produziu decisão diferente; "
                        "possível não-determinismo ou política não versionada"
                    )
                return False
            conn.execute(
                """
                INSERT INTO champion_promotion_reviews(
                    review_key, result_hash, policy_version, plan_id,
                    challenger_model_id, challenger_model_version,
                    family_evaluation_key, paired_contests, evidence_fingerprint,
                    status, created_at, payload_json, payload_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.review_key,
                    record.result_hash,
                    record.policy_version,
                    record.plan_id,
                    record.challenger_model_id,
                    record.challenger_model_version,
                    record.family_evaluation_key,
                    record.paired_contests,
                    record.evidence_fingerprint,
                    record.status.value,
                    record.created_at.isoformat(),
                    record.payload_json,
                    record.payload_hash,
                ),
            )
            conn.commit()
            return True
        finally:
            conn.close()


def record_formal_promotion_review(
    db_path: str | Path,
    decision: PromotionDecision,
) -> tuple[PromotionReviewRecord, bool]:
    record = PromotionReviewRecord.from_decision(decision)
    stored = PromotionReviewLedger(db_path).save(record)
    return record, stored
