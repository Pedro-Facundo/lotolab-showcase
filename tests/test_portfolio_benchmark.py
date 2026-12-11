import pytest

from lotolab.portfolio.benchmark import (
    POLICY_OPTIMIZED,
    POLICY_RANDOM,
    POLICY_TOP_N,
    benchmark_portfolio_contest,
    summarize_portfolio_benchmarks,
)
from lotolab.portfolio.optimizer import CandidateGame


def _candidates() -> tuple[CandidateGame, ...]:
    return (
        CandidateGame(tuple(range(1, 16)), scientific_score=10.0),
        CandidateGame(tuple(range(2, 17)), scientific_score=9.9),
        CandidateGame(tuple(range(11, 26)), scientific_score=9.0),
        CandidateGame(
            tuple(sorted((*range(1, 8), *range(18, 26)))),
            scientific_score=8.9,
        ),
        CandidateGame(
            tuple(sorted((*range(1, 6), *range(11, 21)))),
            scientific_score=8.8,
        ),
    )


def test_portfolio_benchmark_compares_equal_size_policies_without_leakage() -> None:
    candidates = _candidates()
    report = benchmark_portfolio_contest(
        candidates,
        target_contest=4001,
        actual_numbers=tuple(range(11, 26)),
        size=2,
        random_seed=42,
        overlap_weight=2.0,
    )

    assert report.portfolio_size == 2
    assert report.candidate_count == len(candidates)
    assert report.optimized.policy == POLICY_OPTIMIZED
    assert report.top_n.policy == POLICY_TOP_N
    assert report.random.policy == POLICY_RANDOM
    assert report.optimized.game_count == report.top_n.game_count == report.random.game_count == 2

    assert report.top_n.games == (
        candidates[0].numbers,
        candidates[1].numbers,
    )
    assert candidates[2].numbers in report.optimized.games
    assert report.optimized.mean_pairwise_overlap < report.top_n.mean_pairwise_overlap
    assert report.optimized.distinct_numbers_covered > report.top_n.distinct_numbers_covered

    # O resultado sintético favorece o jogo diverso, mas ele não participa da seleção.
    assert report.optimized.best_hits == 15
    assert report.top_n.best_hits == 6


def test_random_policy_is_reproducible_for_same_seed() -> None:
    kwargs = dict(
        target_contest=4001,
        actual_numbers=tuple(range(1, 16)),
        size=3,
        random_seed=123,
    )
    first = benchmark_portfolio_contest(_candidates(), **kwargs)
    second = benchmark_portfolio_contest(_candidates(), **kwargs)

    assert first.random == second.random


def test_series_summary_counts_contests_not_tickets_as_observations() -> None:
    candidates = _candidates()
    first = benchmark_portfolio_contest(
        candidates,
        target_contest=4001,
        actual_numbers=tuple(range(1, 16)),
        size=2,
        random_seed=1,
        overlap_weight=2.0,
    )
    second = benchmark_portfolio_contest(
        candidates,
        target_contest=4002,
        actual_numbers=tuple(range(11, 26)),
        size=2,
        random_seed=2,
        overlap_weight=2.0,
    )

    summary = summarize_portfolio_benchmarks((first, second))

    assert summary["unit_of_analysis"] == "contest"
    assert summary["contest_observations"] == 2
    assert summary["first_contest"] == 4001
    assert summary["last_contest"] == 4002
    for policy in (POLICY_OPTIMIZED, POLICY_TOP_N, POLICY_RANDOM):
        assert summary["policies"][policy]["contest_observations"] == 2
        assert summary["policies"][policy]["tickets_evaluated"] == 4
    assert any("não são observações" in warning for warning in summary["warnings"])


def test_portfolio_benchmark_rejects_duplicate_candidates() -> None:
    candidates = _candidates()
    duplicated = (*candidates, candidates[0])

    with pytest.raises(ValueError, match="duplicados"):
        benchmark_portfolio_contest(
            duplicated,
            target_contest=4001,
            actual_numbers=tuple(range(1, 16)),
            size=2,
        )


def test_portfolio_benchmark_validates_target_result() -> None:
    with pytest.raises(ValueError, match="15 dezenas únicas"):
        benchmark_portfolio_contest(
            _candidates(),
            target_contest=4001,
            actual_numbers=tuple(range(1, 15)),
            size=2,
        )

    with pytest.raises(ValueError, match="target_contest"):
        benchmark_portfolio_contest(
            _candidates(),
            target_contest=0,
            actual_numbers=tuple(range(1, 16)),
            size=2,
        )


def test_series_summary_rejects_duplicate_contests() -> None:
    report = benchmark_portfolio_contest(
        _candidates(),
        target_contest=4001,
        actual_numbers=tuple(range(1, 16)),
        size=2,
    )

    with pytest.raises(ValueError, match="duplicado"):
        summarize_portfolio_benchmarks((report, report))
