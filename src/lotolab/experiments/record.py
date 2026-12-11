"""Registros canônicos de experimentos científicos."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from lotolab.backtest.walk_forward import BacktestReport


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def experiment_key_for(
    *,
    experiment_type: str,
    model_id: str,
    model_version: str,
    parameters: Mapping[str, Any],
    history_first_contest: int,
    history_last_contest: int,
    history_fingerprint: str,
    code_revision: str | None,
) -> str:
    """Calcula a identidade semântica de um experimento antes de executá-lo."""
    if not experiment_type or not model_id or not model_version:
        raise ValueError("tipo/modelo/versão são obrigatórios")
    if history_first_contest <= 0 or history_last_contest < history_first_contest:
        raise ValueError("faixa histórica inválida")
    if len(history_fingerprint) != 64:
        raise ValueError("history_fingerprint deve ser SHA-256")
    try:
        int(history_fingerprint, 16)
    except ValueError as exc:
        raise ValueError("history_fingerprint deve ser hexadecimal") from exc

    history_payload = {
        "first_contest": history_first_contest,
        "last_contest": history_last_contest,
        "fingerprint_sha256": history_fingerprint,
    }
    key_payload = {
        "experiment_type": experiment_type,
        "model_id": model_id,
        "model_version": model_version,
        "parameters": dict(parameters),
        "history": history_payload,
        "code_revision": code_revision,
    }
    return _sha256_text(_canonical_json(key_payload))


@dataclass(frozen=True, slots=True)
class ExperimentRecord:
    experiment_type: str
    created_at: datetime
    model_id: str
    model_version: str
    parameters: dict[str, Any]
    history_first_contest: int
    history_last_contest: int
    history_fingerprint: str
    code_revision: str | None
    observations: int
    metrics: dict[str, Any]
    experiment_key: str
    result_hash: str
    payload_json: str
    payload_hash: str

    @classmethod
    def from_backtest(
        cls,
        report: BacktestReport,
        *,
        parameters: Mapping[str, Any],
        history_first_contest: int,
        history_last_contest: int,
        history_fingerprint: str,
        code_revision: str | None = None,
        created_at: datetime | None = None,
    ) -> "ExperimentRecord":
        timestamp = created_at or datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            raise ValueError("created_at deve possuir timezone")

        parameters_dict = dict(parameters)
        history_payload = {
            "first_contest": history_first_contest,
            "last_contest": history_last_contest,
            "fingerprint_sha256": history_fingerprint,
        }
        experiment_key = experiment_key_for(
            experiment_type="walk_forward",
            model_id=report.model_id,
            model_version=report.model_version,
            parameters=parameters_dict,
            history_first_contest=history_first_contest,
            history_last_contest=history_last_contest,
            history_fingerprint=history_fingerprint,
            code_revision=code_revision,
        )
        key_payload = {
            "experiment_type": "walk_forward",
            "model_id": report.model_id,
            "model_version": report.model_version,
            "parameters": parameters_dict,
            "history": history_payload,
            "code_revision": code_revision,
        }

        metrics = {
            "observations": report.observations,
            "mean_hits": report.mean_hits,
            "expected_mean_hits": report.expected_mean_hits,
            "lift_hits": report.lift_hits,
            "standard_error": report.standard_error,
            "z_like": report.z_like,
            "mde_80_approx": report.mde_80_approx,
            "hit_counts": {str(k): v for k, v in sorted(report.hit_counts.items())},
        }
        points = [
            {
                "target_index": point.target_index,
                "target_contest": point.target_contest,
                "predicted": list(point.predicted),
                "actual": list(point.actual),
                "hits": point.hits,
            }
            for point in report.points
        ]
        result_payload = {"metrics": metrics, "points": points}
        result_hash = _sha256_text(_canonical_json(result_payload))

        payload = {
            **key_payload,
            "experiment_key": experiment_key,
            "result_hash": result_hash,
            "created_at": timestamp.isoformat(),
            **result_payload,
        }
        payload_json = _canonical_json(payload)
        payload_hash = _sha256_text(payload_json)
        return cls(
            experiment_type="walk_forward",
            created_at=timestamp,
            model_id=report.model_id,
            model_version=report.model_version,
            parameters=parameters_dict,
            history_first_contest=history_first_contest,
            history_last_contest=history_last_contest,
            history_fingerprint=history_fingerprint,
            code_revision=code_revision,
            observations=report.observations,
            metrics=metrics,
            experiment_key=experiment_key,
            result_hash=result_hash,
            payload_json=payload_json,
            payload_hash=payload_hash,
        )

    def verify(self) -> bool:
        """Recalcula integridade estrutural e semântica do registro."""
        if _sha256_text(self.payload_json) != self.payload_hash:
            return False
        try:
            payload = json.loads(self.payload_json)
            history = payload["history"]
            metrics = payload["metrics"]
            calculated_key = experiment_key_for(
                experiment_type=str(payload["experiment_type"]),
                model_id=str(payload["model_id"]),
                model_version=str(payload["model_version"]),
                parameters=payload["parameters"],
                history_first_contest=int(history["first_contest"]),
                history_last_contest=int(history["last_contest"]),
                history_fingerprint=str(history["fingerprint_sha256"]),
                code_revision=payload.get("code_revision"),
            )
            result_payload = {
                "metrics": metrics,
                "points": payload["points"],
            }
            calculated_result = _sha256_text(_canonical_json(result_payload))
            return (
                calculated_key == self.experiment_key == payload["experiment_key"]
                and calculated_result == self.result_hash == payload["result_hash"]
                and str(payload["experiment_type"]) == self.experiment_type
                and str(payload["model_id"]) == self.model_id
                and str(payload["model_version"]) == self.model_version
                and payload["parameters"] == self.parameters
                and int(history["first_contest"]) == self.history_first_contest
                and int(history["last_contest"]) == self.history_last_contest
                and str(history["fingerprint_sha256"]) == self.history_fingerprint
                and payload.get("code_revision") == self.code_revision
                and str(payload["created_at"]) == self.created_at.isoformat()
                and metrics == self.metrics
                and int(metrics["observations"]) == self.observations
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return False
