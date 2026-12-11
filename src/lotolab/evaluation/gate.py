"""Scientific Gate para impedir promoção prematura de modelos.

O gate não decide se loteria se tornou previsível. Ele formaliza requisitos mínimos
para interpretar evidência acumulada sem confundir uma boa sequência com vantagem.

A função pura permanece útil em testes, mas a operação deve preferir o serviço que
deriva estes campos diretamente dos ledgers auditados.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from lotolab.evaluation.power import MeanEvidence


class GateStatus(StrEnum):
    RESEARCH = "RESEARCH"
    SHADOW_VALIDATION = "SHADOW_VALIDATION"
    NO_SIGNAL = "NO_SIGNAL"
    INSUFFICIENT_POWER = "INSUFFICIENT_POWER"
    CANDIDATE_SIGNAL = "CANDIDATE_SIGNAL"
    ELIGIBLE_FOR_REAL_MONEY_PILOT = "ELIGIBLE_FOR_REAL_MONEY_PILOT"


@dataclass(frozen=True, slots=True)
class GateInput:
    backtest: MeanEvidence | None
    shadow: MeanEvidence | None
    shadow_predictions: int
    economic_roi: float | None = None
    economic_observations: int = 0
    leakage_checks_passed: bool = False
    multiple_testing_controlled: bool = False
    historical_family_signal: bool = False
    model_frozen: bool = False


@dataclass(frozen=True, slots=True)
class GateDecision:
    status: GateStatus
    reasons: tuple[str, ...]


def evaluate_gate(data: GateInput) -> GateDecision:
    baseline = 9.0

    if not data.leakage_checks_passed or not data.multiple_testing_controlled:
        return GateDecision(
            GateStatus.RESEARCH,
            ("controles metodológicos obrigatórios ainda não satisfeitos",),
        )

    if data.backtest is None or data.backtest.n < 200:
        return GateDecision(
            GateStatus.RESEARCH,
            ("backtest fora da amostra ainda insuficiente",),
        )

    if not data.historical_family_signal:
        return GateDecision(
            GateStatus.NO_SIGNAL,
            ("configuração atual não sobreviveu ao controle familiar histórico",),
        )

    if data.backtest.ci95_low is None or data.backtest.ci95_high is None:
        return GateDecision(
            GateStatus.INSUFFICIENT_POWER,
            ("backtest sem precisão estimável",),
        )

    if data.backtest.mean <= baseline:
        return GateDecision(
            GateStatus.NO_SIGNAL,
            ("média do backtest não supera o baseline de 9 acertos",),
        )

    if data.backtest.ci95_low <= baseline:
        return GateDecision(
            GateStatus.INSUFFICIENT_POWER,
            ("IC95% histórico ainda cruza o baseline de 9 acertos",),
        )

    if data.shadow is not None and data.shadow.n != data.shadow_predictions:
        return GateDecision(
            GateStatus.RESEARCH,
            ("contagem do Shadow diverge da evidência resumida",),
        )

    if data.economic_observations > data.shadow_predictions:
        return GateDecision(
            GateStatus.RESEARCH,
            ("observações econômicas excedem previsões Shadow avaliadas",),
        )

    if not data.model_frozen or data.shadow_predictions < 100:
        return GateDecision(
            GateStatus.SHADOW_VALIDATION,
            ("modelo ainda precisa acumular pelo menos 100 previsões prospectivas congeladas",),
        )

    if data.shadow is None or data.shadow.ci95_low is None or data.shadow.ci95_high is None:
        return GateDecision(
            GateStatus.INSUFFICIENT_POWER,
            ("Shadow Mode ainda não possui precisão estimável",),
        )

    if data.shadow.mean <= baseline:
        return GateDecision(
            GateStatus.NO_SIGNAL,
            ("média prospectiva não supera o baseline de 9 acertos",),
        )

    if data.shadow.ci95_low <= baseline:
        return GateDecision(
            GateStatus.INSUFFICIENT_POWER,
            ("IC95% prospectivo ainda cruza o baseline de 9 acertos",),
        )

    # Mesmo um sinal prospectivo consistente não autoriza automaticamente dinheiro real.
    # O gate econômico exige amostra própria do Champion e ROI positivo observado.
    if data.economic_observations < 100 or data.economic_roi is None:
        return GateDecision(
            GateStatus.CANDIDATE_SIGNAL,
            ("há sinal estatístico candidato, mas evidência econômica virtual é insuficiente",),
        )

    if data.economic_roi <= 0:
        return GateDecision(
            GateStatus.CANDIDATE_SIGNAL,
            ("sinal estatístico não se converteu em ROI virtual positivo",),
        )

    return GateDecision(
        GateStatus.ELIGIBLE_FOR_REAL_MONEY_PILOT,
        (
            "backtest familiar e Shadow Mode superam o baseline com IC95%",
            "ROI virtual do Champion observado é positivo",
            "elegibilidade não implica garantia nem recomendação automática de aposta",
        ),
    )
