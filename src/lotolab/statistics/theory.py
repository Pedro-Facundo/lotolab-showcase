"""Baselines matemáticos exatos da Lotofácil.

Para qualquer aposta fixa de 15 dezenas confrontada com um sorteio uniforme de
15 dentre 25, a quantidade de acertos segue uma distribuição hipergeométrica.
Esse baseline é independente de qualquer modelo e serve como referência mínima
para avaliar se uma estratégia realmente supera o acaso.
"""

from __future__ import annotations

from math import comb


POPULATION = 25
DRAWN = 15
PICKED = 15
MIN_HITS = PICKED + DRAWN - POPULATION  # 5
MAX_HITS = min(PICKED, DRAWN)  # 15


def hit_probability(hits: int) -> float:
    """Probabilidade exata de obter `hits` acertos em uma aposta simples."""
    if hits < MIN_HITS or hits > MAX_HITS:
        return 0.0
    return (
        comb(DRAWN, hits)
        * comb(POPULATION - DRAWN, PICKED - hits)
        / comb(POPULATION, PICKED)
    )


def hit_distribution() -> dict[int, float]:
    """Distribuição completa de 5 a 15 acertos."""
    return {hits: hit_probability(hits) for hits in range(MIN_HITS, MAX_HITS + 1)}


def expected_hits() -> float:
    return PICKED * DRAWN / POPULATION


def variance_hits() -> float:
    p = DRAWN / POPULATION
    return PICKED * p * (1 - p) * (POPULATION - PICKED) / (POPULATION - 1)


def probability_at_least(min_hits: int) -> float:
    if min_hits <= MIN_HITS:
        return 1.0
    if min_hits > MAX_HITS:
        return 0.0
    return sum(hit_probability(hits) for hits in range(min_hits, MAX_HITS + 1))


def prize_range_probability() -> float:
    """Probabilidade de 11 ou mais acertos em uma aposta simples."""
    return probability_at_least(11)
