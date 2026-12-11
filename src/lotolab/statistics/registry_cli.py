"""CLI read-only para consultar o Feature Registry."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from lotolab.statistics.registry import registry_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-features",
        description="Consulta o Feature Registry versionado da LotoLab.",
    )
    parser.add_argument("--family")
    parser.add_argument(
        "--status",
        choices=("experimental", "accepted", "rejected", "retired"),
    )
    parser.add_argument(
        "--implementation-status",
        choices=("implemented", "partial", "planned"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = registry_report(
        family=args.family,
        status=args.status,
        implementation_status=args.implementation_status,
    )
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
