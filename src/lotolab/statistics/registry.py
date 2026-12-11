"""Feature Registry versionado da LotoLab.

O registro descreve a maturidade e o papel científico de cada feature. Ele não
atribui vantagem preditiva por decreto: features implementadas continuam
experimentais até sobreviverem aos gates de validação correspondentes.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from enum import StrEnum


FEATURE_REGISTRY_VERSION = "1.0.0"
_FEATURE_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class FeatureStatus(StrEnum):
    EXPERIMENTAL = "experimental"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    RETIRED = "retired"


class ImplementationStatus(StrEnum):
    IMPLEMENTED = "implemented"
    PARTIAL = "partial"
    PLANNED = "planned"


class ScientificRole(StrEnum):
    DESCRIPTIVE = "descriptive"
    CHALLENGER_FEATURE = "challenger_feature"
    DIAGNOSTIC = "diagnostic"
    ECONOMIC = "economic"


class LeakageRisk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True, slots=True)
class FeatureDefinition:
    feature_id: str
    family: str
    level: str
    description: str
    rationale: str
    leakage_risk: LeakageRisk
    implementation_status: ImplementationStatus
    implementation_ref: str | None
    scientific_role: ScientificRole
    parameters: tuple[str, ...] = ()
    requires_multiple_testing: bool = False
    status: FeatureStatus = FeatureStatus.EXPERIMENTAL
    champion_eligible: bool = False
    origin: str = "internal"
    notes: str | None = None


REGISTRY: tuple[FeatureDefinition, ...] = (
    FeatureDefinition(
        "frequency_total",
        "frequency",
        "number",
        "Frequência histórica total por dezena.",
        "Baseline descritivo de longo prazo.",
        LeakageRisk.LOW,
        ImplementationStatus.IMPLEMENTED,
        "lotolab.models.baselines:FrequencyRankModel",
        ScientificRole.DESCRIPTIVE,
    ),
    FeatureDefinition(
        "frequency_rolling",
        "frequency",
        "number",
        "Frequência por dezena em janela móvel.",
        "Testar estabilidade temporal contra o baseline uniforme.",
        LeakageRisk.LOW,
        ImplementationStatus.IMPLEMENTED,
        "lotolab.models.baselines:FrequencyRankModel",
        ScientificRole.CHALLENGER_FEATURE,
        parameters=("window",),
    ),
)


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _feature_payload(feature: FeatureDefinition) -> dict[str, object]:
    payload = asdict(feature)
    payload["leakage_risk"] = feature.leakage_risk.value
    payload["implementation_status"] = feature.implementation_status.value
    payload["scientific_role"] = feature.scientific_role.value
    payload["status"] = feature.status.value
    payload["parameters"] = list(feature.parameters)
    return payload


def validate_registry(registry: tuple[FeatureDefinition, ...] = REGISTRY) -> None:
    ids: set[str] = set()
    for feature in registry:
        if not _FEATURE_ID_RE.fullmatch(feature.feature_id):
            raise ValueError(f"feature_id inválido: {feature.feature_id!r}")
        if feature.feature_id in ids:
            raise ValueError(f"feature_id duplicado: {feature.feature_id}")
        ids.add(feature.feature_id)
        if not feature.family.strip() or not feature.level.strip():
            raise ValueError(f"família/nível ausente em {feature.feature_id}")
        if (
            feature.implementation_status == ImplementationStatus.IMPLEMENTED
            and not feature.implementation_ref
        ):
            raise ValueError(f"feature implementada sem implementation_ref: {feature.feature_id}")
        if feature.champion_eligible and feature.status != FeatureStatus.ACCEPTED:
            raise ValueError(
                f"feature Champion-eligible precisa estar accepted: {feature.feature_id}"
            )


def registry_fingerprint(registry: tuple[FeatureDefinition, ...] = REGISTRY) -> str:
    validate_registry(registry)
    payload = {
        "registry_version": FEATURE_REGISTRY_VERSION,
        "features": [_feature_payload(feature) for feature in registry],
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def registry_report(
    *,
    family: str | None = None,
    status: FeatureStatus | str | None = None,
    implementation_status: ImplementationStatus | str | None = None,
) -> dict[str, object]:
    validate_registry()
    selected_status = None if status is None else FeatureStatus(status)
    selected_implementation = (
        None
        if implementation_status is None
        else ImplementationStatus(implementation_status)
    )
    selected = [
        feature
        for feature in REGISTRY
        if (family is None or feature.family == family)
        and (selected_status is None or feature.status == selected_status)
        and (
            selected_implementation is None
            or feature.implementation_status == selected_implementation
        )
    ]
    return {
        "registry_version": FEATURE_REGISTRY_VERSION,
        "registry_fingerprint": registry_fingerprint(),
        "total_features": len(REGISTRY),
        "selected_features": len(selected),
        "champion_eligible_features": sum(feature.champion_eligible for feature in REGISTRY),
        "filters": {
            "family": family,
            "status": None if selected_status is None else selected_status.value,
            "implementation_status": (
                None
                if selected_implementation is None
                else selected_implementation.value
            ),
        },
        "features": [_feature_payload(feature) for feature in selected],
    }


def get_feature(feature_id: str) -> FeatureDefinition:
    for feature in REGISTRY:
        if feature.feature_id == feature_id:
            return feature
    raise KeyError(feature_id)
