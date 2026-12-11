from datetime import datetime, timezone

import pytest

from lotolab.models.base import Prediction
from lotolab.shadow.ledger import ShadowLedger
from lotolab.shadow.record import FrozenPrediction


def make_frozen(
    numbers=tuple(range(1, 16)),
    *,
    official: bool = True,
) -> FrozenPrediction:
    metadata = {"kind": "test"}
    if official:
        metadata.update(
            {
                "competition_role": "shadow_champion",
                "competition_plan": "test-plan-v1",
            }
        )
    prediction = Prediction(
        model_id="champion-test",
        model_version="0.1.0",
        numbers=tuple(sorted(numbers)),
        scores={n: n / 25 for n in range(1, 26)},
        metadata=metadata,
    )
    return FrozenPrediction.create(
        target_contest=101,
        created_at=datetime(2026, 9, 4, 1, 0, tzinfo=timezone.utc),
        training_end_contest=100,
        prediction=prediction,
    )


def test_freeze_is_idempotent_for_same_payload(tmp_path) -> None:
    ledger = ShadowLedger(tmp_path / "shadow.db")
    frozen = make_frozen()
    assert ledger.freeze(frozen) is True
    assert ledger.freeze(frozen) is False


def test_frozen_prediction_cannot_be_replaced(tmp_path) -> None:
    ledger = ShadowLedger(tmp_path / "shadow.db")
    ledger.freeze(make_frozen())
    changed = make_frozen(tuple(range(11, 26)))
    with pytest.raises(RuntimeError):
        ledger.freeze(changed)


def test_manual_prediction_does_not_block_official_prediction(tmp_path) -> None:
    ledger = ShadowLedger(tmp_path / "shadow.db")
    manual = make_frozen(official=False)
    official = make_frozen(official=True)
    assert ledger.freeze(manual) is True
    assert ledger.freeze(official) is True
    assert ledger.summary("manual:champion-test")["predictions"] == 1
    assert ledger.summary("champion-test")["predictions"] == 1


def test_evaluation_is_separate_and_summary_accumulates(tmp_path) -> None:
    ledger = ShadowLedger(tmp_path / "shadow.db")
    frozen = make_frozen()
    ledger.freeze(frozen)
    evaluation = ledger.evaluate(
        prediction_hash=frozen.payload_hash,
        actual_numbers=tuple(range(6, 21)),
        evaluated_at=datetime(2026, 9, 5, 0, 0, tzinfo=timezone.utc),
    )
    assert evaluation.hits == 10
    summary = ledger.summary("champion-test")
    assert summary["predictions"] == 1
    assert summary["evaluated"] == 1
    assert summary["mean_hits"] == 10.0
