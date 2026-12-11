"""Geração de candidatos e otimização de portfolio.

Esta camada não cria evidência preditiva. Ela usa scores produzidos por outro
modelo para distribuir um orçamento entre combinações, reduzindo redundância.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Callable, Mapping, Sequence


@dataclass(frozen=True, slots=True)
class CandidateGame:
    numbers: tuple[int, ...]
    scientific_score: float
    crowd_penalty: float = 0.0

    def __post_init__(self) -> None:
        if len(self.numbers) != 15 or len(set(self.numbers)) != 15:
            raise ValueError("candidate deve possuir 15 dezenas únicas")
        if self.numbers != tuple(sorted(self.numbers)):
            raise ValueError("candidate deve estar ordenado")
        if any(n < 1 or n > 25 for n in self.numbers):
            raise ValueError("candidate contém dezena fora de 1..25")
        if not math.isfinite(float(self.scientific_score)):
            raise ValueError("scientific_score deve ser finito")
        if not math.isfinite(float(self.crowd_penalty)):
            raise ValueError("crowd_penalty deve ser finito")


@dataclass(frozen=True, slots=True)
class PortfolioResult:
    games: tuple[CandidateGame, ...]
    mean_pairwise_overlap: float
    max_pairwise_overlap: int
    distinct_numbers_covered: int


def generate_candidates(
    number_scores: Mapping[int, float],
    *,
    count: int = 2000,
    seed: int = 0,
    crowd_penalty_fn: Callable[[tuple[int, ...]], float] | None = None,
) -> tuple[CandidateGame, ...]:
    """Gera combinações sem reposição via Gumbel-top-k ponderado.

    O método amostra candidatos coerentes com os scores sem confundir o score com
    probabilidade calibrada. Combinações duplicadas são descartadas.
    """
    if count <= 0:
        raise ValueError("count deve ser positivo")
    if set(number_scores) != set(range(1, 26)):
        raise ValueError("number_scores deve conter exatamente as dezenas 1..25")
    if any(not math.isfinite(float(value)) for value in number_scores.values()):
        raise ValueError("scores devem ser finitos")

    values = {n: float(number_scores[n]) for n in range(1, 26)}
    minimum = min(values.values())
    shifted = {n: values[n] - minimum + 1e-9 for n in values}
    if max(shifted.values()) <= 1e-9:
        shifted = {n: 1.0 for n in values}

    rng = random.Random(seed)
    unique: dict[tuple[int, ...], CandidateGame] = {}
    attempts = 0
    max_attempts = max(count * 20, 1000)
    while len(unique) < count and attempts < max_attempts:
        attempts += 1
        keys: list[tuple[float, int]] = []
        for number in range(1, 26):
            u = min(max(rng.random(), 1e-15), 1 - 1e-15)
            gumbel = -math.log(-math.log(u))
            key = math.log(shifted[number]) + gumbel
            keys.append((key, number))
        selected = tuple(sorted(number for _, number in sorted(keys, reverse=True)[:15]))
        if selected in unique:
            continue
        science = sum(values[n] for n in selected) / 15
        crowd = 0.0 if crowd_penalty_fn is None else float(crowd_penalty_fn(selected))
        unique[selected] = CandidateGame(selected, science, crowd)

    return tuple(unique.values())


def optimize_portfolio(
    candidates: Sequence[CandidateGame],
    *,
    size: int,
    science_weight: float = 1.0,
    overlap_weight: float = 0.75,
    crowd_weight: float = 0.0,
) -> PortfolioResult:
    """Seleciona portfolio por busca gulosa multiobjetivo.

    `overlap_weight` penaliza a maior interseção com jogos já escolhidos. A função
    é determinística para a mesma lista de candidatos.
    """
    if size <= 0:
        raise ValueError("size deve ser positivo")
    if size > len(candidates):
        raise ValueError("size não pode exceder quantidade de candidatos")
    weights = (science_weight, overlap_weight, crowd_weight)
    if any(not math.isfinite(float(weight)) for weight in weights):
        raise ValueError("pesos devem ser finitos")
    if any(weight < 0 for weight in weights):
        raise ValueError("pesos não podem ser negativos")

    science_norm = _normalize([item.scientific_score for item in candidates])
    crowd_norm = _normalize([item.crowd_penalty for item in candidates])
    indexed = list(enumerate(candidates))
    selected: list[int] = []
    remaining = {idx for idx, _ in indexed}

    while len(selected) < size:
        best_idx = None
        best_key = None
        for idx in sorted(remaining):
            candidate = candidates[idx]
            max_overlap_ratio = 0.0
            if selected:
                max_overlap_ratio = max(
                    len(set(candidate.numbers) & set(candidates[other].numbers)) / 15
                    for other in selected
                )
            objective = (
                science_weight * science_norm[idx]
                - overlap_weight * max_overlap_ratio
                - crowd_weight * crowd_norm[idx]
            )
            key = (objective, candidate.scientific_score, tuple(-n for n in candidate.numbers))
            if best_key is None or key > best_key:
                best_key = key
                best_idx = idx
        assert best_idx is not None
        selected.append(best_idx)
        remaining.remove(best_idx)

    games = tuple(candidates[idx] for idx in selected)
    overlaps = [
        len(set(a.numbers) & set(b.numbers))
        for i, a in enumerate(games)
        for b in games[i + 1 :]
    ]
    return PortfolioResult(
        games=games,
        mean_pairwise_overlap=(sum(overlaps) / len(overlaps) if overlaps else 0.0),
        max_pairwise_overlap=(max(overlaps) if overlaps else 0),
        distinct_numbers_covered=len(set().union(*(set(game.numbers) for game in games))),
    )


def _normalize(values: Sequence[float]) -> list[float]:
    if not values:
        return []
    lo = min(values)
    hi = max(values)
    if hi == lo:
        return [0.0 for _ in values]
    return [(value - lo) / (hi - lo) for value in values]
