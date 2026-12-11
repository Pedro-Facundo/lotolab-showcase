"""CLI operacional do benchmark pré-registrado de Portfolio."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections.abc import Sequence
from pathlib import Path

from lotolab.experiments.ledger import history_fingerprint
from lotolab.portfolio.runner import run_historical_portfolio_benchmark
from lotolab.research.ledger import ResearchLedger, ResearchRecord
from lotolab.research.plan import research_plan_v1_fingerprint, research_plan_v1_manifest
from lotolab.storage.history import HistoryReader


_GIT_SHA_RE = re.compile(r"[0-9a-f]{40}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-portfolio-benchmark",
        description=(
            "Compara optimized, top_n e random concurso a concurso usando o "
            "ResearchPlan v1 pré-registrado."
        ),
    )
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument(
        "--record",
        action="store_true",
        help="persiste o resultado completo no Research Ledger append-only",
    )
    parser.add_argument(
        "--code-revision",
        default=None,
        help="SHA Git completo de 40 caracteres; obrigatório com --record",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="limita concursos somente para smoke/debug; incompatível com --record",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.record and not args.code_revision:
        raise SystemExit("--code-revision é obrigatório com --record")
    if args.record and _GIT_SHA_RE.fullmatch(str(args.code_revision)) is None:
        raise SystemExit("--code-revision deve ser um SHA Git completo de 40 caracteres")
    if args.record and args.limit is not None:
        raise SystemExit("execução parcial com --limit não pode ser registrada")

    plan = research_plan_v1_manifest()
    portfolio = plan["portfolio"]
    try:
        result = run_historical_portfolio_benchmark(
            args.db,
            model_id=str(portfolio["scientific_model"]),
            window=int(portfolio["window"]),
            min_train_size=int(portfolio["minimum_training_contests"]),
            candidate_count=int(portfolio["candidate_count"]),
            portfolio_size=int(portfolio["portfolio_size"]),
            science_weight=float(portfolio["science_weight"]),
            overlap_weight=float(portfolio["overlap_weight"]),
            crowd_weight=float(portfolio["crowd_weight"]),
            limit=args.limit,
        )
        record_payload = None
        if args.record:
            history = HistoryReader(args.db).load()
            history_sha, observations = history_fingerprint(args.db)
            if observations != len(history):
                raise RuntimeError("fingerprint não cobre o histórico completo")
            record = ResearchRecord.create(
                experiment_type="portfolio_policy_benchmark_v1",
                history_first_contest=history[0].contest_number,
                history_last_contest=history[-1].contest_number,
                history_fingerprint=history_sha,
                code_revision=args.code_revision,
                parameters=dict(result["parameters"]),
                result=result,
            )
            inserted = ResearchLedger(args.db).save(record)
            record_payload = {
                "inserted": inserted,
                "experiment_key": record.experiment_key,
                "result_hash": record.result_hash,
                "payload_hash": record.payload_hash,
            }
    except (FileNotFoundError, sqlite3.DatabaseError, ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2

    output = {
        "ok": True,
        "research_plan_fingerprint_sha256": research_plan_v1_fingerprint(),
        "partial": bool(result["partial"]),
        "benchmark_id": result["benchmark_id"],
        "model_id": result["model_id"],
        "model_version": result["model_version"],
        "parameters": result["parameters"],
        "summary": result["summary"],
        "record": record_payload,
    }
    print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
