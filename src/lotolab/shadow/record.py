"""Registros imutáveis de previsão prospectiva do Shadow Mode."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from lotolab.models.base import Prediction


@dataclass(frozen=True, slots=True)
class FrozenPrediction:
    target_contest: int
    created_at: datetime
    training_end_contest: int
    model_id: str
    model_version: str
    numbers: tuple[int, ...]
    scores: dict[int, float]
    metadata: dict[str, Any]
    payload_json: str
    payload_hash: str

    @classmethod
    def create(
        cls,
        *,
        target_contest: int,
        created_at: datetime,
        training_end_contest: int,
        prediction: Prediction,
    ) -> "FrozenPrediction":
        if target_contest <= training_end_contest:
            raise ValueError("concurso alvo deve ser posterior ao cutoff de treino")
        if created_at.tzinfo is None:
            raise ValueError("created_at deve possuir timezone")

        payload = {
            "target_contest": target_contest,
            "created_at": created_at.isoformat(),
            "training_end_contest": training_end_contest,
            "model_id": prediction.model_id,
            "model_version": prediction.model_version,
            "numbers": list(prediction.numbers),
            "scores": {str(k): prediction.scores[k] for k in sorted(prediction.scores)},
            "metadata": prediction.metadata,
        }
        payload_json = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        return cls(
            target_contest=target_contest,
            created_at=created_at,
            training_end_contest=training_end_contest,
            model_id=prediction.model_id,
            model_version=prediction.model_version,
            numbers=prediction.numbers,
            scores=dict(prediction.scores),
            metadata=dict(prediction.metadata),
            payload_json=payload_json,
            payload_hash=payload_hash,
        )

    def verify(self) -> bool:
        return hashlib.sha256(self.payload_json.encode("utf-8")).hexdigest() == self.payload_hash


@dataclass(frozen=True, slots=True)
class PredictionEvaluation:
    prediction_hash: str
    evaluated_at: datetime
    actual_numbers: tuple[int, ...]
    hits: int

    def __post_init__(self) -> None:
        if len(self.prediction_hash) != 64:
            raise ValueError("prediction_hash deve ser SHA-256")
        if self.evaluated_at.tzinfo is None:
            raise ValueError("evaluated_at deve possuir timezone")
        if len(self.actual_numbers) != 15 or len(set(self.actual_numbers)) != 15:
            raise ValueError("resultado deve possuir 15 dezenas únicas")
        if any(n < 1 or n > 25 for n in self.actual_numbers):
            raise ValueError("resultado contém dezena fora de 1..25")
        if not 5 <= self.hits <= 15:
            raise ValueError("hits fora do intervalo possível da Lotofácil")
