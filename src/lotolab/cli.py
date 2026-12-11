"""Interface de linha de comando da LotoLab."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from lotolab.backtest.walk_forward import walk_forward
from lotolab.evaluation.wallet import VirtualWallet
from lotolab.ingestion.caixa import CaixaLotofacilClient
from lotolab.models.factory import MODEL_IDS, build_model
from lotolab.services.sync import SyncService
from lotolab.shadow.ledger import ShadowLedger
from lotolab.shadow.record import FrozenPrediction
from lotolab.reporting import number_report
from lotolab.services.cycle import CycleService
from lotolab.shadow.competition import Competitor, CompetitionPlan, ModelRole
from lotolab.statistics.associations import analyze_pairs
from lotolab.statistics.theory import hit_distribution, prize_range_probability
from lotolab.storage.history import HistoryReader
from lotolab.storage.sqlite import SQLiteStore


DEFAULT_DB = Path("data/lotolab.db")


def baseline_shadow_plan() -> CompetitionPlan:
    """Plano Shadow genérico: ranking de frequência (champion) x uniforme (baseline)."""
    return CompetitionPlan.build(
        "baseline-v1",
        (
            Competitor(build_model("frequency_rank"), ModelRole.SHADOW_CHAMPION),
            Competitor(build_model("uniform_random"), ModelRole.BASELINE),
        ),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab",
        description="Laboratório quantitativo de loterias",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help=f"caminho do SQLite (default: {DEFAULT_DB})",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="cria/valida o schema do banco local")
    sub.add_parser("status", help="mostra o estado da base local")
    sub.add_parser("theory", help="mostra o baseline hipergeométrico exato")

    sync = sub.add_parser("sync", help="sincroniza concursos com a CAIXA")
    sync.add_argument("--from-contest", type=int, default=None)
    sync.add_argument("--delay", type=float, default=0.20)

    cycle = sub.add_parser(
        "cycle",
        help="sincroniza, avalia Shadow pendente e congela o próximo plano de baselines",
    )
    cycle.add_argument("--from-contest", type=int, default=None)
    cycle.add_argument("--delay", type=float, default=0.20)
    cycle.add_argument("--local-only", action="store_true")

    analyze = sub.add_parser("analyze", help="calcula features descritivas da base atual")
    analyze.add_argument("--window", type=int, default=50)
    analyze.add_argument("--top-pairs", type=int, default=10)

    backtest = sub.add_parser("backtest", help="executa walk-forward de um modelo")
    backtest.add_argument("--model", choices=MODEL_IDS, default="frequency_rank")
    backtest.add_argument("--window", type=int, default=50)
    backtest.add_argument("--min-train", type=int, default=200)
    backtest.add_argument("--seed", type=int, default=0)

    freeze = sub.add_parser("shadow-freeze", help="congela previsão prospectiva manual")
    freeze.add_argument("--model", choices=MODEL_IDS, default="frequency_rank")
    freeze.add_argument("--window", type=int, default=50)
    freeze.add_argument("--target-contest", type=int, default=None)
    freeze.add_argument("--seed", type=int, default=None)

    evaluate = sub.add_parser("shadow-evaluate", help="confere previsões pendentes de um concurso")
    evaluate.add_argument("--contest", type=int, required=True)

    shadow_status = sub.add_parser("shadow-status", help="mostra placar prospectivo")
    shadow_status.add_argument("--model", choices=MODEL_IDS, default=None)

    return parser


def _sync(store: SQLiteStore, *, from_contest: int | None, delay: float):
    client = CaixaLotofacilClient()
    service = SyncService(store, client, delay_seconds=delay)

    def progress(index: int, total: int, message: str) -> None:
        print(f"[{index:>4}/{total:<4}] {message}")

    return service.sync(from_contest=from_contest, progress=progress)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = SQLiteStore(args.db)

    if args.command == "init-db":
        store.initialize()
        ShadowLedger(args.db).initialize()
        VirtualWallet(args.db).initialize()
        print(f"OK: banco inicializado em {args.db}")
        return 0

    if args.command == "status":
        store.initialize()
        ledger = ShadowLedger(args.db)
        ledger.initialize()
        payload = store.stats()
        payload["shadow"] = ledger.summary()
        payload["virtual_wallet"] = VirtualWallet(args.db).summary()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "theory":
        print(
            json.dumps(
                {
                    "expected_hits": 9.0,
                    "distribution": hit_distribution(),
                    "p_11_plus": prize_range_probability(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "sync":
        result = _sync(store, from_contest=args.from_contest, delay=args.delay)
        print(
            json.dumps(
                {
                    "remote_latest": result.remote_latest,
                    "requested_start": result.requested_start,
                    "fetched": result.fetched,
                    "changed": result.changed,
                    "unchanged": result.unchanged,
                    "complete": result.complete,
                    "gaps_after_sync": list(result.gaps_after_sync),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if result.complete else 2

    if args.command == "cycle":
        sync_payload = None
        if not args.local_only:
            sync_result = _sync(store, from_contest=args.from_contest, delay=args.delay)
            sync_payload = {
                "remote_latest": sync_result.remote_latest,
                "fetched": sync_result.fetched,
                "changed": sync_result.changed,
                "complete": sync_result.complete,
                "gaps_after_sync": list(sync_result.gaps_after_sync),
            }
            if not sync_result.complete:
                print(json.dumps({"sync": sync_payload}, ensure_ascii=False, indent=2))
                return 2
        cycle_result = CycleService(args.db).process(baseline_shadow_plan())
        print(
            json.dumps(
                {
                    "sync": sync_payload,
                    "cycle": {
                        "latest_contest": cycle_result.latest_contest,
                        "evaluated_predictions": cycle_result.evaluated_predictions,
                        "wallet_entries": cycle_result.wallet_entries,
                        "next_target_contest": cycle_result.next_target_contest,
                        "frozen_models": cycle_result.frozen_models,
                        "already_frozen_models": cycle_result.already_frozen_models,
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "analyze":
        history = HistoryReader(args.db).load()
        draws = [item.numbers for item in history]
        report = number_report(args.db, window=args.window)
        pairs = analyze_pairs(draws)[: args.top_pairs]
        print(
            json.dumps(
                {
                    "draws": report["draws"],
                    "window": args.window,
                    "numbers": [
                        {
                            "number": item["number"],
                            "frequency": item["frequency"],
                            "zscore": item["zscore"],
                        }
                        for item in report["numbers"]
                    ],
                    "top_pairs": [
                        {
                            "pair": [item.a, item.b],
                            "observed": item.observed,
                            "expected": item.expected,
                            "lift": item.lift,
                            "zscore": item.zscore,
                            "p_value": item.p_value,
                            "q_value": item.q_value,
                        }
                        for item in pairs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "backtest":
        history = HistoryReader(args.db).load()
        draws = [item.numbers for item in history]
        contests = [item.contest_number for item in history]
        model = build_model(args.model, window=args.window)
        report = walk_forward(
            draws,
            model,
            min_train_size=args.min_train,
            contest_numbers=contests,
            base_seed=args.seed,
        )
        print(
            json.dumps(
                {
                    "model": report.model_id,
                    "version": report.model_version,
                    "observations": report.observations,
                    "mean_hits": report.mean_hits,
                    "expected_mean_hits": report.expected_mean_hits,
                    "lift_hits": report.lift_hits,
                    "standard_error": report.standard_error,
                    "z_like": report.z_like,
                    "mde_80_approx": report.mde_80_approx,
                    "hit_counts": report.hit_counts,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "shadow-freeze":
        history = HistoryReader(args.db).load()
        if not history:
            raise SystemExit("base histórica vazia; execute sync antes")
        training_end = history[-1].contest_number
        target = args.target_contest or training_end + 1
        if target <= training_end:
            raise SystemExit("target-contest deve ser posterior ao último concurso conhecido")
        model = build_model(args.model, window=args.window)
        seed = args.seed if args.seed is not None else target
        prediction = model.predict([item.numbers for item in history], seed=seed)
        frozen = FrozenPrediction.create(
            target_contest=target,
            created_at=datetime.now(timezone.utc),
            training_end_contest=training_end,
            prediction=prediction,
        )
        changed = ShadowLedger(args.db).freeze(frozen)
        print(
            json.dumps(
                {
                    "frozen": changed,
                    "target_contest": target,
                    "training_end_contest": training_end,
                    "model": prediction.model_id,
                    "version": prediction.model_version,
                    "numbers": prediction.numbers,
                    "payload_hash": frozen.payload_hash,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "shadow-evaluate":
        history = HistoryReader(args.db).load(start=args.contest, end=args.contest)
        if len(history) != 1:
            raise SystemExit("concurso ainda não está disponível na base local")
        evaluations = ShadowLedger(args.db).evaluate_pending(
            target_contest=args.contest,
            actual_numbers=history[0].numbers,
            evaluated_at=datetime.now(timezone.utc),
        )
        wallet = VirtualWallet(args.db)
        economics = [
            wallet.record(
                prediction_hash=item.prediction_hash,
                contest_number=args.contest,
                hits=item.hits,
            )
            for item in evaluations
        ]
        print(
            json.dumps(
                {
                    "contest": args.contest,
                    "evaluated": len(evaluations),
                    "results": [
                        {
                            "prediction_hash": item.prediction_hash,
                            "hits": item.hits,
                            "cost": str(economic.cost),
                            "payout": str(economic.payout),
                            "net": str(economic.net),
                        }
                        for item, economic in zip(evaluations, economics)
                    ],
                    "wallet": wallet.summary(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "shadow-status":
        print(
            json.dumps(
                {
                    "shadow": ShadowLedger(args.db).summary(args.model),
                    "virtual_wallet": VirtualWallet(args.db).summary(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    raise AssertionError(f"comando não tratado: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
