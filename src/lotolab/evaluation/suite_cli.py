"""CLI para avaliação familiar de uma Benchmark Suite já registrada."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from lotolab.evaluation.suite_family import (
    DEFAULT_ALPHA,
    evaluate_and_record_suite_family,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-suite-evaluate",
        description=(
            "Avalia uma suite run contra o baseline matemático e corrige a família "
            "de estratégias por Holm-Bonferroni."
        ),
    )
    parser.add_argument("--db", type=Path, default=Path("data/lotolab.db"))
    parser.add_argument("--suite-run-key", required=True)
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        evaluation, stored = evaluate_and_record_suite_family(
            args.db,
            suite_run_key=args.suite_run_key,
            alpha=args.alpha,
        )
    except (FileNotFoundError, KeyError, RuntimeError, ValueError) as exc:
        print(
            json.dumps(
                {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                ensure_ascii=False,
            )
        )
        return 2

    ordered_cases = sorted(
        evaluation.cases,
        key=lambda item: (-item.mean_hits, item.case_id),
    )
    print(
        json.dumps(
            {
                "ok": True,
                "stored_new_evaluation": stored,
                "evaluation_key": evaluation.evaluation_key,
                "result_hash": evaluation.result_hash,
                "evaluator_version": evaluation.evaluator_version,
                "suite_run_key": evaluation.suite_run_key,
                "suite": f"{evaluation.suite_id}@{evaluation.suite_version}",
                "alpha": evaluation.alpha,
                "verdict": evaluation.verdict.value,
                "best_case_id": evaluation.best_case_id,
                "holm_significant_cases": list(evaluation.holm_significant_cases),
                "cases": [asdict(item) for item in ordered_cases],
                "warning": (
                    "best_case_id é apenas descritivo; esta avaliação não promove "
                    "Champion automaticamente"
                ),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
