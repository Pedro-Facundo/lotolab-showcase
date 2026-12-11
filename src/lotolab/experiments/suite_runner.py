"""Execução e persistência de suites de benchmark pré-registradas."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from lotolab.experiments.ledger import history_fingerprint
from lotolab.experiments.record import experiment_key_for
from lotolab.experiments.service import run_recorded_backtest
from lotolab.experiments.suites import BenchmarkSuite
from lotolab.models.factory import build_model, effective_model_parameters
from lotolab.storage.history import HistoryReader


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


def _suite_run_key(
    *,
    suite: BenchmarkSuite,
    history_fingerprint_value: str,
    code_revision: str,
) -> tuple[str, dict[str, object]]:
    key_payload: dict[str, object] = {
        "suite_id": suite.suite_id,
        "suite_version": suite.version,
        "manifest_hash": suite.manifest_hash,
        "history_fingerprint": history_fingerprint_value,
        "code_revision": code_revision,
    }
    return _sha256_text(_canonical_json(key_payload)), key_payload


@dataclass(frozen=True, slots=True)
class SuiteCaseResult:
    case_id: str
    experiment_key: str
    result_hash: str
    model_id: str
    model_version: str
    observations: int
    mean_hits: float
    lift_hits: float
    stored_new_experiment: bool
    reused_experiment: bool = False


@dataclass(frozen=True, slots=True)
class SuiteRunResult:
    suite_run_key: str
    suite_id: str
    suite_version: str
    manifest_hash: str
    history_fingerprint: str
    code_revision: str
    stored_new_suite_run: bool
    cases: tuple[SuiteCaseResult, ...]


class SuiteRunLedger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def initialize(self) -> None:
        conn = sqlite3.connect(self.path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS benchmark_suite_runs (
                    suite_run_key TEXT PRIMARY KEY,
                    suite_id TEXT NOT NULL,
                    suite_version TEXT NOT NULL,
                    manifest_hash TEXT NOT NULL,
                    history_fingerprint TEXT NOT NULL,
                    code_revision TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    result_hash TEXT NOT NULL,
                    results_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_hash TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_suite_runs_identity
                    ON benchmark_suite_runs(suite_id, suite_version, created_at);

                CREATE TRIGGER IF NOT EXISTS benchmark_suite_runs_no_update
                BEFORE UPDATE ON benchmark_suite_runs
                BEGIN
                    SELECT RAISE(ABORT, 'benchmark suite ledger is append-only');
                END;

                CREATE TRIGGER IF NOT EXISTS benchmark_suite_runs_no_delete
                BEFORE DELETE ON benchmark_suite_runs
                BEGIN
                    SELECT RAISE(ABORT, 'benchmark suite ledger is append-only');
                END;
                """
            )
            conn.commit()
        finally:
            conn.close()

    def load(
        self,
        *,
        suite: BenchmarkSuite,
        history_fingerprint_value: str,
        code_revision: str,
    ) -> SuiteRunResult | None:
        """Carrega uma execução exata já persistida sem recalcular experimentos."""
        suite_run_key, key_payload = _suite_run_key(
            suite=suite,
            history_fingerprint_value=history_fingerprint_value,
            code_revision=code_revision,
        )
        path = self.path.resolve()
        if not path.is_file():
            return None
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        try:
            table = conn.execute(
                """
                SELECT 1 FROM sqlite_master
                WHERE type='table' AND name='benchmark_suite_runs'
                """
            ).fetchone()
            if table is None:
                return None
            row = conn.execute(
                """
                SELECT suite_run_key, suite_id, suite_version, manifest_hash,
                       history_fingerprint, code_revision, result_hash,
                       results_json, payload_json, payload_hash
                FROM benchmark_suite_runs
                WHERE suite_run_key=?
                """,
                (suite_run_key,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None

        payload_json = str(row["payload_json"])
        results_json = str(row["results_json"])
        if _sha256_text(payload_json) != str(row["payload_hash"]):
            raise RuntimeError("suite reutilizável possui payload_hash inválido")
        if _sha256_text(results_json) != str(row["result_hash"]):
            raise RuntimeError("suite reutilizável possui result_hash inválido")

        payload = json.loads(payload_json)
        scientific_results = json.loads(results_json)
        if not isinstance(scientific_results, list):
            raise RuntimeError("suite reutilizável possui results_json inválido")
        if (
            str(row["suite_run_key"]) != suite_run_key
            or str(row["suite_id"]) != suite.suite_id
            or str(row["suite_version"]) != suite.version
            or str(row["manifest_hash"]) != suite.manifest_hash
            or str(row["history_fingerprint"]) != history_fingerprint_value
            or str(row["code_revision"]) != code_revision
            or payload.get("suite_run_key") != suite_run_key
            or payload.get("result_hash") != str(row["result_hash"])
            or payload.get("results") != scientific_results
            or any(payload.get(key) != value for key, value in key_payload.items())
        ):
            raise RuntimeError("suite reutilizável possui semântica divergente")

        expected_case_ids = [case.case_id for case in suite.cases]
        stored_case_ids = [str(item.get("case_id")) for item in scientific_results]
        if stored_case_ids != expected_case_ids:
            raise RuntimeError("suite reutilizável possui conjunto/ordem de cases divergente")

        cases: list[SuiteCaseResult] = []
        for item in scientific_results:
            case_id = str(item["case_id"])
            experiment_key = str(item["experiment_key"])
            cached = _cached_case_result(
                self.path,
                case_id=case_id,
                experiment_key=experiment_key,
            )
            if cached is None:
                raise RuntimeError(f"experimento da suite reutilizável ausente: {case_id}")
            if (
                cached.result_hash != str(item["result_hash"])
                or cached.model_id != str(item["model_id"])
                or cached.model_version != str(item["model_version"])
                or cached.observations != int(item["observations"])
                or cached.mean_hits != float(item["mean_hits"])
                or cached.lift_hits != float(item["lift_hits"])
            ):
                raise RuntimeError(f"experimento da suite reutilizável diverge: {case_id}")
            cases.append(cached)

        return SuiteRunResult(
            suite_run_key=suite_run_key,
            suite_id=suite.suite_id,
            suite_version=suite.version,
            manifest_hash=suite.manifest_hash,
            history_fingerprint=history_fingerprint_value,
            code_revision=code_revision,
            stored_new_suite_run=False,
            cases=tuple(cases),
        )

    def save(
        self,
        *,
        suite: BenchmarkSuite,
        history_fingerprint_value: str,
        code_revision: str,
        cases: tuple[SuiteCaseResult, ...],
        created_at: datetime | None = None,
    ) -> tuple[str, bool]:
        if not code_revision:
            raise ValueError("code_revision é obrigatório")
        timestamp = created_at or datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            raise ValueError("created_at deve possuir timezone")

        suite_run_key, key_payload = _suite_run_key(
            suite=suite,
            history_fingerprint_value=history_fingerprint_value,
            code_revision=code_revision,
        )
        scientific_results = [
            {
                "case_id": case.case_id,
                "experiment_key": case.experiment_key,
                "result_hash": case.result_hash,
                "model_id": case.model_id,
                "model_version": case.model_version,
                "observations": int(case.observations),
                "mean_hits": float(case.mean_hits),
                "lift_hits": float(case.lift_hits),
            }
            for case in cases
        ]
        results_json = _canonical_json(scientific_results)
        result_hash = _sha256_text(results_json)
        payload = {
            **key_payload,
            "suite_run_key": suite_run_key,
            "result_hash": result_hash,
            "created_at": timestamp.isoformat(),
            "results": scientific_results,
        }
        payload_json = _canonical_json(payload)
        payload_hash = _sha256_text(payload_json)

        self.initialize()
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            existing = conn.execute(
                "SELECT result_hash FROM benchmark_suite_runs WHERE suite_run_key = ?",
                (suite_run_key,),
            ).fetchone()
            if existing is not None:
                if str(existing["result_hash"]) != result_hash:
                    raise RuntimeError(
                        "mesma suite/dataset/revisão produziu resultado diferente"
                    )
                return suite_run_key, False

            conn.execute(
                """
                INSERT INTO benchmark_suite_runs(
                    suite_run_key, suite_id, suite_version, manifest_hash,
                    history_fingerprint, code_revision, created_at,
                    result_hash, results_json, payload_json, payload_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    suite_run_key,
                    suite.suite_id,
                    suite.version,
                    suite.manifest_hash,
                    history_fingerprint_value,
                    code_revision,
                    timestamp.isoformat(),
                    result_hash,
                    results_json,
                    payload_json,
                    payload_hash,
                ),
            )
            conn.commit()
            return suite_run_key, True
        finally:
            conn.close()


def _cached_case_result(
    db_path: str | Path,
    *,
    case_id: str,
    experiment_key: str,
) -> SuiteCaseResult | None:
    path = Path(db_path).resolve()
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        table = conn.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type='table' AND name='experiment_records'
            """
        ).fetchone()
        if table is None:
            return None
        row = conn.execute(
            """
            SELECT experiment_key, result_hash, payload_hash, payload_json,
                   model_id, model_version, observations, metrics_json
            FROM experiment_records
            WHERE experiment_key=?
            """,
            (experiment_key,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None

    payload_json = str(row["payload_json"])
    if _sha256_text(payload_json) != str(row["payload_hash"]):
        raise RuntimeError("experimento reutilizável possui payload_hash inválido")
    payload = json.loads(payload_json)
    if str(payload.get("experiment_key")) != experiment_key:
        raise RuntimeError("experimento reutilizável possui experiment_key divergente")
    result_payload = {"metrics": payload["metrics"], "points": payload["points"]}
    calculated_result = _sha256_text(_canonical_json(result_payload))
    if calculated_result != str(row["result_hash"]) or calculated_result != payload["result_hash"]:
        raise RuntimeError("experimento reutilizável possui result_hash inválido")
    metrics = json.loads(str(row["metrics_json"]))
    if metrics != payload["metrics"]:
        raise RuntimeError("experimento reutilizável possui métricas divergentes")

    return SuiteCaseResult(
        case_id=case_id,
        experiment_key=experiment_key,
        result_hash=calculated_result,
        model_id=str(row["model_id"]),
        model_version=str(row["model_version"]),
        observations=int(row["observations"]),
        mean_hits=float(metrics["mean_hits"]),
        lift_hits=float(metrics["lift_hits"]),
        stored_new_experiment=False,
        reused_experiment=True,
    )


def run_benchmark_suite(
    db_path: str | Path,
    *,
    suite: BenchmarkSuite,
    code_revision: str,
) -> SuiteRunResult:
    if not code_revision:
        raise ValueError("code_revision é obrigatório")
    history = HistoryReader(db_path).load()
    if not history:
        raise ValueError("histórico vazio")
    contests = [draw.contest_number for draw in history]
    fingerprint, count = history_fingerprint(
        db_path,
        start_contest=contests[0],
        end_contest=contests[-1],
    )
    if count != len(history):
        raise RuntimeError("fingerprint histórico incompleto")

    ledger = SuiteRunLedger(db_path)
    existing_run = ledger.load(
        suite=suite,
        history_fingerprint_value=fingerprint,
        code_revision=code_revision,
    )
    if existing_run is not None:
        return existing_run

    results: list[SuiteCaseResult] = []
    for case in suite.cases:
        model = build_model(case.model_id, window=case.window)
        parameters = {
            "model": effective_model_parameters(model),
            "backtest": {
                "min_train_size": case.min_train_size,
                "base_seed": case.base_seed,
            },
        }
        expected_key = experiment_key_for(
            experiment_type="walk_forward",
            model_id=model.model_id,
            model_version=model.model_version,
            parameters=parameters,
            history_first_contest=contests[0],
            history_last_contest=contests[-1],
            history_fingerprint=fingerprint,
            code_revision=code_revision,
        )
        cached = _cached_case_result(
            db_path,
            case_id=case.case_id,
            experiment_key=expected_key,
        )
        if cached is not None:
            results.append(cached)
            continue

        recorded = run_recorded_backtest(
            db_path,
            model_id=case.model_id,
            window=case.window,
            min_train_size=case.min_train_size,
            base_seed=case.base_seed,
            code_revision=code_revision,
        )
        if recorded.record.experiment_key != expected_key:
            raise RuntimeError("chave prevista diverge do experimento executado")
        results.append(
            SuiteCaseResult(
                case_id=case.case_id,
                experiment_key=recorded.record.experiment_key,
                result_hash=recorded.record.result_hash,
                model_id=recorded.report.model_id,
                model_version=recorded.report.model_version,
                observations=int(recorded.report.observations),
                mean_hits=float(recorded.report.mean_hits),
                lift_hits=float(recorded.report.lift_hits),
                stored_new_experiment=recorded.stored,
                reused_experiment=False,
            )
        )

    case_tuple = tuple(results)
    suite_run_key, stored = ledger.save(
        suite=suite,
        history_fingerprint_value=fingerprint,
        code_revision=code_revision,
        cases=case_tuple,
    )
    return SuiteRunResult(
        suite_run_key=suite_run_key,
        suite_id=suite.suite_id,
        suite_version=suite.version,
        manifest_hash=suite.manifest_hash,
        history_fingerprint=fingerprint,
        code_revision=code_revision,
        stored_new_suite_run=stored,
        cases=case_tuple,
    )
