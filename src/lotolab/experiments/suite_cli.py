"""CLI para executar suites científicas pré-registradas."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lotolab.experiments.suite_runner import run_benchmark_suite
from lotolab.experiments.suites import SUITES, get_suite


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-suite",
        description="Executa uma benchmark suite pré-registrada da LotoLab",
    )
    parser.add_argument("--db", type=Path, default=Path("data/lotolab.db"))
    parser.add_argument("--suite", choices=tuple(sorted(SUITES)), required=True)
    parser.add_argument(
        "--code-revision",
        required=True,
        help="commit efetivamente instalado, ex.: $(git rev-parse HEAD)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    suite = get_suite(args.suite)
    result = run_benchmark_suite(
        args.db,
        suite=suite,
        code_revision=args.code_revision,
    )
    print(
        json.dumps(
            {
                "suite_run_key": result.suite_run_key,
                "suite": f"{result.suite_id}@{result.suite_version}",
                "manifest_hash": result.manifest_hash,
                "history_fingerprint": result.history_fingerprint,
                "code_revision": result.code_revision,
                "stored_new_suite_run": result.stored_new_suite_run,
                "cases": [
                    {
                        "case_id": case.case_id,
                        "model": f"{case.model_id}@{case.model_version}",
                        "experiment_key": case.experiment_key,
                        "result_hash": case.result_hash,
                        "observations": case.observations,
                        "mean_hits": case.mean_hits,
                        "lift_hits": case.lift_hits,
                        "stored_new_experiment": case.stored_new_experiment,
                        "reused_experiment": case.reused_experiment,
                    }
                    for case in result.cases
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
