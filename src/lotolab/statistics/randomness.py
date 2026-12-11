"""Diagnósticos de aleatoriedade para séries binárias de presença por dezena."""

from __future__ import annotations

from dataclasses import dataclass
from math import log2, sqrt
from typing import Iterable, Sequence


@dataclass(frozen=True, slots=True)
class NumberRandomness:
    number: int
    draws: int
    frequency: float
    binary_entropy: float
    lag1_autocorrelation: float | None
    runs: int
    runs_zscore: float | None


def analyze_randomness(history: Sequence[Iterable[int]]) -> tuple[NumberRandomness, ...]:
    draws = [frozenset(int(n) for n in draw) for draw in history]
    for idx, draw in enumerate(draws):
        if len(draw) != 15 or min(draw, default=0) < 1 or max(draw, default=26) > 25:
            raise ValueError(f"histórico inválido na posição {idx}")

    result: list[NumberRandomness] = []
    for number in range(1, 26):
        series = [1 if number in draw else 0 for draw in draws]
        p = sum(series) / len(series) if series else 0.0
        result.append(
            NumberRandomness(
                number=number,
                draws=len(series),
                frequency=p,
                binary_entropy=_binary_entropy(p),
                lag1_autocorrelation=_lag1_autocorrelation(series),
                runs=_runs_count(series),
                runs_zscore=_runs_zscore(series),
            )
        )
    return tuple(result)


def _binary_entropy(p: float) -> float:
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * log2(p) + (1 - p) * log2(1 - p))


def _lag1_autocorrelation(series: Sequence[int]) -> float | None:
    if len(series) < 3:
        return None
    x = series[:-1]
    y = series[1:]
    mx = sum(x) / len(x)
    my = sum(y) / len(y)
    numerator = sum((a - mx) * (b - my) for a, b in zip(x, y))
    dx = sum((a - mx) ** 2 for a in x)
    dy = sum((b - my) ** 2 for b in y)
    denominator = sqrt(dx * dy)
    return None if denominator == 0 else numerator / denominator


def _runs_count(series: Sequence[int]) -> int:
    if not series:
        return 0
    return 1 + sum(a != b for a, b in zip(series, series[1:]))


def _runs_zscore(series: Sequence[int]) -> float | None:
    n = len(series)
    if n < 2:
        return None
    n1 = sum(series)
    n0 = n - n1
    if n0 == 0 or n1 == 0:
        return None
    expected = 1 + (2 * n1 * n0) / n
    numerator = 2 * n1 * n0 * (2 * n1 * n0 - n)
    denominator = (n**2) * (n - 1)
    variance = numerator / denominator
    if variance <= 0:
        return None
    return (_runs_count(series) - expected) / sqrt(variance)
