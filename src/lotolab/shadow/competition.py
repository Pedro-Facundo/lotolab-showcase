"""Papéis prospectivos dos modelos no Shadow Mode.

O papel e a versão do plano são gravados antes do concurso. Um challenger que
performa melhor depois do resultado não pode ser retroativamente tratado como
Champion.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Sequence

from lotolab.models.base import Prediction, PredictiveModel


class ModelRole(StrEnum):
    SHADOW_CHAMPION = "shadow_champion"
    CHALLENGER = "challenger"
    BASELINE = "baseline"


@dataclass(frozen=True, slots=True)
class Competitor:
    model: PredictiveModel
    role: ModelRole


@dataclass(frozen=True, slots=True)
class CompetitionPlan:
    plan_id: str
    competitors: tuple[Competitor, ...]

    def __post_init__(self) -> None:
        if not self.plan_id.strip():
            raise ValueError("plan_id não pode ser vazio")
        champions = [c for c in self.competitors if c.role == ModelRole.SHADOW_CHAMPION]
        if len(champions) != 1:
            raise ValueError("plano deve possuir exatamente um Shadow Champion")
        identities = [(c.model.model_id, c.model.model_version) for c in self.competitors]
        if len(identities) != len(set(identities)):
            raise ValueError("modelo/versão duplicado no plano")

    @classmethod
    def build(cls, plan_id: str, competitors: Sequence[Competitor]) -> "CompetitionPlan":
        return cls(plan_id=plan_id, competitors=tuple(competitors))


def predict_with_role(
    plan: CompetitionPlan,
    competitor: Competitor,
    history: Sequence[tuple[int, ...]],
    *,
    seed: int | None,
) -> Prediction:
    base = competitor.model.predict(history, seed=seed)
    metadata = dict(base.metadata)
    metadata["competition_role"] = competitor.role.value
    metadata["competition_plan"] = plan.plan_id
    return Prediction(
        model_id=base.model_id,
        model_version=base.model_version,
        numbers=base.numbers,
        scores=dict(base.scores),
        metadata=metadata,
    )
