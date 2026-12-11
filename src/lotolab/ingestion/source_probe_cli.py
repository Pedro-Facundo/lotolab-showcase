"""CLI read-only para verificar o contrato da fonte oficial da CAIXA."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from lotolab.ingestion.caixa import CaixaLotofacilClient
from lotolab.ingestion.source_contract import probe_caixa_source


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-source-probe",
        description="Consulta a CAIXA e valida o contrato sem escrever no SQLite.",
    )
    parser.add_argument("--contest", type=int, default=None)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--timeout", type=float, default=25.0)
    parser.add_argument(
        "--require-economic-ready",
        action="store_true",
        help="retorna código não-zero se rateio/arrecadação estiverem incompletos",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    client: CaixaLotofacilClient | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    if args.contest is not None and args.contest <= 0:
        raise SystemExit("--contest deve ser positivo")
    if args.timeout <= 0:
        raise SystemExit("--timeout deve ser positivo")

    api = client
    if api is None:
        kwargs = {"timeout": args.timeout}
        if args.base_url:
            kwargs["base_url"] = args.base_url
        api = CaixaLotofacilClient(**kwargs)

    report = probe_caixa_source(client=api, contest_number=args.contest)
    print(json.dumps(report.to_dict(), ensure_ascii=False, sort_keys=True))

    if not report.ingestion_compatible:
        return 2
    if args.require_economic_ready and not report.economic_ready:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
