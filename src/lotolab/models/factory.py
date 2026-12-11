"""Factory pequena para CLI/API sem acoplamento a classes concretas."""

from __future__ import annotations

from typing import Any

from lotolab.models.baselines import FrequencyRankModel, UniformRandomModel


MODEL_IDS = (
    "uniform_random",
    "frequency_rank",
)


def build_model(model_id: str, *, window: int | None = None):
    if model_id == "uniform_random":
        return UniformRandomModel()
    if model_id == "frequency_rank":
        return FrequencyRankModel(window=window)
    raise ValueError(f"modelo desconhecido: {model_id}")


def effective_model_parameters(model: object) -> dict[str, Any]:
    """Extrai somente parâmetros que realmente alteram o comportamento do modelo.

    Evita registrar como experimentos distintos flags de CLI ignoradas pelo modelo.
    """
    result: dict[str, Any] = {}
    for attribute in ("window", "prior_strength", "half_life"):
        if hasattr(model, attribute):
            result[attribute] = getattr(model, attribute)
    return result
