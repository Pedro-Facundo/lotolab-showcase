from decimal import Decimal

import pytest

from lotolab.evaluation.wallet import simple_bet_cost


@pytest.mark.parametrize(
    ("contest", "expected"),
    (
        (1, Decimal("1.00")),
        (459, Decimal("1.00")),
        (460, Decimal("1.25")),
        (1053, Decimal("1.25")),
        (1054, Decimal("1.50")),
        (1212, Decimal("1.50")),
        (1213, Decimal("2.00")),
        (1888, Decimal("2.00")),
        (1889, Decimal("2.50")),
        (2800, Decimal("2.50")),
        (2801, Decimal("3.00")),
        (3438, Decimal("3.00")),
        (3439, Decimal("3.50")),
        (9999, Decimal("3.50")),
    ),
)
def test_simple_bet_cost_historical_boundaries(contest: int, expected: Decimal) -> None:
    assert simple_bet_cost(contest) == expected


@pytest.mark.parametrize("contest", (0, -1, -100))
def test_simple_bet_cost_rejects_invalid_contest(contest: int) -> None:
    with pytest.raises(ValueError, match="positivo"):
        simple_bet_cost(contest)
