import json

import pytest
from fastapi.testclient import TestClient

from lotolab.api.app import create_app
from lotolab.evaluation.power import (
    PowerDesign,
    approximate_power,
    mde_for_sample_size,
    planning_report,
    required_sample_size,
)
from lotolab.evaluation.power_cli import main as power_cli_main


def test_default_design_uses_exact_lotofacil_null_moments() -> None:
    design = PowerDesign()
    assert design.baseline_mean == pytest.approx(9.0)
    assert design.baseline_variance == pytest.approx(1.5)
    assert design.effective_alpha == pytest.approx(0.05)


def test_default_mde_and_required_sample_sizes_are_reproducible() -> None:
    assert mde_for_sample_size(100) == pytest.approx(0.3045297333271358)
    assert required_sample_size(0.10) == 928
    assert required_sample_size(0.20) == 232
    assert required_sample_size(0.25) == 149
    assert required_sample_size(0.50) == 38


def test_required_sample_size_crosses_requested_power() -> None:
    n = required_sample_size(0.20)
    assert approximate_power(n, 0.20) >= 0.80
    assert approximate_power(n - 1, 0.20) < 0.80


def test_family_planning_is_more_conservative_than_single_strategy() -> None:
    single = PowerDesign(comparisons=1)
    core_family = PowerDesign(comparisons=20)
    extended_family = PowerDesign(comparisons=21)

    assert core_family.effective_alpha == pytest.approx(0.0025)
    assert mde_for_sample_size(100, design=core_family) == pytest.approx(
        0.4468671501074778
    )
    assert required_sample_size(0.20, design=core_family) == 500
    assert required_sample_size(0.20, design=extended_family) == 504
    assert mde_for_sample_size(100, design=extended_family) > mde_for_sample_size(
        100, design=core_family
    )
    assert mde_for_sample_size(100, design=core_family) > mde_for_sample_size(
        100, design=single
    )


def test_planning_report_makes_interpretation_and_method_explicit() -> None:
    report = planning_report(
        comparisons=20,
        target_uplifts=(0.20, 0.25),
        sample_sizes=(100, 200),
    )
    assert report["method"] == "normal_approximation_over_exact_lotofacil_null_variance"
    assert report["interpretation"] == "planning_only_not_predictive_probability"
    assert report["baseline"] == {"mean_hits": 9.0, "variance_hits": 1.5}
    assert report["design"]["effective_alpha"] == pytest.approx(0.0025)
    assert report["required_n_by_uplift"] == {"0.2000": 500, "0.2500": 320}
    assert [item["n"] for item in report["sample_size_snapshots"]] == [100, 200]


def test_invalid_power_inputs_fail_closed() -> None:
    with pytest.raises(ValueError):
        PowerDesign(alpha=0)
    with pytest.raises(ValueError):
        PowerDesign(desired_power=0.5)
    with pytest.raises(ValueError):
        PowerDesign(comparisons=0)
    with pytest.raises(ValueError):
        mde_for_sample_size(0)
    with pytest.raises(ValueError):
        required_sample_size(0)
    with pytest.raises(ValueError):
        approximate_power(10, -0.1)
    with pytest.raises(ValueError):
        planning_report(target_uplifts=())
    with pytest.raises(ValueError):
        planning_report(sample_sizes=())


def test_power_cli_outputs_machine_readable_json(capsys) -> None:
    assert (
        power_cli_main(
            [
                "--comparisons",
                "20",
                "--uplift",
                "0.2",
                "--sample-size",
                "100",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["design"]["comparisons"] == 20
    assert payload["required_n_by_uplift"] == {"0.2000": 500}
    assert payload["sample_size_snapshots"][0]["n"] == 100


def test_power_api_does_not_require_operational_database(tmp_path) -> None:
    client = TestClient(create_app(tmp_path / "missing.db"))
    response = client.get(
        "/api/v1/theory/power",
        params={"comparisons": 20, "alpha": 0.05, "desired_power": 0.8},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["design"]["comparisons"] == 20
    assert payload["required_n_by_uplift"]["0.2000"] == 500
