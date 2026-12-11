"""CLI para benchmarks formais registrados no Experiment Ledger."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lotolab.experiments.ledger import ExperimentLedger
from lotolab.experiments.service import run_recorded_backtest
from lotolab.models.factory import MODEL_IDS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-benchmark",
        description="Executa walk-forward formal e registra no Experiment Ledger",
    )
    parser.add_argument("--db", type=Path, default=Path("data/lotolab.db"))
    parser.add_argument("--model", choices=MODEL_IDS, required=True)
    parser.add_argument("--window", type=int, default=50)
    parser.add_argument("--min-train", type=int, default=200)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--code-revision",
        required=True,
        help="commit/revisão do código usado no benchmark, ex.: $(git rev-parse HEAD)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = run_recorded_backtest(
        args.db,
        model_id=args.model,
        window=args.window,
        min_train_size=args.min_train,
        base_seed=args.seed,
        code_revision=args.code_revision,
    )
    report = result.report
    print(
        json.dumps(
            {
                "stored": result.stored,
                "experiment_key": result.record.experiment_key,
                "result_hash": result.record.result_hash,
                "history_fingerprint": result.record.history_fingerprint,
                "code_revision": result.record.code_revision,
                "model": report.model_id,
                "version": report.model_version,
                "parameters": result.record.parameters,
                "observations": report.observations,
                "mean_hits": report.mean_hits,
                "expected_mean_hits": report.expected_mean_hits,
                "lift_hits": report.lift_hits,
                "standard_error": report.standard_error,
                "z_like": report.z_like,
                "mde_80_approx": report.mde_80_approx,
                "hit_counts": report.hit_counts,
                "ledger": ExperimentLedger(args.db).summary(),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
