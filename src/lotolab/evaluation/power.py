"""Incerteza observada e planejamento de poder estatístico da LotoLab.

Há duas perguntas diferentes neste módulo:

1. quão precisa é a média observada em uma série já existente;
2. quantos concursos seriam necessários para detectar um efeito hipotético.

A segunda pergunta usa uma aproximação Normal deliberadamente explícita, baseada
na média/variância hipergeométricas exatas da aposta simples da Lotofácil. Ela é
um instrumento de planejamento, não uma prova de que a distribuição alternativa
terá a mesma variância do acaso.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from math import ceil, sqrt
from statistics import NormalDist, mean, stdev
from typing import Sequence

from lotolab.statistics.theory import expected_hits, variance_hits


_NORMAL = NormalDist()
DEFAULT_ALPHA = 0.05
DEFAULT_POWER = 0.80
DEFAULT_TARGET_UPLIFTS = (0.10, 0.20, 0.25, 0.50)
DEFAULT_REVIEW_SAMPLE_SIZES = (50, 100, 150, 200, 300, 500, 1000)


@dataclass(frozen=True, slots=True)
class MeanEvidence:
    n: int
    mean: float
    standard_error: float | None
    ci95_low: float | None
    ci95_high: float | None
    mde_80_approx: float | None


@dataclass(frozen=True, slots=True)
class PowerDesign:
    """Contrato de planejamento de um teste unilateral de superioridade."""

    alpha: float = DEFAULT_ALPHA
    desired_power: float = DEFAULT_POWER
    comparisons: int = 1
    baseline_mean: float = expected_hits()
    baseline_variance: float = variance_hits()

    def __post_init__(self) -> None:
        if not 0 < self.alpha < 0.5:
            raise ValueError("alpha deve estar entre 0 e 0.5")
        if not 0.5 < self.desired_power < 1:
            raise ValueError("desired_power deve estar entre 0.5 e 1")
        if self.comparisons < 1:
            raise ValueError("comparisons deve ser >= 1")
        if self.baseline_variance <= 0:
            raise ValueError("baseline_variance deve ser positiva")

    @property
    def effective_alpha(self) -> float:
        """Alpha conservador para planejamento de uma família de comparações.

        A análise final continua usando Holm quando aplicável. Para planejar a
        amostra, usamos alpha/m, equivalente ao limite mais estrito do Holm e
        portanto conservador antes de conhecermos a ordenação dos p-values.
        """

        return self.alpha / self.comparisons

    @property
    def critical_z(self) -> float:
        return _NORMAL.inv_cdf(1.0 - self.effective_alpha)

    @property
    def power_z(self) -> float:
        return _NORMAL.inv_cdf(self.desired_power)


@dataclass(frozen=True, slots=True)
class PowerSnapshot:
    n: int
    design: PowerDesign
    mde_hits: float
    power_by_uplift: dict[str, float]

    def to_dict(self) -> dict[str, object]:
        return {
            "n": self.n,
            "design": {
                **asdict(self.design),
                "effective_alpha": self.design.effective_alpha,
                "test": "one_sided_superiority",
                "multiple_testing_planning": "conservative_alpha_over_comparisons",
            },
            "mde_hits": self.mde_hits,
            "power_by_uplift": dict(self.power_by_uplift),
        }


def summarize_mean(values: Sequence[float]) -> MeanEvidence:
    """Resume uma série observada sem confundir CI com planejamento prospectivo."""

    if not values:
        raise ValueError("values não pode ser vazio")
    observed = mean(values)
    if len(values) < 2:
        return MeanEvidence(
            n=len(values),
            mean=observed,
            standard_error=None,
            ci95_low=None,
            ci95_high=None,
            mde_80_approx=None,
        )
    se = stdev(values) / sqrt(len(values))
    return MeanEvidence(
        n=len(values),
        mean=observed,
        standard_error=se,
        ci95_low=observed - 1.96 * se,
        ci95_high=observed + 1.96 * se,
        # Campo legado: aproximação bilateral antiga mantida para não alterar o
        # contrato do Gate. Planejamento novo deve usar mde_for_sample_size().
        mde_80_approx=2.80 * se,
    )


def mde_for_sample_size(n: int, *, design: PowerDesign | None = None) -> float:
    """Menor uplift médio detectável no planejamento Normal aproximado."""

    if n <= 0:
        raise ValueError("n deve ser positivo")
    plan = design or PowerDesign()
    sigma = sqrt(plan.baseline_variance)
    return (plan.critical_z + plan.power_z) * sigma / sqrt(n)


def required_sample_size(
    target_uplift: float,
    *,
    design: PowerDesign | None = None,
) -> int:
    """Número aproximado de concursos para detectar um uplift médio alvo."""

    if target_uplift <= 0:
        raise ValueError("target_uplift deve ser positivo")
    plan = design or PowerDesign()
    numerator = (plan.critical_z + plan.power_z) ** 2 * plan.baseline_variance
    return max(2, ceil(numerator / (target_uplift**2)))


def approximate_power(
    n: int,
    target_uplift: float,
    *,
    design: PowerDesign | None = None,
) -> float:
    """Poder aproximado contra uma alternativa com uplift médio informado."""

    if n <= 0:
        raise ValueError("n deve ser positivo")
    if target_uplift < 0:
        raise ValueError("target_uplift não pode ser negativo")
    plan = design or PowerDesign()
    sigma = sqrt(plan.baseline_variance)
    noncentral_shift = target_uplift * sqrt(n) / sigma
    return _NORMAL.cdf(noncentral_shift - plan.critical_z)


def power_snapshot(
    n: int,
    *,
    design: PowerDesign | None = None,
    target_uplifts: Sequence[float] = DEFAULT_TARGET_UPLIFTS,
) -> PowerSnapshot:
    """Constrói uma fotografia de MDE e poder para um tamanho de amostra."""

    plan = design or PowerDesign()
    if not target_uplifts:
        raise ValueError("target_uplifts não pode ser vazio")
    normalized: dict[str, float] = {}
    for uplift in target_uplifts:
        if uplift <= 0:
            raise ValueError("target_uplifts deve conter apenas valores positivos")
        normalized[f"{float(uplift):.4f}"] = approximate_power(
            n,
            float(uplift),
            design=plan,
        )
    return PowerSnapshot(
        n=n,
        design=plan,
        mde_hits=mde_for_sample_size(n, design=plan),
        power_by_uplift=normalized,
    )


def planning_report(
    *,
    alpha: float = DEFAULT_ALPHA,
    desired_power: float = DEFAULT_POWER,
    comparisons: int = 1,
    target_uplifts: Sequence[float] = DEFAULT_TARGET_UPLIFTS,
    sample_sizes: Sequence[int] = DEFAULT_REVIEW_SAMPLE_SIZES,
) -> dict[str, object]:
    """Relatório estável para CLI/API/dashboard sem depender de banco."""

    plan = PowerDesign(
        alpha=alpha,
        desired_power=desired_power,
        comparisons=comparisons,
    )
    if not target_uplifts:
        raise ValueError("target_uplifts não pode ser vazio")
    if not sample_sizes:
        raise ValueError("sample_sizes não pode ser vazio")

    required: dict[str, int] = {}
    for uplift in target_uplifts:
        value = float(uplift)
        if value <= 0:
            raise ValueError("target_uplifts deve conter apenas valores positivos")
        required[f"{value:.4f}"] = required_sample_size(value, design=plan)

    snapshots = [
        power_snapshot(int(n), design=plan, target_uplifts=target_uplifts).to_dict()
        for n in sample_sizes
    ]
    return {
        "method": "normal_approximation_over_exact_lotofacil_null_variance",
        "interpretation": "planning_only_not_predictive_probability",
        "baseline": {
            "mean_hits": plan.baseline_mean,
            "variance_hits": plan.baseline_variance,
        },
        "design": {
            **asdict(plan),
            "effective_alpha": plan.effective_alpha,
            "test": "one_sided_superiority",
            "multiple_testing_planning": "conservative_alpha_over_comparisons",
        },
        "required_n_by_uplift": required,
        "sample_size_snapshots": snapshots,
    }
