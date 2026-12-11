"""Scientific Gate derivado exclusivamente dos ledgers auditados.

Este serviço evita flags manuais de aprovação metodológica. A identidade parte do
Shadow Champion congelado e toda evidência histórica/econômica precisa pertencer à
mesma configuração prospectiva.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from lotolab.evaluation.gate import GateDecision, GateInput, evaluate_gate
from lotolab.evaluation.power import MeanEvidence, summarize_mean
from lotolab.evaluation.wallet import simple_bet_cost


_MODEL_PARAMETER_KEYS = ("window", "prior_strength", "half_life")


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


def _connect_ro(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(path)
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _effective_shadow_parameters(metadata: dict[str, object]) -> dict[str, object]:
    return {key: metadata[key] for key in _MODEL_PARAMETER_KEYS if key in metadata}


@dataclass(frozen=True, slots=True)
class ChampionIdentity:
    plan_id: str
    model_id: str
    model_version: str
    parameters: dict[str, object]
    predictions: int
    evaluated: int
    pending: int
    first_target: int
    last_target: int


@dataclass(frozen=True, slots=True)
class HistoricalEvidenceSource:
    experiment_key: str | None
    family_evaluation_key: str | None
    family_case_id: str | None
    family_signal: bool
    history_fingerprint: str | None
    code_revision: str | None


@dataclass(frozen=True, slots=True)
class EconomicEvidence:
    observations: int
    total_cost: str
    total_payout: str
    net: str
    roi: float | None


@dataclass(frozen=True, slots=True)
class DerivedGateReport:
    champion: ChampionIdentity
    historical_source: HistoricalEvidenceSource
    backtest: MeanEvidence | None
    shadow: MeanEvidence | None
    economics: EconomicEvidence
    decision: GateDecision
    evidence_fingerprint: str

    def to_dict(self) -> dict[str, object]:
        return {
            "champion": asdict(self.champion),
            "historical_source": asdict(self.historical_source),
            "backtest": None if self.backtest is None else asdict(self.backtest),
            "shadow": None if self.shadow is None else asdict(self.shadow),
            "economics": asdict(self.economics),
            "decision": {
                "status": self.decision.status.value,
                "reasons": list(self.decision.reasons),
            },
            "evidence_fingerprint": self.evidence_fingerprint,
        }


def _available_tables(conn: sqlite3.Connection) -> set[str]:
    return {
        str(row["name"])
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }


def _resolve_plan_id(conn: sqlite3.Connection, requested: str | None) -> str:
    if requested:
        return requested
    rows = conn.execute(
        """
        SELECT target_contest, created_at, metadata_json
        FROM shadow_predictions
        WHERE model_id NOT LIKE 'manual:%'
        ORDER BY target_contest DESC, created_at DESC
        """
    ).fetchall()
    for row in rows:
        try:
            metadata = json.loads(str(row["metadata_json"]))
        except json.JSONDecodeError as exc:
            raise RuntimeError("metadata Shadow inválida") from exc
        plan_id = metadata.get("competition_plan") if isinstance(metadata, dict) else None
        if plan_id:
            return str(plan_id)
    raise RuntimeError("nenhum CompetitionPlan oficial encontrado no Shadow Mode")


def _verify_shadow_payload(row: sqlite3.Row) -> dict[str, object]:
    payload_json = str(row["payload_json"])
    if _sha256_text(payload_json) != str(row["payload_hash"]):
        raise RuntimeError("payload_hash de previsão Shadow não confere")
    payload = json.loads(payload_json)
    if (
        int(payload["target_contest"]) != int(row["target_contest"])
        or str(payload["model_id"]) != str(row["model_id"])
        or str(payload["model_version"]) != str(row["model_version"])
        or payload["metadata"] != json.loads(str(row["metadata_json"]))
    ):
        raise RuntimeError("payload Shadow diverge das colunas persistidas")
    return payload


def _load_champion(
    conn: sqlite3.Connection,
    *,
    plan_id: str,
) -> tuple[ChampionIdentity, tuple[int, ...], tuple[str, ...]]:
    rows = conn.execute(
        """
        SELECT p.payload_hash, p.target_contest, p.model_id, p.model_version,
               p.metadata_json, p.payload_json, e.hits
        FROM shadow_predictions p
        LEFT JOIN shadow_evaluations e ON e.prediction_hash = p.payload_hash
        WHERE p.model_id NOT LIKE 'manual:%'
        ORDER BY p.target_contest
        """
    ).fetchall()

    champion_rows: list[tuple[sqlite3.Row, dict[str, object]]] = []
    for row in rows:
        payload = _verify_shadow_payload(row)
        metadata = payload["metadata"]
        if not isinstance(metadata, dict):
            raise RuntimeError("metadata Shadow não é objeto")
        if metadata.get("competition_plan") != plan_id:
            continue
        if metadata.get("competition_role") == "shadow_champion":
            champion_rows.append((row, metadata))

    if not champion_rows:
        raise RuntimeError(f"Shadow Champion ausente no plano {plan_id}")

    configs = {
        (
            str(row["model_id"]),
            str(row["model_version"]),
            _canonical_json(_effective_shadow_parameters(metadata)),
        )
        for row, metadata in champion_rows
    }
    if len(configs) != 1:
        raise RuntimeError("plano possui mais de uma configuração de Shadow Champion")

    model_id, model_version, parameters_json = next(iter(configs))
    parameters = json.loads(parameters_json)
    targets = [int(row["target_contest"]) for row, _ in champion_rows]
    if len(targets) != len(set(targets)):
        raise RuntimeError("Shadow Champion duplicado no mesmo concurso")
    if targets != list(range(targets[0], targets[-1] + 1)):
        raise RuntimeError("série do Shadow Champion possui gap interno")

    evaluated_hits = tuple(
        int(row["hits"]) for row, _ in champion_rows if row["hits"] is not None
    )
    pending = sum(1 for row, _ in champion_rows if row["hits"] is None)
    payload_hashes = tuple(str(row["payload_hash"]) for row, _ in champion_rows)
    identity = ChampionIdentity(
        plan_id=plan_id,
        model_id=model_id,
        model_version=model_version,
        parameters=parameters,
        predictions=len(champion_rows),
        evaluated=len(evaluated_hits),
        pending=pending,
        first_target=targets[0],
        last_target=targets[-1],
    )
    return identity, evaluated_hits, payload_hashes


def _verify_experiment_payload(row: sqlite3.Row) -> dict[str, object]:
    payload_json = str(row["payload_json"])
    if _sha256_text(payload_json) != str(row["payload_hash"]):
        raise RuntimeError("payload_hash de experimento não confere")
    payload = json.loads(payload_json)
    key_payload = {
        "experiment_type": payload["experiment_type"],
        "model_id": payload["model_id"],
        "model_version": payload["model_version"],
        "parameters": payload["parameters"],
        "history": payload["history"],
        "code_revision": payload.get("code_revision"),
    }
    result_payload = {"metrics": payload["metrics"], "points": payload["points"]}
    calculated_key = _sha256_text(_canonical_json(key_payload))
    calculated_result = _sha256_text(_canonical_json(result_payload))
    if calculated_key != str(row["experiment_key"]) or calculated_key != payload["experiment_key"]:
        raise RuntimeError("experiment_key de experimento não confere")
    if calculated_result != str(row["result_hash"]) or calculated_result != payload["result_hash"]:
        raise RuntimeError("result_hash de experimento não confere")
    return payload


def _experiment_matches_champion(
    payload: dict[str, object],
    champion: ChampionIdentity,
) -> bool:
    parameters = payload.get("parameters")
    model_parameters = parameters.get("model") if isinstance(parameters, dict) else None
    return (
        payload.get("experiment_type") == "walk_forward"
        and payload.get("model_id") == champion.model_id
        and payload.get("model_version") == champion.model_version
        and model_parameters == champion.parameters
    )


def _mean_evidence_from_hits(hits: tuple[int, ...]) -> MeanEvidence | None:
    if not hits:
        return None
    return summarize_mean([float(value) for value in hits])


def _verify_family_evaluation(row: sqlite3.Row) -> dict[str, object]:
    payload_json = str(row["payload_json"])
    if _sha256_text(payload_json) != str(row["payload_hash"]):
        raise RuntimeError("payload_hash de avaliação familiar não confere")
    payload = json.loads(payload_json)
    key_payload = {
        "evaluator_version": payload["evaluator_version"],
        "suite_run_key": payload["suite_run_key"],
        "alpha": payload["alpha"],
    }
    result_payload = {
        "verdict": payload["verdict"],
        "best_case_id": payload["best_case_id"],
        "holm_significant_cases": payload["holm_significant_cases"],
        "method": payload["method"],
        "cases": payload["cases"],
    }
    calculated_key = _sha256_text(_canonical_json(key_payload))
    calculated_result = _sha256_text(_canonical_json(result_payload))
    if calculated_key != str(row["evaluation_key"]) or calculated_key != payload["evaluation_key"]:
        raise RuntimeError("evaluation_key de avaliação familiar não confere")
    if calculated_result != str(row["result_hash"]) or calculated_result != payload["result_hash"]:
        raise RuntimeError("result_hash de avaliação familiar não confere")
    return payload


def _source_from_experiment(
    experiment_key: str,
    experiment: dict[str, object],
    *,
    family_evaluation_key: str | None,
    family_case_id: str | None,
    family_signal: bool,
) -> HistoricalEvidenceSource:
    history = experiment.get("history") or {}
    return HistoricalEvidenceSource(
        experiment_key=experiment_key,
        family_evaluation_key=family_evaluation_key,
        family_case_id=family_case_id,
        family_signal=family_signal,
        history_fingerprint=str(history.get("fingerprint_sha256") or "") or None,
        code_revision=(
            None if experiment.get("code_revision") is None else str(experiment.get("code_revision"))
        ),
    )


def _historical_evidence(
    conn: sqlite3.Connection,
    tables: set[str],
    champion: ChampionIdentity,
) -> tuple[HistoricalEvidenceSource, MeanEvidence | None, bool, bool]:
    """Retorna source, backtest, leakage_controlled, multiple_testing_controlled."""
    empty = HistoricalEvidenceSource(None, None, None, False, None, None)
    if "experiment_records" not in tables:
        return empty, None, False, False

    experiment_rows = conn.execute(
        """
        SELECT experiment_key, result_hash, payload_hash, payload_json
        FROM experiment_records
        WHERE model_id=? AND model_version=?
        ORDER BY created_at DESC
        """,
        (champion.model_id, champion.model_version),
    ).fetchall()

    matching_experiments: dict[str, dict[str, object]] = {}
    for row in experiment_rows:
        payload = _verify_experiment_payload(row)
        if _experiment_matches_champion(payload, champion):
            matching_experiments[str(row["experiment_key"])] = payload

    if not matching_experiments:
        return empty, None, False, False

    if "benchmark_suite_evaluations" not in tables:
        experiment_key, experiment = next(iter(matching_experiments.items()))
        hits = tuple(int(point["hits"]) for point in experiment.get("points") or [])
        return (
            _source_from_experiment(
                experiment_key,
                experiment,
                family_evaluation_key=None,
                family_case_id=None,
                family_signal=False,
            ),
            _mean_evidence_from_hits(hits),
            True,
            False,
        )

    evaluations = conn.execute(
        """
        SELECT evaluation_key, result_hash, payload_hash, payload_json
        FROM benchmark_suite_evaluations
        ORDER BY created_at DESC
        """
    ).fetchall()

    controlled_fallback: tuple[str, dict[str, object], str, str] | None = None
    for evaluation_row in evaluations:
        evaluation = _verify_family_evaluation(evaluation_row)
        significant = set(str(value) for value in evaluation["holm_significant_cases"])
        for case in evaluation["cases"]:
            experiment_key = str(case.get("experiment_key") or "")
            experiment = matching_experiments.get(experiment_key)
            if experiment is None:
                continue
            family_case_id = str(case.get("case_id") or "")
            evaluation_key = str(evaluation_row["evaluation_key"])
            if controlled_fallback is None:
                controlled_fallback = (
                    experiment_key,
                    experiment,
                    evaluation_key,
                    family_case_id,
                )
            family_signal = bool(case.get("holm_significant")) and family_case_id in significant
            if not family_signal:
                continue
            hits = tuple(int(point["hits"]) for point in experiment.get("points") or [])
            return (
                _source_from_experiment(
                    experiment_key,
                    experiment,
                    family_evaluation_key=evaluation_key,
                    family_case_id=family_case_id,
                    family_signal=True,
                ),
                _mean_evidence_from_hits(hits),
                True,
                True,
            )

    if controlled_fallback is not None:
        experiment_key, experiment, evaluation_key, family_case_id = controlled_fallback
        hits = tuple(int(point["hits"]) for point in experiment.get("points") or [])
        return (
            _source_from_experiment(
                experiment_key,
                experiment,
                family_evaluation_key=evaluation_key,
                family_case_id=family_case_id,
                family_signal=False,
            ),
            _mean_evidence_from_hits(hits),
            True,
            True,
        )

    experiment_key, experiment = next(iter(matching_experiments.items()))
    hits = tuple(int(point["hits"]) for point in experiment.get("points") or [])
    return (
        _source_from_experiment(
            experiment_key,
            experiment,
            family_evaluation_key=None,
            family_case_id=None,
            family_signal=False,
        ),
        _mean_evidence_from_hits(hits),
        True,
        False,
    )


def _expected_payout(
    conn: sqlite3.Connection,
    *,
    contest_number: int,
    hits: int,
) -> Decimal:
    if hits < 11:
        return Decimal("0")
    row = conn.execute(
        "SELECT prize FROM prize_tiers WHERE contest_number=? AND hits=?",
        (contest_number, hits),
    ).fetchone()
    if row is None or row["prize"] is None:
        raise RuntimeError(
            f"premiação oficial ausente para concurso {contest_number}, faixa {hits}"
        )
    return Decimal(str(row["prize"]))


def _champion_economics(
    conn: sqlite3.Connection,
    tables: set[str],
    champion_hashes: tuple[str, ...],
) -> EconomicEvidence:
    if "virtual_wallet_entries" not in tables or not champion_hashes:
        return EconomicEvidence(0, "0", "0", "0", None)
    if "prize_tiers" not in tables:
        raise RuntimeError("prize_tiers ausente para validar carteira virtual")

    placeholders = ",".join("?" for _ in champion_hashes)
    rows = conn.execute(
        f"""
        SELECT w.prediction_hash, w.contest_number, w.hits,
               w.cost, w.payout, w.net,
               p.target_contest, e.hits AS evaluated_hits
        FROM virtual_wallet_entries w
        JOIN shadow_predictions p ON p.payload_hash = w.prediction_hash
        JOIN shadow_evaluations e ON e.prediction_hash = w.prediction_hash
        WHERE w.prediction_hash IN ({placeholders})
        ORDER BY w.contest_number
        """,
        champion_hashes,
    ).fetchall()

    total_cost = Decimal("0")
    total_payout = Decimal("0")
    for row in rows:
        contest_number = int(row["contest_number"])
        hits = int(row["hits"])
        if contest_number != int(row["target_contest"]):
            raise RuntimeError("carteira virtual diverge do concurso alvo do Champion")
        if hits != int(row["evaluated_hits"]):
            raise RuntimeError("carteira virtual diverge dos hits avaliados do Champion")

        expected_cost = simple_bet_cost(contest_number)
        expected_payout = _expected_payout(conn, contest_number=contest_number, hits=hits)
        expected_net = expected_payout - expected_cost
        stored_cost = Decimal(str(row["cost"]))
        stored_payout = Decimal(str(row["payout"]))
        stored_net = Decimal(str(row["net"]))
        if (
            stored_cost != expected_cost
            or stored_payout != expected_payout
            or stored_net != expected_net
        ):
            raise RuntimeError("lançamento econômico do Champion não confere com fonte oficial")
        total_cost += stored_cost
        total_payout += stored_payout

    net = total_payout - total_cost
    roi = None if total_cost == 0 else float(net / total_cost)
    return EconomicEvidence(
        observations=len(rows),
        total_cost=str(total_cost),
        total_payout=str(total_payout),
        net=str(net),
        roi=roi,
    )


def derive_scientific_gate(
    db_path: str | Path,
    *,
    plan_id: str | None = None,
) -> DerivedGateReport:
    db = Path(db_path)
    conn = _connect_ro(db)
    try:
        tables = _available_tables(conn)
        required = {"shadow_predictions", "shadow_evaluations"}
        missing = required - tables
        if missing:
            raise RuntimeError(f"tabelas Shadow ausentes: {sorted(missing)}")

        resolved_plan = _resolve_plan_id(conn, plan_id)
        champion, shadow_hits, champion_hashes = _load_champion(conn, plan_id=resolved_plan)
        historical_source, backtest, leakage_ok, multiple_testing_ok = _historical_evidence(
            conn,
            tables,
            champion,
        )
        shadow = _mean_evidence_from_hits(shadow_hits)
        economics = _champion_economics(conn, tables, champion_hashes)

        decision = evaluate_gate(
            GateInput(
                backtest=backtest,
                shadow=shadow,
                shadow_predictions=champion.evaluated,
                economic_roi=economics.roi,
                economic_observations=economics.observations,
                leakage_checks_passed=leakage_ok,
                multiple_testing_controlled=multiple_testing_ok,
                historical_family_signal=historical_source.family_signal,
                model_frozen=True,
            )
        )

        fingerprint_payload = {
            "champion": asdict(champion),
            "historical_source": asdict(historical_source),
            "backtest": None if backtest is None else asdict(backtest),
            "shadow": None if shadow is None else asdict(shadow),
            "economics": asdict(economics),
            "decision": {
                "status": decision.status.value,
                "reasons": list(decision.reasons),
            },
            "champion_prediction_hashes": list(champion_hashes),
        }
        evidence_fingerprint = _sha256_text(_canonical_json(fingerprint_payload))
        return DerivedGateReport(
            champion=champion,
            historical_source=historical_source,
            backtest=backtest,
            shadow=shadow,
            economics=economics,
            decision=decision,
            evidence_fingerprint=evidence_fingerprint,
        )
    finally:
        conn.close()
