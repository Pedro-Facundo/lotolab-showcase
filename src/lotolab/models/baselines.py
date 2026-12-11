"""Baselines determinísticos/reprodutíveis para comparação científica."""

from __future__ import annotations

import random
from collections import Counter
from typing import Sequence

from lotolab.models.base import Prediction


class UniformRandomModel:
    model_id = "uniform_random"
    model_version = "1.0.0"

    def predict(self, history: Sequence[tuple[int, ...]], *, seed: int | None = None) -> Prediction:
        rng = random.Random(seed)
        numbers = tuple(sorted(rng.sample(range(1, 26), 15)))
        return Prediction(
            model_id=self.model_id,
            model_version=self.model_version,
            numbers=numbers,
            metadata={"seed": seed, "kind": "baseline"},
        )


class FrequencyRankModel:
    model_id = "frequency_rank"
    model_version = "1.0.0"

    def __init__(self, window: int | None = None) -> None:
        if window is not None and window <= 0:
            raise ValueError("window deve ser positiva")
        self.window = window

    def predict(self, history: Sequence[tuple[int, ...]], *, seed: int | None = None) -> Prediction:
        sample = history if self.window is None else history[-self.window :]
        counts = Counter(n for draw in sample for n in draw)
        # desempate estável pelo número: deixa o baseline reprodutível.
        ranked = sorted(range(1, 26), key=lambda n: (-counts[n], n))
        numbers = tuple(sorted(ranked[:15]))
        denominator = len(sample) or 1
        scores = {n: counts[n] / denominator for n in range(1, 26)}
        return Prediction(
            model_id=self.model_id,
            model_version=self.model_version,
            numbers=numbers,
            scores=scores,
            metadata={"window": self.window, "kind": "baseline"},
        )
