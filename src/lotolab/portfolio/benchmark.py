"""Benchmark de políticas de portfolio mantendo o concurso como unidade estatística.

A seleção de jogos é feita sem acesso ao resultado alvo. O resultado oficial entra
somente depois que as três políticas já escolheram portfolios do mesmo tamanho.
Vários bilhetes do mesmo concurso são resultados internos do portfolio, não novas
observações estatísticas independentes.
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from statistics import mean
from typing import Sequence

from lotolab.portfolio.optimizer import CandidateGame, optimize_portfolio


POLICY_OPTIMIZED = "optimized"
POLICY_TOP_N = "top_n"
POLICY_RANDOM = "random"
_POLICIES = (POLICY_OPTIMIZED, POLICY_TOP_N, POLICY_RANDOM)


@dataclass(frozen=True, slots=True)
class PortfolioPolicyOutcome:
    policy: str
    games: tuple[tuple[int, ...], ...]
    game_count: int
    mean_scientific_score: float
    mean_crowd_penalty: float
    mean_pairwise_overlap: float
    max_pairwise_overlap: int
    distinct_numbers_covered: int
    best_hits: int
    mean_hits_per_game: float
    hit_counts: tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class PortfolioContestBenchmark:
    target_contest: int
    portfolio_size: int
    candidate_count: int
    random_seed: int
    optimized: PortfolioPolicyOutcome
    top_n: PortfolioPolicyOutcome
    random: PortfolioPolicyOutcome


def _validate_actual(actual_numbers: Sequence[int]) -> tuple[int, ...]:
    actual = tuple(sorted(int(number) for number in actual_numbers))
    if len(actual) != 15 or len(set(actual)) != 15:
        raise ValueError("resultado alvo deve possuir 15 dezenas únicas")
    if any(number < 1 or number > 25 for number in actual):
        raise ValueError("resultado alvo contém dezena fora de 1..25")
    return actual


def _validate_candidates(candidates: Sequence[CandidateGame], *, size: int) -> None:
    if size <= 0:
        raise ValueError("size deve ser positivo")
    if size > len(candidates):
        raise ValueError("size não pode exceder quantidade de candidatos")
    game_keys = [candidate.numbers for candidate in candidates]
    if len(game_keys) != len(set(game_keys)):
        raise ValueError("candidatos duplicados não são permitidos no benchmark")


def _top_n(candidates: Sequence[CandidateGame], *, size: int) -> tuple[CandidateGame, ...]:
    ordered = sorted(
        candidates,
        key=lambda item: (-item.scientific_score, item.numbers),
    )
    return tuple(ordered[:size])


def _random_portfolio(
    candidates: Sequence[CandidateGame],
    *,
    size: int,
    seed: int,
) -> tuple[CandidateGame, ...]:
    rng = random.Random(seed)
    indexes = sorted(rng.sample(range(len(candidates)), size))
    return tuple(candidates[index] for index in indexes)


def _outcome(
    policy: str,
    games: Sequence[CandidateGame],
    *,
    actual: tuple[int, ...],
) -> PortfolioPolicyOutcome:
    actual_set = set(actual)
    game_tuple = tuple(games)
    overlaps = [
        len(set(left.numbers) & set(right.numbers))
        for index, left in enumerate(game_tuple)
        for right in game_tuple[index + 1 :]
    ]
    hits = [len(set(game.numbers) & actual_set) for game in game_tuple]
    hit_counts = tuple(sorted(Counter(hits).items()))

    return PortfolioPolicyOutcome(
        policy=policy,
        games=tuple(game.numbers for game in game_tuple),
        game_count=len(game_tuple),
        mean_scientific_score=mean(game.scientific_score for game in game_tuple),
        mean_crowd_penalty=mean(game.crowd_penalty for game in game_tuple),
        mean_pairwise_overlap=(mean(overlaps) if overlaps else 0.0),
        max_pairwise_overlap=(max(overlaps) if overlaps else 0),
        distinct_numbers_covered=len(
            set().union(*(set(game.numbers) for game in game_tuple))
        ),
        best_hits=max(hits),
        mean_hits_per_game=mean(hits),
        hit_counts=hit_counts,
    )


def benchmark_portfolio_contest(
    candidates: Sequence[CandidateGame],
    *,
    target_contest: int,
    actual_numbers: Sequence[int],
    size: int,
    random_seed: int = 0,
    science_weight: float = 1.0,
    overlap_weight: float = 0.75,
    crowd_weight: float = 0.0,
) -> PortfolioContestBenchmark:
    """Compara optimized, top-N e random no mesmo conjunto de candidatos.

    O resultado alvo só é usado em `_outcome`, depois que todas as seleções foram
    construídas. Portanto esta função mede desempenho ex-post sem permitir leakage
    na escolha dos jogos.
    """
    if target_contest < 1:
        raise ValueError("target_contest deve ser positivo")
    _validate_candidates(candidates, size=size)

    optimized_result = optimize_portfolio(
        candidates,
        size=size,
        science_weight=science_weight,
        overlap_weight=overlap_weight,
        crowd_weight=crowd_weight,
    )
    top_n_games = _top_n(candidates, size=size)
    random_games = _random_portfolio(candidates, size=size, seed=random_seed)

    actual = _validate_actual(actual_numbers)
    return PortfolioContestBenchmark(
        target_contest=target_contest,
        portfolio_size=size,
        candidate_count=len(candidates),
        random_seed=random_seed,
        optimized=_outcome(POLICY_OPTIMIZED, optimized_result.games, actual=actual),
        top_n=_outcome(POLICY_TOP_N, top_n_games, actual=actual),
        random=_outcome(POLICY_RANDOM, random_games, actual=actual),
    )


def summarize_portfolio_benchmarks(
    reports: Sequence[PortfolioContestBenchmark],
) -> dict[str, object]:
    """Resume uma série usando cada concurso exatamente uma vez por política."""
    if not reports:
        raise ValueError("ao menos um benchmark de concurso é necessário")

    contests = [report.target_contest for report in reports]
    if len(contests) != len(set(contests)):
        raise ValueError("target_contest duplicado na série de benchmark")

    policies: dict[str, dict[str, object]] = {}
    for policy in _POLICIES:
        outcomes = [getattr(report, policy) for report in reports]
        best_hits = [outcome.best_hits for outcome in outcomes]
        policies[policy] = {
            "contest_observations": len(outcomes),
            "tickets_evaluated": sum(outcome.game_count for outcome in outcomes),
            "mean_best_hits": mean(best_hits),
            "mean_hits_per_game_by_contest": mean(
                outcome.mean_hits_per_game for outcome in outcomes
            ),
            "mean_scientific_score_by_contest": mean(
                outcome.mean_scientific_score for outcome in outcomes
            ),
            "mean_crowd_penalty_by_contest": mean(
                outcome.mean_crowd_penalty for outcome in outcomes
            ),
            "mean_pairwise_overlap_by_contest": mean(
                outcome.mean_pairwise_overlap for outcome in outcomes
            ),
            "max_pairwise_overlap_observed": max(
                outcome.max_pairwise_overlap for outcome in outcomes
            ),
            "mean_distinct_numbers_covered": mean(
                outcome.distinct_numbers_covered for outcome in outcomes
            ),
            "best_hit_counts": dict(sorted(Counter(best_hits).items())),
        }

    return {
        "unit_of_analysis": "contest",
        "contest_observations": len(reports),
        "first_contest": min(contests),
        "last_contest": max(contests),
        "policies": policies,
        "warnings": [
            "bilhetes do mesmo concurso não são observações estatísticas independentes",
            "o benchmark não prova vantagem preditiva e não promove nenhum modelo",
            "top_n, optimized e random usam a mesma quantidade de jogos por concurso",
        ],
    }
