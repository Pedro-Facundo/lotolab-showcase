"""Contratos comuns para modelos e baselines da LotoLab."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Sequence


@dataclass(frozen=True, slots=True)
class Prediction:
    model_id: str
    model_version: str
    numbers: tuple[int, ...]
    scores: dict[int, float] = field(default_factory=dict)
    metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if len(self.numbers) != 15 or len(set(self.numbers)) != 15:
            raise ValueError("prediction deve conter exatamente 15 dezenas únicas")
        if any(n < 1 or n > 25 for n in self.numbers):
            raise ValueError("prediction contém dezena fora de 1..25")
        if tuple(sorted(self.numbers)) != self.numbers:
            raise ValueError("prediction.numbers deve estar ordenado")


class PredictiveModel(Protocol):
    model_id: str
    model_version: str

    def predict(self, history: Sequence[tuple[int, ...]], *, seed: int | None = None) -> Prediction:
        """Gera previsão usando exclusivamente `history` anterior ao alvo."""
        ...
