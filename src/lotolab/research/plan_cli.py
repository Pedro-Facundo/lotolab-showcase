"""CLI para inspecionar o ResearchPlan pré-registrado."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from lotolab.research.plan import research_plan_v1_fingerprint, research_plan_v1_manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lotolab-research-plan",
        description="Mostra o ResearchPlan v1 e seu fingerprint SHA-256.",
    )
    parser.add_argument(
        "--fingerprint-only",
        action="store_true",
        help="imprime somente o SHA-256 do manifesto pré-registrado",
    )
    args = parser.parse_args(argv)
    fingerprint = research_plan_v1_fingerprint()
    if args.fingerprint_only:
        print(fingerprint)
        return 0
    print(
        json.dumps(
            {
                "fingerprint_sha256": fingerprint,
                "manifest": research_plan_v1_manifest(),
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
