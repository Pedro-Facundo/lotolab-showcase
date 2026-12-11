"""Avaliação familiar de Benchmark Suites pré-registradas.

A unidade de interpretação não é "o maior mean_hits". Cada estratégia recebe um
teste unilateral contra o baseline matemático da Lotofácil e a família inteira é
corrigida por Holm-Bonferroni. O método é definido antes da primeira execução na
base oficial completa.

Sob sorteios justos e independentes, qualquer conjunto de 15 dezenas escolhido
somente com informação passada possui, condicionalmente ao passado, média 9 e
variância 1,5 de acertos no concurso seguinte. Para amostras de walk-forward o
p-value usa aproximação Normal com essa variância nula conhecida e correção de
continuidade. Holm controla FWER mesmo sem independência entre estratégias.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from statistics import mean, stdev
from typing import Sequence

from lotolab.statistics.theory import expected_hits, variance_hits


EVALUATOR_VERSION = "suite-family-v1.0.0"
DEFAULT_ALPHA = 0.05
MIN_INFERENCE_OBSERVATIONS = 30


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


class FamilyVerdict(StrEnum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    NO_FAMILY_SIGNAL = "NO_FAMILY_SIGNAL"
    FAMILY_CANDIDATE_SIGNAL = "FAMILY_CANDIDATE_SIGNAL"


@dataclass(frozen=True, slots=True)
class StrategyEvidence:
    case_id: str
    experiment_key: str
    model_id: str
    model_version: str
    observations: int
    total_hits: int
    mean_hits: float
    lift_hits: float
    empirical_se: float | None
    empirical_ci95_low: float | None
    empirical_ci95_high: float | None
    null_z: float | None
    p_one_sided: float | None
    holm_adjusted_p: float | None
    bh_q_value: float | None
    holm_significant: bool


@dataclass(frozen=True, slots=True)
class SuiteFamilyEvaluation:
    evaluation_key: str
    result_hash: str
    evaluator_version: str
    suite_run_key: str
    suite_id: str
    suite_version: str
    manifest_hash: str
    history_fingerprint: str
    code_revision: str
    alpha: float
    verdict: FamilyVerdict
    best_case_id: str | None
    holm_significant_cases: tuple[str, ...]
    cases: tuple[StrategyEvidence, ...]
    created_at: datetime
    payload_json: str
    payload_hash: str

    def verify(self) -> bool:
        if _sha256_text(self.payload_json) != self.payload_hash:
            return False
        try:
            payload = json.loads(self.payload_json)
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
            return (
                calculated_key == self.evaluation_key == payload["evaluation_key"]
                and calculated_result == self.result_hash == payload["result_hash"]
                and payload["verdict"] == self.verdict.value
                and payload["created_at"] == self.created_at.isoformat()
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return False


@dataclass(frozen=True, slots=True)
class _RawCase:
    case_id: str
    experiment_key: str
    model_id: str
    model_version: str
    hits: tuple[int, ...]


def _normal_survival(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _one_sided_null_p(hits: Sequence[int]) -> tuple[float | None, float | None]:
    n = len(hits)
    if n < MIN_INFERENCE_OBSERVATIONS:
        return None, None
    observed_total = sum(hits)
    null_mean_total = n * expected_hits()
    null_sd_total = math.sqrt(n * variance_hits())
    if null_sd_total <= 0:
        return None, None

    # P(S >= observed_total). A correção -0,5 aproxima a cauda discreta superior.
    z = (observed_total - 0.5 - null_mean_total) / null_sd_total
    return z, min(1.0, max(0.0, _normal_survival(z)))


def _empirical_uncertainty(
    values: Sequence[int],
) -> tuple[float | None, float | None, float | None]:
    if len(values) < 2:
        return None, None, None
    observed = mean(values)
    se = stdev(values) / math.sqrt(len(values))
    return se, observed - 1.96 * se, observed + 1.96 * se


def holm_adjust(p_values: Sequence[float]) -> tuple[float, ...]:
    """p-values ajustados por Holm-Bonferroni, preservando a ordem original."""
    if any(not 0.0 <= p <= 1.0 for p in p_values):
        raise ValueError("p-values devem estar entre 0 e 1")
    m = len(p_values)
    if m == 0:
        return ()
    order = sorted(range(m), key=lambda i: (p_values[i], i))
    adjusted = [1.0] * m
    running = 0.0
    for rank, index in enumerate(order):
        candidate = min(1.0, (m - rank) * p_values[index])
        running = max(running, candidate)
        adjusted[index] = running
    return tuple(adjusted)


def benjamini_hochberg(p_values: Sequence[float]) -> tuple[float, ...]:
    """q-values BH exploratórios. Holm continua sendo o gate familiar primário."""
    if any(not 0.0 <= p <= 1.0 for p in p_values):
        raise ValueError("p-values devem estar entre 0 e 1")
    m = len(p_values)
    if m == 0:
        return ()
    order = sorted(range(m), key=lambda i: (p_values[i], i))
    adjusted = [1.0] * m
    running = 1.0
    for reverse_rank in range(m - 1, -1, -1):
        index = order[reverse_rank]
        rank = reverse_rank + 1
        candidate = min(1.0, p_values[index] * m / rank)
        running = min(running, candidate)
        adjusted[index] = running
    return tuple(adjusted)


def _load_suite_run(
    db_path: Path,
    suite_run_key: str,
) -> tuple[sqlite3.Row, list[dict[str, object]]]:
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        row = conn.execute(
            """
            SELECT suite_run_key, suite_id, suite_version, manifest_hash,
                   history_fingerprint, code_revision, result_hash,
                   results_json, payload_json, payload_hash
            FROM benchmark_suite_runs
            WHERE suite_run_key = ?
            """,
            (suite_run_key,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise KeyError(f"suite_run_key não encontrado: {suite_run_key}")
    payload_json = str(row["payload_json"])
    results_json = str(row["results_json"])
    if _sha256_text(payload_json) != str(row["payload_hash"]):
        raise RuntimeError("payload_hash da suite não confere")
    if _sha256_text(results_json) != str(row["result_hash"]):
        raise RuntimeError("result_hash da suite não confere")
    results = json.loads(results_json)
    if not isinstance(results, list) or not results:
        raise RuntimeError("suite run não possui resultados válidos")
    return row, results


def _load_experiment_case(
    db_path: Path,
    *,
    case_id: str,
    experiment_key: str,
    expected_result_hash: str,
    expected_history_fingerprint: str,
    expected_code_revision: str,
) -> _RawCase:
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        row = conn.execute(
            """
            SELECT experiment_key, result_hash, payload_hash, payload_json
            FROM experiment_records
            WHERE experiment_key = ?
            """,
            (experiment_key,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise RuntimeError(f"experimento ausente para case {case_id}")
    payload_json = str(row["payload_json"])
    if _sha256_text(payload_json) != str(row["payload_hash"]):
        raise RuntimeError(f"payload_hash inválido no case {case_id}")
    if str(row["result_hash"]) != expected_result_hash:
        raise RuntimeError(f"result_hash diverge no case {case_id}")

    payload = json.loads(payload_json)
    if payload.get("experiment_key") != experiment_key:
        raise RuntimeError(f"experiment_key interno diverge no case {case_id}")
    if payload.get("result_hash") != expected_result_hash:
        raise RuntimeError(f"result_hash interno diverge no case {case_id}")
    history = payload.get("history") or {}
    if history.get("fingerprint_sha256") != expected_history_fingerprint:
        raise RuntimeError(f"fingerprint histórico diverge no case {case_id}")
    if payload.get("code_revision") != expected_code_revision:
        raise RuntimeError(f"code_revision diverge no case {case_id}")

    points = payload.get("points")
    if not isinstance(points, list) or not points:
        raise RuntimeError(f"pontos ausentes no case {case_id}")
    hits = tuple(int(point["hits"]) for point in points)
    if any(value < 5 or value > 15 for value in hits):
        raise RuntimeError(f"hits inválidos no case {case_id}")
    metrics = payload.get("metrics") or {}
    if int(metrics.get("observations", -1)) != len(hits):
        raise RuntimeError(f"observations diverge dos pontos no case {case_id}")

    return _RawCase(
        case_id=case_id,
        experiment_key=experiment_key,
        model_id=str(payload["model_id"]),
        model_version=str(payload["model_version"]),
        hits=hits,
    )


def evaluate_suite_family(
    db_path: str | Path,
    *,
    suite_run_key: str,
    alpha: float = DEFAULT_ALPHA,
    created_at: datetime | None = None,
) -> SuiteFamilyEvaluation:
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha deve estar entre 0 e 1")
    db = Path(db_path)
    if not db.is_file():
        raise FileNotFoundError(db)

    suite_row, suite_results = _load_suite_run(db, suite_run_key)
    history_fingerprint = str(suite_row["history_fingerprint"])
    code_revision = str(suite_row["code_revision"])

    raw_cases: list[_RawCase] = []
    for item in suite_results:
        raw_cases.append(
            _load_experiment_case(
                db,
                case_id=str(item["case_id"]),
                experiment_key=str(item["experiment_key"]),
                expected_result_hash=str(item["result_hash"]),
                expected_history_fingerprint=history_fingerprint,
                expected_code_revision=code_revision,
            )
        )

    raw_p: list[float | None] = []
    base_rows: list[dict[str, object]] = []
    for case in raw_cases:
        n = len(case.hits)
        observed = mean(case.hits)
        empirical_se, ci_low, ci_high = _empirical_uncertainty(case.hits)
        z, p = _one_sided_null_p(case.hits)
        raw_p.append(p)
        base_rows.append(
            {
                "case": case,
                "n": n,
                "total_hits": sum(case.hits),
                "mean_hits": observed,
                "lift_hits": observed - expected_hits(),
                "empirical_se": empirical_se,
                "ci_low": ci_low,
                "ci_high": ci_high,
                "z": z,
                "p": p,
            }
        )

    inferential_indexes = [i for i, value in enumerate(raw_p) if value is not None]
    inferential_p = [float(raw_p[i]) for i in inferential_indexes]
    holm_values = holm_adjust(inferential_p)
    bh_values = benjamini_hochberg(inferential_p)
    holm_by_index = {
        index: holm_values[pos] for pos, index in enumerate(inferential_indexes)
    }
    bh_by_index = {
        index: bh_values[pos] for pos, index in enumerate(inferential_indexes)
    }

    evidences: list[StrategyEvidence] = []
    for index, row in enumerate(base_rows):
        case = row["case"]
        assert isinstance(case, _RawCase)
        holm_p = holm_by_index.get(index)
        bh_q = bh_by_index.get(index)
        significant = (
            holm_p is not None
            and holm_p <= alpha
            and float(row["lift_hits"]) > 0.0
        )
        evidences.append(
            StrategyEvidence(
                case_id=case.case_id,
                experiment_key=case.experiment_key,
                model_id=case.model_id,
                model_version=case.model_version,
                observations=int(row["n"]),
                total_hits=int(row["total_hits"]),
                mean_hits=float(row["mean_hits"]),
                lift_hits=float(row["lift_hits"]),
                empirical_se=(
                    None
                    if row["empirical_se"] is None
                    else float(row["empirical_se"])
                ),
                empirical_ci95_low=(
                    None if row["ci_low"] is None else float(row["ci_low"])
                ),
                empirical_ci95_high=(
                    None if row["ci_high"] is None else float(row["ci_high"])
                ),
                null_z=(None if row["z"] is None else float(row["z"])),
                p_one_sided=(None if row["p"] is None else float(row["p"])),
                holm_adjusted_p=holm_p,
                bh_q_value=bh_q,
                holm_significant=significant,
            )
        )

    evidence_tuple = tuple(evidences)
    significant_cases = tuple(
        item.case_id for item in evidence_tuple if item.holm_significant
    )
    inferential_count = len(inferential_indexes)
    if inferential_count != len(evidence_tuple):
        verdict = FamilyVerdict.INSUFFICIENT_DATA
    elif significant_cases:
        verdict = FamilyVerdict.FAMILY_CANDIDATE_SIGNAL
    else:
        verdict = FamilyVerdict.NO_FAMILY_SIGNAL

    best_case_id = None
    if evidence_tuple:
        best_case_id = max(
            evidence_tuple,
            key=lambda item: (
                item.mean_hits,
                -(item.holm_adjusted_p if item.holm_adjusted_p is not None else 1.0),
                item.case_id,
            ),
        ).case_id

    timestamp = created_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise ValueError("created_at deve possuir timezone")
    key_payload = {
        "evaluator_version": EVALUATOR_VERSION,
        "suite_run_key": suite_run_key,
        "alpha": alpha,
    }
    evaluation_key = _sha256_text(_canonical_json(key_payload))
    cases_payload = [asdict(item) for item in evidence_tuple]
    method = {
        "null_mean_hits": expected_hits(),
        "null_variance_hits": variance_hits(),
        "p_value": (
            "one-sided Normal approximation using known null variance + "
            "continuity correction"
        ),
        "family_gate": "Holm-Bonferroni FWER",
        "exploratory": "Benjamini-Hochberg q-value",
        "alpha": alpha,
        "minimum_observations": MIN_INFERENCE_OBSERVATIONS,
        "warning": "best_case_id is descriptive and never promotes Champion automatically",
    }
    result_payload = {
        "verdict": verdict.value,
        "best_case_id": best_case_id,
        "holm_significant_cases": list(significant_cases),
        "method": method,
        "cases": cases_payload,
    }
    result_hash = _sha256_text(_canonical_json(result_payload))
    payload = {
        **key_payload,
        "evaluation_key": evaluation_key,
        "result_hash": result_hash,
        "suite_id": str(suite_row["suite_id"]),
        "suite_version": str(suite_row["suite_version"]),
        "manifest_hash": str(suite_row["manifest_hash"]),
        "history_fingerprint": history_fingerprint,
        "code_revision": code_revision,
        "created_at": timestamp.isoformat(),
        **result_payload,
    }
    payload_json = _canonical_json(payload)
    result = SuiteFamilyEvaluation(
        evaluation_key=evaluation_key,
        result_hash=result_hash,
        evaluator_version=EVALUATOR_VERSION,
        suite_run_key=suite_run_key,
        suite_id=str(suite_row["suite_id"]),
        suite_version=str(suite_row["suite_version"]),
        manifest_hash=str(suite_row["manifest_hash"]),
        history_fingerprint=history_fingerprint,
        code_revision=code_revision,
        alpha=alpha,
        verdict=verdict,
        best_case_id=best_case_id,
        holm_significant_cases=significant_cases,
        cases=evidence_tuple,
        created_at=timestamp,
        payload_json=payload_json,
        payload_hash=_sha256_text(payload_json),
    )
    if not result.verify():
        raise RuntimeError("avaliação familiar produzida falhou na verificação interna")
    return result


class SuiteFamilyEvaluationLedger:
    """Persistência append-only das interpretações de uma suite run."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def initialize(self) -> None:
        conn = sqlite3.connect(self.path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS benchmark_suite_evaluations (
                    evaluation_key TEXT PRIMARY KEY,
                    result_hash TEXT NOT NULL,
                    evaluator_version TEXT NOT NULL,
                    suite_run_key TEXT NOT NULL,
                    alpha REAL NOT NULL,
                    verdict TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    FOREIGN KEY(suite_run_key)
                        REFERENCES benchmark_suite_runs(suite_run_key)
                        ON DELETE RESTRICT
                );

                CREATE INDEX IF NOT EXISTS idx_suite_evaluations_run
                    ON benchmark_suite_evaluations(suite_run_key, evaluator_version);

                CREATE TRIGGER IF NOT EXISTS benchmark_suite_evaluations_no_update
                BEFORE UPDATE ON benchmark_suite_evaluations
                BEGIN
                    SELECT RAISE(ABORT, 'benchmark suite evaluation ledger is append-only');
                END;

                CREATE TRIGGER IF NOT EXISTS benchmark_suite_evaluations_no_delete
                BEFORE DELETE ON benchmark_suite_evaluations
                BEGIN
                    SELECT RAISE(ABORT, 'benchmark suite evaluation ledger is append-only');
                END;
                """
            )
            conn.commit()
        finally:
            conn.close()

    def save(self, evaluation: SuiteFamilyEvaluation) -> bool:
        if not evaluation.verify():
            raise ValueError("avaliação familiar inválida")
        self.initialize()
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            existing = conn.execute(
                """
                SELECT result_hash FROM benchmark_suite_evaluations
                WHERE evaluation_key=?
                """,
                (evaluation.evaluation_key,),
            ).fetchone()
            if existing is not None:
                if str(existing["result_hash"]) != evaluation.result_hash:
                    raise RuntimeError(
                        "mesma suite/evaluator/alpha produziu interpretação diferente; "
                        "possível não-determinismo ou mudança não versionada"
                    )
                return False
            conn.execute(
                """
                INSERT INTO benchmark_suite_evaluations(
                    evaluation_key, result_hash, evaluator_version,
                    suite_run_key, alpha, verdict, created_at,
                    payload_json, payload_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evaluation.evaluation_key,
                    evaluation.result_hash,
                    evaluation.evaluator_version,
                    evaluation.suite_run_key,
                    evaluation.alpha,
                    evaluation.verdict.value,
                    evaluation.created_at.isoformat(),
                    evaluation.payload_json,
                    evaluation.payload_hash,
                ),
            )
            conn.commit()
            return True
        finally:
            conn.close()


def evaluate_and_record_suite_family(
    db_path: str | Path,
    *,
    suite_run_key: str,
    alpha: float = DEFAULT_ALPHA,
) -> tuple[SuiteFamilyEvaluation, bool]:
    evaluation = evaluate_suite_family(
        db_path,
        suite_run_key=suite_run_key,
        alpha=alpha,
    )
    stored = SuiteFamilyEvaluationLedger(db_path).save(evaluation)
    return evaluation, stored
