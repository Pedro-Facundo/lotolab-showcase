"""CLI read-only para planejamento de poder estatístico."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from lotolab.evaluation.power import planning_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-power",
        description="Planeja MDE e tamanho de amostra contra o baseline da Lotofácil.",
    )
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--power", dest="desired_power", type=float, default=0.80)
    parser.add_argument("--comparisons", type=int, default=1)
    parser.add_argument(
        "--uplift",
        dest="uplifts",
        type=float,
        action="append",
        help="Uplift médio em acertos; pode ser repetido.",
    )
    parser.add_argument(
        "--sample-size",
        dest="sample_sizes",
        type=int,
        action="append",
        help="Tamanho de amostra a inspecionar; pode ser repetido.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    kwargs: dict[str, object] = {
        "alpha": args.alpha,
        "desired_power": args.desired_power,
        "comparisons": args.comparisons,
    }
    if args.uplifts is not None:
        kwargs["target_uplifts"] = tuple(args.uplifts)
    if args.sample_sizes is not None:
        kwargs["sample_sizes"] = tuple(args.sample_sizes)

    try:
        report = planning_report(**kwargs)
    except ValueError as exc:
        raise SystemExit(f"erro de planejamento: {exc}") from exc
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
