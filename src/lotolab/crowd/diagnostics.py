"""Diagnósticos de especificação para o futuro Crowd Popularity Model.

Este módulo não prediz sorteios e não escolhe automaticamente uma família GLM.
Ele usa ganhadores de 14 pontos como contagem observada e arrecadação dividida
pelo preço documentado da aposta simples como exposição monetária equivalente.
Essa exposição NÃO é uma contagem observada de bilhetes, porque a arrecadação
pode incluir apostas de tamanhos e preços diferentes.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from math import exp, log
from pathlib import Path
from typing import Sequence

from lotolab.crowd.dataset import CrowdObservation, build_crowd_dataset


def _rate_per_million(*, winners: int, exposure: Decimal) -> float | None:
    if exposure <= 0:
        return None
    return float(Decimal(winners) * Decimal("1000000") / exposure)


def _poisson_deviance(observed: Sequence[int], expected: Sequence[float]) -> float | None:
    if len(observed) != len(expected):
        raise ValueError("observado e esperado precisam ter o mesmo tamanho")
    if not observed:
        return None

    total = 0.0
    for y, mu in zip(observed, expected, strict=True):
        if y < 0 or mu < 0:
            raise ValueError("contagens e médias esperadas não podem ser negativas")
        if y == 0:
            total += 2.0 * mu
            continue
        if mu <= 0:
            return None
        total += 2.0 * (y * log(y / mu) - (y - mu))
    return total


def crowd_count_diagnostics(
    observations: Sequence[CrowdObservation],
) -> dict[str, object]:
    """Inspeciona exposição, dispersão e zeros antes de escolher um modelo.

    A referência Poisson é somente um diagnóstico intercept-only com offset de
    exposição. O relatório não testa features geométricas, não estima vantagem
    de aposta e não promove nenhuma família estatística para uso inferencial.
    """
    eligible: list[tuple[CrowdObservation, Decimal]] = []
    excluded_unknown_price = 0

    for row in observations:
        if row.winners_14 < 0:
            raise ValueError("winners_14 não pode ser negativo")
        if row.revenue <= 0:
            raise ValueError("revenue precisa ser positiva")
        if row.simple_bet_cost is None:
            excluded_unknown_price += 1
            continue
        if row.simple_bet_cost <= 0:
            raise ValueError("simple_bet_cost precisa ser positivo")
        eligible.append((row, row.revenue / row.simple_bet_cost))

    base: dict[str, object] = {
        "method": "poisson_intercept_only_exposure_diagnostic",
        "interpretation": "specification_diagnostic_not_inferential_model",
        "model_family_selected": None,
        "exposure_definition": "revenue_divided_by_documented_simple_bet_cost",
        "observations": len(observations),
        "eligible_observations": len(eligible),
        "excluded_unknown_simple_bet_cost": excluded_unknown_price,
        "warnings": [
            "equivalent_simple_bets é exposição monetária equivalente, não contagem observada de bilhetes",
            "o diagnóstico não estima nem altera a probabilidade física de acerto",
            "dispersão e zeros são preflight; a família inferencial continua não selecionada",
        ],
    }

    if not eligible:
        return {
            **base,
            "first_contest": None,
            "last_contest": None,
            "total_revenue": "0",
            "total_winners_14": 0,
            "total_equivalent_simple_bets": 0.0,
            "winners_14_per_million_equivalent_simple_bets": None,
            "poisson_reference": {
                "rate_per_equivalent_simple_bet": None,
                "pearson_chi2": None,
                "pearson_df": 0,
                "pearson_dispersion": None,
                "deviance": None,
                "observed_zero_count": 0,
                "expected_zero_count": None,
                "observed_to_expected_zero_ratio": None,
            },
            "price_regimes": [],
            "special_indicator_counts": {},
        }

    total_revenue = sum((row.revenue for row, _ in eligible), Decimal("0"))
    total_exposure = sum((exposure for _, exposure in eligible), Decimal("0"))
    total_winners = sum(row.winners_14 for row, _ in eligible)
    rate = Decimal(total_winners) / total_exposure

    observed = [row.winners_14 for row, _ in eligible]
    expected = [float(rate * exposure) for _, exposure in eligible]
    observed_zero_count = sum(value == 0 for value in observed)
    expected_zero_count = sum(exp(-mu) for mu in expected)

    pearson_chi2: float | None = None
    pearson_df = max(0, len(eligible) - 1)
    pearson_dispersion: float | None = None
    if pearson_df > 0 and all(mu > 0 for mu in expected):
        pearson_chi2 = sum(
            ((y - mu) ** 2) / mu for y, mu in zip(observed, expected, strict=True)
        )
        pearson_dispersion = pearson_chi2 / pearson_df

    zero_ratio = (
        None if expected_zero_count <= 0 else observed_zero_count / expected_zero_count
    )

    by_price: dict[Decimal, list[tuple[CrowdObservation, Decimal]]] = defaultdict(list)
    special_indicator_counts: dict[str, int] = defaultdict(int)
    for row, exposure in eligible:
        assert row.simple_bet_cost is not None
        by_price[row.simple_bet_cost].append((row, exposure))
        key = "unknown" if row.special_indicator is None else str(row.special_indicator)
        special_indicator_counts[key] += 1

    price_regimes: list[dict[str, object]] = []
    for cost in sorted(by_price):
        rows = by_price[cost]
        regime_revenue = sum((row.revenue for row, _ in rows), Decimal("0"))
        regime_exposure = sum((exposure for _, exposure in rows), Decimal("0"))
        regime_winners = sum(row.winners_14 for row, _ in rows)
        price_regimes.append(
            {
                "simple_bet_cost": str(cost),
                "observations": len(rows),
                "revenue": str(regime_revenue),
                "equivalent_simple_bets": float(regime_exposure),
                "winners_14": regime_winners,
                "winners_14_per_million_equivalent_simple_bets": _rate_per_million(
                    winners=regime_winners,
                    exposure=regime_exposure,
                ),
            }
        )

    return {
        **base,
        "first_contest": eligible[0][0].contest_number,
        "last_contest": eligible[-1][0].contest_number,
        "total_revenue": str(total_revenue),
        "total_winners_14": total_winners,
        "total_equivalent_simple_bets": float(total_exposure),
        "winners_14_per_million_equivalent_simple_bets": _rate_per_million(
            winners=total_winners,
            exposure=total_exposure,
        ),
        "poisson_reference": {
            "rate_per_equivalent_simple_bet": float(rate),
            "pearson_chi2": pearson_chi2,
            "pearson_df": pearson_df,
            "pearson_dispersion": pearson_dispersion,
            "deviance": _poisson_deviance(observed, expected),
            "observed_zero_count": observed_zero_count,
            "expected_zero_count": expected_zero_count,
            "observed_to_expected_zero_ratio": zero_ratio,
        },
        "price_regimes": price_regimes,
        "special_indicator_counts": dict(sorted(special_indicator_counts.items())),
    }


def crowd_diagnostics(db_path: str | Path) -> dict[str, object]:
    """Constrói o dataset read-only e retorna o preflight de contagem/exposição."""
    return crowd_count_diagnostics(build_crowd_dataset(db_path))
