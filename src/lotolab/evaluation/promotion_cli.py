"""CLI da política pré-registrada de promoção do Shadow Champion."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lotolab.evaluation.promotion import (
    PromotionStatus,
    evaluate_champion_promotion,
    is_review_checkpoint,
)
from lotolab.evaluation.promotion_review import record_formal_promotion_review


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lotolab-promotion",
        description=(
            "Avalia um Challenger contra o Shadow Champion pela política v1. "
            "O comando nunca altera o CompetitionPlan."
        ),
    )
    parser.add_argument("--db", type=Path, default=Path("data/lotolab.db"))
    parser.add_argument("--plan-id", required=True)
    parser.add_argument("--challenger", required=True, dest="challenger_model_id")
    parser.add_argument("--family-evaluation-key", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    decision = evaluate_champion_promotion(
        args.db,
        plan_id=args.plan_id,
        challenger_model_id=args.challenger_model_id,
        family_evaluation_key=args.family_evaluation_key,
    )

    review_payload: dict[str, object] | None = None
    formal_status = decision.status in {
        PromotionStatus.NOT_ELIGIBLE,
        PromotionStatus.ELIGIBLE_FOR_PLAN_CHANGE,
    }
    at_checkpoint = is_review_checkpoint(decision.paired.paired_contests)

    if formal_status and at_checkpoint:
        record, stored = record_formal_promotion_review(args.db, decision)
        review_payload = {
            "recorded": stored,
            "review_key": record.review_key,
            "result_hash": record.result_hash,
            "payload_hash": record.payload_hash,
        }
    elif formal_status:
        review_payload = {
            "recorded": False,
            "reason": "decisão não corresponde a checkpoint formal registrável",
        }

    payload = {
        "decision": decision.to_dict(),
        "formal_review": review_payload,
        "plan_changed": False,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))

    # Status científico não é erro de processo. Retorno != 0 fica reservado para
    # exceções/integridade, não para ausência de evidência de promoção.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
