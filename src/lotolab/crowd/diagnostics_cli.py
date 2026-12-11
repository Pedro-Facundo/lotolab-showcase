"""CLI read-only por padrão para o preflight do futuro Crowd Popularity Model."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections.abc import Sequence
from pathlib import Path

from lotolab.crowd.diagnostics import crowd_diagnostics
from lotolab.experiments.ledger import history_fingerprint
from lotolab.research.ledger import ResearchLedger, ResearchRecord
from lotolab.research.plan import research_plan_v1_fingerprint, research_plan_v1_manifest
from lotolab.storage.history import HistoryReader


_GIT_SHA_RE = re.compile(r"[0-9a-f]{40}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-crowd-diagnostics",
        description=(
            "Inspeciona exposição, dispersão e zeros da contagem de ganhadores "
            "de 14 pontos sem escolher uma família inferencial."
        ),
    )
    parser.add_argument(
        "--db",
        type=Path,
        required=True,
        help="Caminho do SQLite da LotoLab; aberto somente para leitura por padrão.",
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="persiste o diagnóstico no Research Ledger append-only",
    )
    parser.add_argument(
        "--code-revision",
        default=None,
        help="SHA Git completo de 40 caracteres; obrigatório com --record",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.record and not args.code_revision:
        raise SystemExit("--code-revision é obrigatório com --record")
    if args.record and _GIT_SHA_RE.fullmatch(str(args.code_revision)) is None:
        raise SystemExit("--code-revision deve ser um SHA Git completo de 40 caracteres")
    try:
        report = crowd_diagnostics(args.db)
        if not args.record:
            print(json.dumps(report, ensure_ascii=False, sort_keys=True))
            return 0

        history = HistoryReader(args.db).load()
        if not history:
            raise ValueError("histórico vazio")
        history_sha, observations = history_fingerprint(args.db)
        if observations != len(history):
            raise RuntimeError("fingerprint não cobre o histórico completo")
        plan = research_plan_v1_manifest()
        record = ResearchRecord.create(
            experiment_type="crowd_specification_diagnostic_v1",
            history_first_contest=history[0].contest_number,
            history_last_contest=history[-1].contest_number,
            history_fingerprint=history_sha,
            code_revision=args.code_revision,
            parameters=dict(plan["crowd"]),
            result=report,
        )
        inserted = ResearchLedger(args.db).save(record)
    except (FileNotFoundError, sqlite3.DatabaseError, ValueError, RuntimeError) as exc:
        raise SystemExit(f"erro no diagnóstico de crowd: {exc}") from exc

    print(
        json.dumps(
            {
                **report,
                "research_plan_fingerprint_sha256": research_plan_v1_fingerprint(),
                "research_record": {
                    "inserted": inserted,
                    "experiment_key": record.experiment_key,
                    "result_hash": record.result_hash,
                    "payload_hash": record.payload_hash,
                },
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
