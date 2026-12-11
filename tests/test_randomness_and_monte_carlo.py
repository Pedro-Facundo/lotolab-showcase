from lotolab.simulation.monte_carlo import simulate_null_means
from lotolab.statistics.randomness import analyze_randomness


def synthetic_history(n=60):
    return [tuple(sorted((((i * 7 + j) % 25) + 1) for j in range(15))) for i in range(n)]


def test_randomness_returns_one_record_per_number() -> None:
    result = analyze_randomness(synthetic_history())
    assert len(result) == 25
    assert all(item.draws == 60 for item in result)
    assert all(0.0 <= item.binary_entropy <= 1.0 for item in result)
    assert all(item.runs > 0 for item in result)


def test_monte_carlo_converges_near_exact_mean() -> None:
    result = simulate_null_means(
        observations_per_trial=100,
        trials=500,
        seed=123,
        observed_mean=9.2,
    )
    assert abs(result.simulated_mean - 9.0) < 0.1
    assert result.p_upper is not None
    assert 0.0 < result.p_upper <= 1.0
    assert result.percentile is not None
    assert 0.0 <= result.percentile <= 1.0
