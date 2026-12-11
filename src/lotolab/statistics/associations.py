"""Associações entre dezenas com correção de múltiplos testes."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import erfc, sqrt
from typing import Iterable, Sequence


PAIR_P_THEORETICAL = (15 / 25) * (14 / 24)  # P(duas dezenas específicas no mesmo sorteio)


@dataclass(frozen=True, slots=True)
class PairAssociation:
    a: int
    b: int
    draws: int
    observed: int
    expected: float
    support: float
    lift: float
    zscore: float
    p_value: float
    q_value: float


def analyze_pairs(history: Sequence[Iterable[int]]) -> tuple[PairAssociation, ...]:
    draws = [frozenset(int(n) for n in draw) for draw in history]
    for idx, draw in enumerate(draws):
        if len(draw) != 15 or min(draw, default=0) < 1 or max(draw, default=26) > 25:
            raise ValueError(f"histórico inválido na posição {idx}")
    n = len(draws)
    if n == 0:
        return ()

    raw: list[tuple[int, int, int, float, float, float, float]] = []
    expected = n * PAIR_P_THEORETICAL
    variance = n * PAIR_P_THEORETICAL * (1 - PAIR_P_THEORETICAL)
    sd = sqrt(variance) if variance > 0 else 0.0

    for a, b in combinations(range(1, 26), 2):
        observed = sum(a in draw and b in draw for draw in draws)
        support = observed / n
        lift = support / PAIR_P_THEORETICAL if PAIR_P_THEORETICAL else 0.0
        zscore = (observed - expected) / sd if sd else 0.0
        p_value = erfc(abs(zscore) / sqrt(2))
        raw.append((a, b, observed, support, lift, zscore, p_value))

    q_values = _benjamini_hochberg([row[-1] for row in raw])
    result = [
        PairAssociation(
            a=row[0],
            b=row[1],
            draws=n,
            observed=row[2],
            expected=expected,
            support=row[3],
            lift=row[4],
            zscore=row[5],
            p_value=row[6],
            q_value=q_values[i],
        )
        for i, row in enumerate(raw)
    ]
    return tuple(sorted(result, key=lambda item: (item.q_value, -abs(item.zscore), item.a, item.b)))


def _benjamini_hochberg(p_values: Sequence[float]) -> list[float]:
    """FDR Benjamini-Hochberg com monotonicidade corrigida."""
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [1.0] * m
    running = 1.0
    for rank_from_end, index in enumerate(reversed(order), start=1):
        rank = m - rank_from_end + 1
        candidate = p_values[index] * m / rank
        running = min(running, candidate)
        adjusted[index] = min(1.0, running)
    return adjusted
