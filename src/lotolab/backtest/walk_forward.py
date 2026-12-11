"""Backtest walk-forward da LotoLab.

Cada previsão é criada usando apenas concursos anteriores ao concurso alvo.
O módulo calcula desempenho acumulado e incerteza sem tratar jogos do mesmo
concurso como observações independentes.

Modelos podem opcionalmente oferecer um caminho incremental para evitar refazer
cálculos sobre todo o prefixo histórico a cada concurso. A semântica temporal
continua a mesma: a previsão do alvo t só enxerga concursos anteriores a t.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import sqrt
from statistics import mean, stdev
from typing import Sequence

from lotolab.models.base import PredictiveModel
from lotolab.statistics.theory import expected_hits


@dataclass(frozen=True, slots=True)
class BacktestPoint:
    target_index: int
    target_contest: int | None
    predicted: tuple[int, ...]
    actual: tuple[int, ...]
    hits: int


@dataclass(frozen=True, slots=True)
class BacktestReport:
    model_id: str
    model_version: str
    observations: int
    mean_hits: float
    expected_mean_hits: float
    lift_hits: float
    standard_error: float | None
    z_like: float | None
    mde_80_approx: float | None
    hit_counts: dict[int, int]
    points: tuple[BacktestPoint, ...]


def _incremental_methods(model: object):
    start = getattr(model, "start_incremental", None)
    predict = getattr(model, "predict_incremental", None)
    observe = getattr(model, "observe_incremental", None)
    if callable(start) and callable(predict) and callable(observe):
        return start, predict, observe
    return None


def walk_forward(
    draws: Sequence[tuple[int, ...]],
    model: PredictiveModel,
    *,
    min_train_size: int = 50,
    contest_numbers: Sequence[int] | None = None,
    base_seed: int = 0,
) -> BacktestReport:
    if min_train_size < 1:
        raise ValueError("min_train_size deve ser >= 1")
    if len(draws) <= min_train_size:
        raise ValueError("histórico insuficiente para walk-forward")
    if contest_numbers is not None and len(contest_numbers) != len(draws):
        raise ValueError("contest_numbers deve ter o mesmo tamanho de draws")

    normalized = [tuple(sorted(draw)) for draw in draws]
    for draw in normalized:
        if len(draw) != 15 or len(set(draw)) != 15 or draw[0] < 1 or draw[-1] > 25:
            raise ValueError("histórico contém concurso inválido")

    points: list[BacktestPoint] = []
    incremental = _incremental_methods(model)
    if incremental is not None:
        start_incremental, predict_incremental, observe_incremental = incremental
        start_incremental(normalized[:min_train_size])
        for target_index in range(min_train_size, len(normalized)):
            prediction = predict_incremental(seed=base_seed + target_index)
            actual = normalized[target_index]
            hits = len(set(prediction.numbers) & set(actual))
            points.append(
                BacktestPoint(
                    target_index=target_index,
                    target_contest=(
                        None if contest_numbers is None else contest_numbers[target_index]
                    ),
                    predicted=prediction.numbers,
                    actual=actual,
                    hits=hits,
                )
            )
            # O resultado só entra no estado depois de a previsão ter sido avaliada.
            observe_incremental(actual)
    else:
        for target_index in range(min_train_size, len(normalized)):
            history = normalized[:target_index]
            prediction = model.predict(history, seed=base_seed + target_index)
            actual = normalized[target_index]
            hits = len(set(prediction.numbers) & set(actual))
            points.append(
                BacktestPoint(
                    target_index=target_index,
                    target_contest=(
                        None if contest_numbers is None else contest_numbers[target_index]
                    ),
                    predicted=prediction.numbers,
                    actual=actual,
                    hits=hits,
                )
            )

    values = [point.hits for point in points]
    observed = mean(values)
    baseline = expected_hits()
    if len(values) > 1:
        se = stdev(values) / sqrt(len(values))
        z_like = (observed - baseline) / se if se > 0 else None
        # Aproximação usual para alfa 5% bilateral e poder 80%: 1.96 + 0.84 ≈ 2.80.
        mde = 2.80 * se
    else:
        se = None
        z_like = None
        mde = None

    hit_counts: dict[int, int] = {}
    for hits in values:
        hit_counts[hits] = hit_counts.get(hits, 0) + 1

    return BacktestReport(
        model_id=model.model_id,
        model_version=model.model_version,
        observations=len(points),
        mean_hits=observed,
        expected_mean_hits=baseline,
        lift_hits=observed - baseline,
        standard_error=se,
        z_like=z_like,
        mde_80_approx=mde,
        hit_counts=dict(sorted(hit_counts.items())),
        points=tuple(points),
    )
