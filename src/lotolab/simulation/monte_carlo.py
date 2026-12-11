"""Monte Carlo para o comportamento esperado sob sorteios uniformes."""

from __future__ import annotations

import random
from dataclasses import dataclass
from statistics import mean

from lotolab.statistics.theory import expected_hits


@dataclass(frozen=True, slots=True)
class NullSimulation:
    observations_per_trial: int
    trials: int
    observed_mean: float | None
    null_mean: float
    simulated_mean: float
    p_upper: float | None
    percentile: float | None


def simulate_null_means(
    *,
    observations_per_trial: int,
    trials: int = 10_000,
    seed: int = 0,
    observed_mean: float | None = None,
) -> NullSimulation:
    if observations_per_trial <= 0:
        raise ValueError("observations_per_trial deve ser positivo")
    if trials <= 0:
        raise ValueError("trials deve ser positivo")

    rng = random.Random(seed)
    fixed_prediction = frozenset(range(1, 16))
    means: list[float] = []
    population = tuple(range(1, 26))
    for _ in range(trials):
        hits_total = 0
        for _ in range(observations_per_trial):
            draw = frozenset(rng.sample(population, 15))
            hits_total += len(fixed_prediction & draw)
        means.append(hits_total / observations_per_trial)

    simulated_mean = mean(means)
    p_upper = None
    percentile = None
    if observed_mean is not None:
        ge = sum(value >= observed_mean for value in means)
        lt = sum(value < observed_mean for value in means)
        # +1 evita p=0 em número finito de simulações.
        p_upper = (ge + 1) / (trials + 1)
        percentile = lt / trials

    return NullSimulation(
        observations_per_trial=observations_per_trial,
        trials=trials,
        observed_mean=observed_mean,
        null_mean=expected_hits(),
        simulated_mean=simulated_mean,
        p_upper=p_upper,
        percentile=percentile,
    )
