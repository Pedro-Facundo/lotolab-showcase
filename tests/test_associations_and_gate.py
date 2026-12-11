from lotolab.evaluation.gate import GateInput, GateStatus, evaluate_gate
from lotolab.evaluation.power import MeanEvidence
from lotolab.statistics.associations import analyze_pairs


def test_pair_analysis_applies_multiple_testing_correction() -> None:
    history = [tuple(range(1, 16)) for _ in range(20)]
    result = analyze_pairs(history)
    assert len(result) == 300
    assert all(0.0 <= item.p_value <= 1.0 for item in result)
    assert all(0.0 <= item.q_value <= 1.0 for item in result)
    assert result[0].q_value <= result[-1].q_value


def evidence(n: int, mean: float, low: float, high: float) -> MeanEvidence:
    return MeanEvidence(
        n=n,
        mean=mean,
        standard_error=0.05,
        ci95_low=low,
        ci95_high=high,
        mde_80_approx=0.14,
    )


def test_gate_refuses_without_methodological_controls() -> None:
    decision = evaluate_gate(
        GateInput(
            backtest=evidence(500, 9.2, 9.1, 9.3),
            shadow=None,
            shadow_predictions=0,
        )
    )
    assert decision.status == GateStatus.RESEARCH


def test_gate_refuses_when_historical_family_signal_is_absent() -> None:
    decision = evaluate_gate(
        GateInput(
            backtest=evidence(500, 9.2, 9.1, 9.3),
            shadow=None,
            shadow_predictions=0,
            leakage_checks_passed=True,
            multiple_testing_controlled=True,
            historical_family_signal=False,
            model_frozen=False,
        )
    )
    assert decision.status == GateStatus.NO_SIGNAL


def test_gate_requires_historical_ci_to_clear_baseline() -> None:
    decision = evaluate_gate(
        GateInput(
            backtest=evidence(500, 9.1, 8.99, 9.21),
            shadow=None,
            shadow_predictions=0,
            leakage_checks_passed=True,
            multiple_testing_controlled=True,
            historical_family_signal=True,
            model_frozen=False,
        )
    )
    assert decision.status == GateStatus.INSUFFICIENT_POWER


def test_gate_requires_shadow_before_candidate_signal() -> None:
    decision = evaluate_gate(
        GateInput(
            backtest=evidence(500, 9.2, 9.1, 9.3),
            shadow=None,
            shadow_predictions=0,
            leakage_checks_passed=True,
            multiple_testing_controlled=True,
            historical_family_signal=True,
            model_frozen=False,
        )
    )
    assert decision.status == GateStatus.SHADOW_VALIDATION


def test_gate_can_reach_candidate_but_not_real_money_without_economics() -> None:
    decision = evaluate_gate(
        GateInput(
            backtest=evidence(500, 9.2, 9.1, 9.3),
            shadow=evidence(150, 9.25, 9.05, 9.45),
            shadow_predictions=150,
            leakage_checks_passed=True,
            multiple_testing_controlled=True,
            historical_family_signal=True,
            model_frozen=True,
            economic_roi=None,
            economic_observations=0,
        )
    )
    assert decision.status == GateStatus.CANDIDATE_SIGNAL
