import json
from decimal import Decimal

import pytest

from lotolab.crowd.dataset import CrowdObservation
from lotolab.crowd.diagnostics import crowd_count_diagnostics
from lotolab.crowd.diagnostics_cli import main as crowd_diagnostics_cli_main
from lotolab.crowd.dataset import DrawShape


SHAPE = DrawShape(total_sum=120, even_count=7, odd_count=8, repeated_from_previous=9)


def _observation(
    contest: int,
    *,
    revenue: str = "300",
    winners: int = 10,
    cost: str | None = "3.00",
    special_indicator: int | None = 0,
) -> CrowdObservation:
    revenue_decimal = Decimal(revenue)
    return CrowdObservation(
        contest_number=contest,
        draw_date=f"2026-01-{contest:02d}",
        revenue=revenue_decimal,
        winners_14=winners,
        prize_14=Decimal("1000"),
        winners_14_per_million_revenue=float(
            Decimal(winners) * Decimal("1000000") / revenue_decimal
        ),
        simple_bet_cost=None if cost is None else Decimal(cost),
        special_indicator=special_indicator,
        shape=SHAPE,
    )


def test_crowd_diagnostics_uses_equivalent_exposure_without_selecting_model() -> None:
    report = crowd_count_diagnostics(
        (
            _observation(1, winners=10),
            _observation(2, winners=10),
            _observation(3, winners=10),
        )
    )

    assert report["method"] == "poisson_intercept_only_exposure_diagnostic"
    assert report["interpretation"] == "specification_diagnostic_not_inferential_model"
    assert report["model_family_selected"] is None
    assert report["eligible_observations"] == 3
    assert report["total_equivalent_simple_bets"] == pytest.approx(300.0)
    assert report["winners_14_per_million_equivalent_simple_bets"] == pytest.approx(100000.0)

    poisson = report["poisson_reference"]
    assert poisson["rate_per_equivalent_simple_bet"] == pytest.approx(0.1)
    assert poisson["pearson_chi2"] == pytest.approx(0.0)
    assert poisson["pearson_df"] == 2
    assert poisson["pearson_dispersion"] == pytest.approx(0.0)
    assert poisson["deviance"] == pytest.approx(0.0)
    assert poisson["observed_zero_count"] == 0
    assert poisson["expected_zero_count"] == pytest.approx(0.00013619978928745456)


def test_crowd_diagnostics_surfaces_overdispersion_and_excess_zeros() -> None:
    report = crowd_count_diagnostics(
        (
            _observation(1, winners=0),
            _observation(2, winners=20),
            _observation(3, winners=10),
        )
    )

    poisson = report["poisson_reference"]
    assert poisson["pearson_chi2"] == pytest.approx(20.0)
    assert poisson["pearson_dispersion"] == pytest.approx(10.0)
    assert poisson["deviance"] == pytest.approx(27.725887222397812)
    assert poisson["observed_zero_count"] == 1
    assert poisson["expected_zero_count"] == pytest.approx(0.00013619978928745456)
    assert poisson["observed_to_expected_zero_ratio"] > 7000
    assert report["model_family_selected"] is None


def test_crowd_diagnostics_excludes_unknown_price_and_keeps_strata_visible() -> None:
    report = crowd_count_diagnostics(
        (
            _observation(1, winners=5, cost=None),
            _observation(2, winners=10, cost="3.00", special_indicator=0),
            _observation(3, revenue="350", winners=7, cost="3.50", special_indicator=1),
            _observation(4, revenue="350", winners=8, cost="3.50", special_indicator=None),
        )
    )

    assert report["observations"] == 4
    assert report["eligible_observations"] == 3
    assert report["excluded_unknown_simple_bet_cost"] == 1
    assert report["first_contest"] == 2
    assert report["last_contest"] == 4
    assert report["special_indicator_counts"] == {"0": 1, "1": 1, "unknown": 1}
    assert [item["simple_bet_cost"] for item in report["price_regimes"]] == ["3.00", "3.50"]
    assert [item["observations"] for item in report["price_regimes"]] == [1, 2]
    assert any("não contagem observada de bilhetes" in warning for warning in report["warnings"])


def test_crowd_diagnostics_fails_closed_on_invalid_counts() -> None:
    with pytest.raises(ValueError, match="winners_14"):
        crowd_count_diagnostics((_observation(1, winners=-1),))


def test_crowd_diagnostics_handles_no_documented_price() -> None:
    report = crowd_count_diagnostics((_observation(1, cost=None),))

    assert report["eligible_observations"] == 0
    assert report["excluded_unknown_simple_bet_cost"] == 1
    assert report["model_family_selected"] is None
    assert report["poisson_reference"]["pearson_dispersion"] is None
    assert report["price_regimes"] == []


def test_crowd_diagnostics_cli_outputs_machine_readable_json(monkeypatch, capsys, tmp_path) -> None:
    expected = {
        "interpretation": "specification_diagnostic_not_inferential_model",
        "model_family_selected": None,
    }
    monkeypatch.setattr(
        "lotolab.crowd.diagnostics_cli.crowd_diagnostics",
        lambda path: expected,
    )

    assert crowd_diagnostics_cli_main(["--db", str(tmp_path / "lotolab.db")]) == 0
    assert json.loads(capsys.readouterr().out) == expected
