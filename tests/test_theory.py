import math

from lotolab.statistics.theory import (
    expected_hits,
    hit_distribution,
    hit_probability,
    prize_range_probability,
    variance_hits,
)


def test_distribution_sums_to_one() -> None:
    assert math.isclose(sum(hit_distribution().values()), 1.0, rel_tol=0, abs_tol=1e-12)


def test_expected_hits_is_nine() -> None:
    assert expected_hits() == 9.0


def test_variance_is_one_point_five() -> None:
    assert math.isclose(variance_hits(), 1.5, rel_tol=0, abs_tol=1e-12)


def test_exact_jackpot_probability() -> None:
    assert math.isclose(hit_probability(15), 1 / 3_268_760, rel_tol=0, abs_tol=1e-15)


def test_probability_of_11_or_more() -> None:
    assert math.isclose(prize_range_probability(), 0.10588908332211604, rel_tol=0, abs_tol=1e-15)
