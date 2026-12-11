"""CLI read-only do Scientific Gate derivado."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lotolab.evaluation.gate_service import derive_scientific_gate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-gate",
        description=(
            "Deriva o Scientific Gate diretamente dos ledgers auditados. "
            "O comando não grava no banco e não altera o Shadow Plan."
        ),
    )
    parser.add_argument("--db", type=Path, default=Path("data/lotolab.db"))
    parser.add_argument(
        "--plan-id",
        default=None,
        help="CompetitionPlan explícito; quando omitido usa o plano oficial mais recente",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = derive_scientific_gate(args.db, plan_id=args.plan_id)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
