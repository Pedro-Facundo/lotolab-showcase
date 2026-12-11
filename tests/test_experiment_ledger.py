import hashlib
import json
import sqlite3
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from lotolab.backtest.walk_forward import walk_forward
from lotolab.domain import Draw
from lotolab.evaluation.wallet import VirtualWallet
from lotolab.experiments.ledger import ExperimentLedger, history_fingerprint
from lotolab.experiments.record import ExperimentRecord
from lotolab.experiments.service import run_recorded_backtest
from lotolab.health import run_healthcheck
from lotolab.models.base import Prediction
from lotolab.shadow.ledger import ShadowLedger
from lotolab.storage.sqlite import SQLiteStore


class FixedModel:
    model_id = "fixed-test"
    model_version = "1.0.0"

    def predict(self, history, *, seed=None):
        return Prediction(
            model_id=self.model_id,
            model_version=self.model_version,
            numbers=tuple(range(1, 16)),
            metadata={"seed": seed},
        )


def _draw(contest: int, numbers: tuple[int, ...], marker: str = "v1") -> Draw:
    raw = json.dumps(
        {"numero": contest, "dezenas": list(numbers), "marker": marker},
        sort_keys=True,
    )
    return Draw(
        contest_number=contest,
        draw_date=date(2026, 8, 1 + contest - 3440),
        numbers=tuple(sorted(numbers)),
        draw_order=numbers,
        accumulated=False,
        revenue=Decimal("1000000"),
        special_indicator=0,
        prize_tiers=(),
        source_url=f"https://example.test/{contest}",
        source_hash=hashlib.sha256(raw.encode()).hexdigest(),
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw,
    )


def _build_history_db(tmp_path):
    db = tmp_path / "experiments.db"
    store = SQLiteStore(db)
    store.initialize()
    ShadowLedger(db).initialize()
    VirtualWallet(db).initialize()
    draws = (
        tuple(range(1, 16)),
        tuple(range(6, 21)),
        tuple(range(11, 26)),
        tuple(range(1, 16)),
        tuple(range(6, 21)),
        tuple(range(11, 26)),
    )
    for index, numbers in enumerate(draws):
        store.save_draw(_draw(3440 + index, numbers))
    return db, draws


def _record(report, fingerprint, *, created_at):
    return ExperimentRecord.from_backtest(
        report,
        parameters={"min_train_size": 2, "base_seed": 10},
        history_first_contest=3440,
        history_last_contest=3445,
        history_fingerprint=fingerprint,
        code_revision="test-revision",
        created_at=created_at,
    )


def test_experiment_ledger_is_semantically_idempotent_and_append_only(tmp_path) -> None:
    db, draws = _build_history_db(tmp_path)
    contests = list(range(3440, 3446))
    report = walk_forward(
        draws,
        FixedModel(),
        min_train_size=2,
        contest_numbers=contests,
        base_seed=10,
    )
    fingerprint, count = history_fingerprint(db)
    assert count == 6

    created_at = datetime(2026, 9, 4, 6, 0, tzinfo=timezone.utc)
    record = _record(report, fingerprint, created_at=created_at)
    repeated_later = _record(
        report,
        fingerprint,
        created_at=created_at + timedelta(minutes=30),
    )
    assert record.verify()
    assert repeated_later.verify()
    assert repeated_later.experiment_key == record.experiment_key
    assert repeated_later.result_hash == record.result_hash
    assert repeated_later.payload_hash != record.payload_hash

    forged = replace(record, result_hash="0" * 64)
    assert forged.verify() is False

    ledger = ExperimentLedger(db)
    with pytest.raises(ValueError, match="hash do experimento não confere"):
        ledger.save(forged)
    assert ledger.save(record) is True
    assert ledger.save(repeated_later) is False
    assert ledger.summary()["experiments"] == 1
    assert ledger.verify_all() == {"verified": 1, "invalid": 0}

    health = run_healthcheck(db)
    assert health.ok is True
    names = {check.name for check in health.checks}
    assert "experiment_hashes" in names
    assert "experiment_semantics" in names

    altered_report = replace(
        report,
        mean_hits=report.mean_hits + 0.1,
        lift_hits=report.lift_hits + 0.1,
    )
    altered_record = _record(
        altered_report,
        fingerprint,
        created_at=created_at + timedelta(hours=1),
    )
    assert altered_record.experiment_key == record.experiment_key
    assert altered_record.result_hash != record.result_hash
    with pytest.raises(RuntimeError, match="resultado diferente"):
        ledger.save(altered_record)

    conn = sqlite3.connect(db)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute(
                "UPDATE experiment_records SET model_id='tampered' WHERE payload_hash=?",
                (record.payload_hash,),
            )
        conn.rollback()
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute(
                "DELETE FROM experiment_records WHERE payload_hash=?",
                (record.payload_hash,),
            )
    finally:
        conn.close()


def test_history_fingerprint_changes_after_source_revision(tmp_path) -> None:
    db, _ = _build_history_db(tmp_path)
    before, count_before = history_fingerprint(db)

    store = SQLiteStore(db)
    store.save_draw(_draw(3442, tuple(range(11, 26)), marker="official-correction"))

    after, count_after = history_fingerprint(db)
    assert count_before == count_after == 6
    assert before != after


def test_recorded_backtest_service_is_semantically_idempotent(tmp_path) -> None:
    db, _ = _build_history_db(tmp_path)

    first = run_recorded_backtest(
        db,
        model_id="frequency_rank",
        window=3,
        min_train_size=2,
        base_seed=99,
        code_revision="abc123",
    )
    second = run_recorded_backtest(
        db,
        model_id="frequency_rank",
        window=3,
        min_train_size=2,
        base_seed=99,
        code_revision="abc123",
    )

    assert first.stored is True
    assert second.stored is False
    assert first.record.experiment_key == second.record.experiment_key
    assert first.record.result_hash == second.record.result_hash
    assert ExperimentLedger(db).summary()["experiments"] == 1


def test_only_effective_model_parameters_change_experiment_key(tmp_path) -> None:
    db, _ = _build_history_db(tmp_path)

    random_a = run_recorded_backtest(
        db,
        model_id="uniform_random",
        window=3,
        min_train_size=2,
        base_seed=7,
        code_revision="same-code",
    )
    random_b = run_recorded_backtest(
        db,
        model_id="uniform_random",
        window=999,
        min_train_size=2,
        base_seed=7,
        code_revision="same-code",
    )
    assert random_a.record.parameters["model"] == {}
    assert random_a.record.experiment_key == random_b.record.experiment_key
    assert random_b.stored is False

    frequency_a = run_recorded_backtest(
        db,
        model_id="frequency_rank",
        window=2,
        min_train_size=2,
        base_seed=7,
        code_revision="same-code",
    )
    frequency_b = run_recorded_backtest(
        db,
        model_id="frequency_rank",
        window=3,
        min_train_size=2,
        base_seed=7,
        code_revision="same-code",
    )
    assert frequency_a.record.parameters["model"] == {"window": 2}
    assert frequency_b.record.parameters["model"] == {"window": 3}
    assert frequency_a.record.experiment_key != frequency_b.record.experiment_key
    assert frequency_a.stored is True
    assert frequency_b.stored is True
