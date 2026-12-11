"""Ledger SQLite append-only do Shadow Mode.

A previsão congelada nunca é atualizada. A conferência posterior entra em tabela
separada, preservando evidência prospectiva e trilha de auditoria.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from lotolab.shadow.record import FrozenPrediction, PredictionEvaluation


class ShadowLedger:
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
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS shadow_predictions (
                    payload_hash TEXT PRIMARY KEY,
                    target_contest INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    training_end_contest INTEGER NOT NULL,
                    model_id TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    numbers_json TEXT NOT NULL,
                    scores_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    UNIQUE(target_contest, model_id, model_version),
                    CHECK(target_contest > training_end_contest)
                );

                CREATE TABLE IF NOT EXISTS shadow_evaluations (
                    prediction_hash TEXT PRIMARY KEY,
                    evaluated_at TEXT NOT NULL,
                    actual_numbers_json TEXT NOT NULL,
                    hits INTEGER NOT NULL CHECK(hits BETWEEN 5 AND 15),
                    FOREIGN KEY(prediction_hash)
                        REFERENCES shadow_predictions(payload_hash)
                        ON DELETE RESTRICT
                );

                CREATE INDEX IF NOT EXISTS idx_shadow_target
                    ON shadow_predictions(target_contest, model_id);
                """
            )

    @staticmethod
    def _storage_model_id(prediction: FrozenPrediction) -> str:
        """Separa experimentos manuais da identidade oficial do plano.

        Previsões produzidas por CompetitionPlan carregam `competition_role` e
        mantêm o model_id original. Registros manuais recebem namespace `manual:`
        somente na chave de armazenamento, sem alterar o payload assinado.
        """
        if prediction.metadata.get("competition_role"):
            return prediction.model_id
        return f"manual:{prediction.model_id}"

    def freeze(self, prediction: FrozenPrediction) -> bool:
        if not prediction.verify():
            raise ValueError("hash da previsão congelada não confere")
        self.initialize()
        storage_model_id = self._storage_model_id(prediction)
        with self.connect() as conn:
            before = conn.total_changes
            conn.execute(
                """
                INSERT OR IGNORE INTO shadow_predictions(
                    payload_hash, target_contest, created_at, training_end_contest,
                    model_id, model_version, numbers_json, scores_json,
                    metadata_json, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    prediction.payload_hash,
                    prediction.target_contest,
                    prediction.created_at.isoformat(),
                    prediction.training_end_contest,
                    storage_model_id,
                    prediction.model_version,
                    json.dumps(prediction.numbers),
                    json.dumps(prediction.scores, sort_keys=True),
                    json.dumps(prediction.metadata, ensure_ascii=False, sort_keys=True),
                    prediction.payload_json,
                ),
            )
            changed = conn.total_changes > before
            if not changed:
                existing = conn.execute(
                    """
                    SELECT payload_hash FROM shadow_predictions
                    WHERE target_contest = ? AND model_id = ? AND model_version = ?
                    """,
                    (
                        prediction.target_contest,
                        storage_model_id,
                        prediction.model_version,
                    ),
                ).fetchone()
                if existing is None:
                    return False
                if existing["payload_hash"] != prediction.payload_hash:
                    raise RuntimeError(
                        "já existe previsão diferente para concurso/modelo/versão; "
                        "registro congelado não pode ser substituído"
                    )
            return changed

    def existing_official_prediction(
        self,
        *,
        target_contest: int,
        model_id: str,
        model_version: str,
    ) -> dict[str, object] | None:
        """Retorna identidade congelada oficial sem considerar namespace manual."""
        self.initialize()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT payload_hash, created_at, training_end_contest, metadata_json
                FROM shadow_predictions
                WHERE target_contest = ? AND model_id = ? AND model_version = ?
                """,
                (target_contest, model_id, model_version),
            ).fetchone()
        if row is None:
            return None
        try:
            metadata = json.loads(str(row["metadata_json"]))
        except json.JSONDecodeError as exc:
            raise RuntimeError("metadata de previsão congelada inválida") from exc
        if not isinstance(metadata, dict):
            raise RuntimeError("metadata de previsão congelada não é objeto")
        return {
            "payload_hash": str(row["payload_hash"]),
            "created_at": str(row["created_at"]),
            "training_end_contest": int(row["training_end_contest"]),
            "metadata": metadata,
        }

    def evaluate(
        self,
        *,
        prediction_hash: str,
        actual_numbers: tuple[int, ...],
        evaluated_at: datetime,
    ) -> PredictionEvaluation:
        self.initialize()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT numbers_json FROM shadow_predictions WHERE payload_hash = ?",
                (prediction_hash,),
            ).fetchone()
            if row is None:
                raise KeyError("previsão congelada não encontrada")
            predicted = tuple(int(n) for n in json.loads(row["numbers_json"]))
            actual = tuple(sorted(int(n) for n in actual_numbers))
            hits = len(set(predicted) & set(actual))
            evaluation = PredictionEvaluation(
                prediction_hash=prediction_hash,
                evaluated_at=evaluated_at,
                actual_numbers=actual,
                hits=hits,
            )
            conn.execute(
                """
                INSERT INTO shadow_evaluations(
                    prediction_hash, evaluated_at, actual_numbers_json, hits
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(prediction_hash) DO NOTHING
                """,
                (
                    evaluation.prediction_hash,
                    evaluation.evaluated_at.isoformat(),
                    json.dumps(evaluation.actual_numbers),
                    evaluation.hits,
                ),
            )
            existing = conn.execute(
                "SELECT actual_numbers_json, hits FROM shadow_evaluations WHERE prediction_hash = ?",
                (prediction_hash,),
            ).fetchone()
            if tuple(json.loads(existing["actual_numbers_json"])) != evaluation.actual_numbers:
                raise RuntimeError("avaliação já existe com resultado diferente")
            return evaluation

    def pending_hashes(self, target_contest: int) -> tuple[str, ...]:
        self.initialize()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT p.payload_hash
                FROM shadow_predictions p
                LEFT JOIN shadow_evaluations e ON e.prediction_hash = p.payload_hash
                WHERE p.target_contest = ? AND e.prediction_hash IS NULL
                ORDER BY p.model_id, p.model_version
                """,
                (target_contest,),
            ).fetchall()
        return tuple(str(row["payload_hash"]) for row in rows)

    def pending_targets(self, *, up_to_contest: int | None = None) -> tuple[int, ...]:
        self.initialize()
        params: tuple[object, ...] = () if up_to_contest is None else (up_to_contest,)
        upper = "" if up_to_contest is None else "AND p.target_contest <= ?"
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT DISTINCT p.target_contest
                FROM shadow_predictions p
                LEFT JOIN shadow_evaluations e ON e.prediction_hash = p.payload_hash
                WHERE e.prediction_hash IS NULL {upper}
                ORDER BY p.target_contest
                """,
                params,
            ).fetchall()
        return tuple(int(row["target_contest"]) for row in rows)

    def evaluate_pending(
        self,
        *,
        target_contest: int,
        actual_numbers: tuple[int, ...],
        evaluated_at: datetime,
    ) -> tuple[PredictionEvaluation, ...]:
        return tuple(
            self.evaluate(
                prediction_hash=prediction_hash,
                actual_numbers=actual_numbers,
                evaluated_at=evaluated_at,
            )
            for prediction_hash in self.pending_hashes(target_contest)
        )

    def summary(self, model_id: str | None = None) -> dict[str, object]:
        self.initialize()
        where = "" if model_id is None else "WHERE p.model_id = ?"
        params: tuple[object, ...] = () if model_id is None else (model_id,)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT p.model_id, p.model_version, e.hits
                FROM shadow_predictions p
                LEFT JOIN shadow_evaluations e ON e.prediction_hash = p.payload_hash
                {where}
                ORDER BY p.target_contest
                """,
                params,
            ).fetchall()
        evaluated = [int(row["hits"]) for row in rows if row["hits"] is not None]
        return {
            "predictions": len(rows),
            "evaluated": len(evaluated),
            "pending": len(rows) - len(evaluated),
            "mean_hits": (sum(evaluated) / len(evaluated) if evaluated else None),
            "hit_counts": {
                hits: evaluated.count(hits) for hits in sorted(set(evaluated))
            },
        }
