"""Healthcheck local da LotoLab.

Valida não apenas disponibilidade do SQLite, mas também integridade lógica e
criptográfica dos dados que sustentam a evidência científica.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path

from lotolab.evaluation.promotion_review_health import verify_promotion_reviews
from lotolab.evaluation.suite_family_health import verify_suite_family_evaluations


@dataclass(frozen=True, slots=True)
class HealthCheck:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True, slots=True)
class HealthReport:
    ok: bool
    checks: tuple[HealthCheck, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "checks": [asdict(check) for check in self.checks],
        }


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


def run_healthcheck(path: str | Path) -> HealthReport:
    db = Path(path).resolve()
    checks: list[HealthCheck] = []

    if not db.is_file():
        return HealthReport(
            ok=False,
            checks=(HealthCheck("database_exists", False, f"arquivo ausente: {db}"),),
        )

    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        quick = conn.execute("PRAGMA quick_check").fetchone()[0]
        checks.append(HealthCheck("sqlite_quick_check", quick == "ok", str(quick)))

        foreign = conn.execute("PRAGMA foreign_key_check").fetchall()
        checks.append(
            HealthCheck(
                "foreign_keys",
                not foreign,
                "ok" if not foreign else f"{len(foreign)} violações",
            )
        )

        tables = {
            str(row["name"])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        required = {
            "draws",
            "draw_numbers",
            "prize_tiers",
            "source_revisions",
            "shadow_predictions",
            "shadow_evaluations",
            "virtual_wallet_entries",
        }
        missing_tables = sorted(required - tables)
        checks.append(
            HealthCheck(
                "required_tables",
                not missing_tables,
                "ok" if not missing_tables else f"ausentes: {missing_tables}",
            )
        )
        if missing_tables:
            return HealthReport(ok=False, checks=tuple(checks))

        stats = conn.execute(
            "SELECT COUNT(*) total, MIN(contest_number) first_n, MAX(contest_number) last_n FROM draws"
        ).fetchone()
        total = int(stats["total"])
        first_n = stats["first_n"]
        last_n = stats["last_n"]
        checks.append(
            HealthCheck(
                "history_nonempty",
                total > 0,
                f"total={total}, first={first_n}, last={last_n}",
            )
        )

        if total > 0:
            numbers = {
                int(row["contest_number"])
                for row in conn.execute("SELECT contest_number FROM draws").fetchall()
            }
            expected = set(range(int(first_n), int(last_n) + 1))
            gaps = sorted(expected - numbers)
            checks.append(
                HealthCheck(
                    "contest_sequence",
                    not gaps,
                    "sem gaps" if not gaps else f"gaps: {gaps[:20]}",
                )
            )

            bad_draw_sizes = conn.execute(
                """
                SELECT d.contest_number, COUNT(n.number) qtd
                FROM draws d
                LEFT JOIN draw_numbers n ON n.contest_number = d.contest_number
                GROUP BY d.contest_number
                HAVING COUNT(n.number) != 15
                """
            ).fetchall()
            checks.append(
                HealthCheck(
                    "draw_size",
                    not bad_draw_sizes,
                    "15 dezenas por concurso"
                    if not bad_draw_sizes
                    else f"{len(bad_draw_sizes)} concursos inválidos",
                )
            )

        bad_source_hashes = 0
        source_rows = conn.execute(
            "SELECT source_hash, payload_json FROM source_revisions"
        ).fetchall()
        for row in source_rows:
            digest = _sha256_text(str(row["payload_json"]))
            if digest != row["source_hash"]:
                bad_source_hashes += 1
        checks.append(
            HealthCheck(
                "source_revision_hashes",
                bad_source_hashes == 0,
                f"verificados={len(source_rows)}, inválidos={bad_source_hashes}",
            )
        )

        bad_shadow_hashes = 0
        bad_shadow_payloads = 0
        shadow_rows = conn.execute(
            """
            SELECT payload_hash, target_contest, model_id, model_version, payload_json
            FROM shadow_predictions
            """
        ).fetchall()
        for row in shadow_rows:
            payload_json = str(row["payload_json"])
            if _sha256_text(payload_json) != row["payload_hash"]:
                bad_shadow_hashes += 1
                continue
            try:
                payload = json.loads(payload_json)
                payload_model = str(payload["model_id"])
                stored_model = str(row["model_id"])
                model_matches = stored_model in {payload_model, f"manual:{payload_model}"}
                if (
                    int(payload["target_contest"]) != int(row["target_contest"])
                    or str(payload["model_version"]) != str(row["model_version"])
                    or not model_matches
                ):
                    bad_shadow_payloads += 1
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                bad_shadow_payloads += 1
        checks.append(
            HealthCheck(
                "shadow_hashes",
                bad_shadow_hashes == 0,
                f"verificados={len(shadow_rows)}, inválidos={bad_shadow_hashes}",
            )
        )
        checks.append(
            HealthCheck(
                "shadow_payload_consistency",
                bad_shadow_payloads == 0,
                f"verificados={len(shadow_rows)}, inconsistentes={bad_shadow_payloads}",
            )
        )

        if "experiment_records" in tables:
            bad_experiment_hashes = 0
            bad_experiment_semantics = 0
            experiment_rows = conn.execute(
                """
                SELECT payload_hash, experiment_key, result_hash, experiment_type,
                       created_at, model_id, model_version,
                       history_first_contest, history_last_contest, history_fingerprint,
                       code_revision, observations, parameters_json, metrics_json, payload_json
                FROM experiment_records
                """
            ).fetchall()
            for row in experiment_rows:
                payload_json = str(row["payload_json"])
                if _sha256_text(payload_json) != row["payload_hash"]:
                    bad_experiment_hashes += 1
                    continue
                try:
                    payload = json.loads(payload_json)
                    key_payload = {
                        "experiment_type": payload["experiment_type"],
                        "model_id": payload["model_id"],
                        "model_version": payload["model_version"],
                        "parameters": payload["parameters"],
                        "history": payload["history"],
                        "code_revision": payload.get("code_revision"),
                    }
                    result_payload = {
                        "metrics": payload["metrics"],
                        "points": payload["points"],
                    }
                    calculated_key = _sha256_text(_canonical_json(key_payload))
                    calculated_result = _sha256_text(_canonical_json(result_payload))
                    history = payload["history"]
                    stored_parameters = json.loads(str(row["parameters_json"]))
                    stored_metrics = json.loads(str(row["metrics_json"]))
                    if (
                        calculated_key != row["experiment_key"]
                        or calculated_key != payload["experiment_key"]
                        or calculated_result != row["result_hash"]
                        or calculated_result != payload["result_hash"]
                        or str(payload["experiment_type"]) != str(row["experiment_type"])
                        or str(payload["created_at"]) != str(row["created_at"])
                        or str(payload["model_id"]) != str(row["model_id"])
                        or str(payload["model_version"]) != str(row["model_version"])
                        or int(history["first_contest"]) != int(row["history_first_contest"])
                        or int(history["last_contest"]) != int(row["history_last_contest"])
                        or str(history["fingerprint_sha256"]) != str(row["history_fingerprint"])
                        or payload.get("code_revision") != row["code_revision"]
                        or int(payload["metrics"]["observations"]) != int(row["observations"])
                        or payload["parameters"] != stored_parameters
                        or payload["metrics"] != stored_metrics
                    ):
                        bad_experiment_semantics += 1
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    bad_experiment_semantics += 1
            checks.append(
                HealthCheck(
                    "experiment_hashes",
                    bad_experiment_hashes == 0,
                    f"verificados={len(experiment_rows)}, inválidos={bad_experiment_hashes}",
                )
            )
            checks.append(
                HealthCheck(
                    "experiment_semantics",
                    bad_experiment_semantics == 0,
                    f"verificados={len(experiment_rows)}, inconsistentes={bad_experiment_semantics}",
                )
            )

        if "benchmark_suite_evaluations" in tables:
            family = verify_suite_family_evaluations(db)
            invalid_hashes = int(family["invalid_hashes"])
            invalid_semantics = int(family["invalid_semantics"])
            verified = int(family["verified"])
            checks.append(
                HealthCheck(
                    "suite_family_hashes",
                    invalid_hashes == 0,
                    f"verificados={verified}, inválidos={invalid_hashes}",
                )
            )
            checks.append(
                HealthCheck(
                    "suite_family_semantics",
                    invalid_semantics == 0,
                    f"verificados={verified}, inconsistentes={invalid_semantics}",
                )
            )

        if "champion_promotion_reviews" in tables:
            promotion = verify_promotion_reviews(db)
            invalid_hashes = int(promotion["invalid_hashes"])
            invalid_semantics = int(promotion["invalid_semantics"])
            verified = int(promotion["verified"])
            checks.append(
                HealthCheck(
                    "promotion_review_hashes",
                    invalid_hashes == 0,
                    f"verificados={verified}, inválidos={invalid_hashes}",
                )
            )
            checks.append(
                HealthCheck(
                    "promotion_review_semantics",
                    invalid_semantics == 0,
                    f"verificados={verified}, inconsistentes={invalid_semantics}",
                )
            )
    except sqlite3.DatabaseError as exc:
        checks.append(HealthCheck("sqlite_access", False, str(exc)))
    finally:
        conn.close()

    return HealthReport(ok=all(check.ok for check in checks), checks=tuple(checks))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Healthcheck local da LotoLab")
    parser.add_argument("--db", type=Path, default=Path("data/lotolab.db"))
    args = parser.parse_args(argv)
    report = run_healthcheck(args.db)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
