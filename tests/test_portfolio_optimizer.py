import math

import pytest

from lotolab.portfolio.optimizer import (
    CandidateGame,
    generate_candidates,
    optimize_portfolio,
)


def test_candidate_generation_is_reproducible() -> None:
    scores = {number: float(number) for number in range(1, 26)}
    first = generate_candidates(scores, count=100, seed=42)
    second = generate_candidates(scores, count=100, seed=42)

    assert first == second
    assert len(first) == 100
    assert len({item.numbers for item in first}) == 100


def test_portfolio_optimizer_penalizes_redundancy() -> None:
    candidates = (
        CandidateGame(tuple(range(1, 16)), scientific_score=1.00),
        CandidateGame(tuple(range(2, 17)), scientific_score=0.99),
        CandidateGame(tuple(range(11, 26)), scientific_score=0.90),
        CandidateGame(tuple(sorted((*range(1, 8), *range(18, 26)))), scientific_score=0.89),
    )

    result = optimize_portfolio(
        candidates,
        size=2,
        science_weight=1.0,
        overlap_weight=2.0,
    )

    assert candidates[0] in result.games
    assert candidates[1] not in result.games
    assert result.max_pairwise_overlap < 14
    assert result.distinct_numbers_covered > 16


def test_portfolio_validates_score_domain() -> None:
    scores = {number: 1.0 for number in range(1, 25)}
    with pytest.raises(ValueError, match="1..25"):
        generate_candidates(scores, count=10)


def test_portfolio_rejects_non_finite_values() -> None:
    with pytest.raises(ValueError, match="scientific_score"):
        CandidateGame(tuple(range(1, 16)), scientific_score=math.nan)

    scores = {number: 1.0 for number in range(1, 26)}
    scores[25] = math.inf
    with pytest.raises(ValueError, match="finitos"):
        generate_candidates(scores, count=10)

    candidates = (CandidateGame(tuple(range(1, 16)), 1.0),)
    with pytest.raises(ValueError, match="pesos devem ser finitos"):
        optimize_portfolio(candidates, size=1, science_weight=math.nan)
