import hashlib
import json
import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from lotolab.domain import Draw
from lotolab.evaluation.wallet import VirtualWallet
from lotolab.experiments.ledger import ExperimentLedger
from lotolab.experiments.suite_runner import SuiteRunLedger, run_benchmark_suite
from lotolab.experiments.suites import (
    BenchmarkSuite,
    CORE_SUITE_V0_1,
    SuiteCase,
    get_suite,
)
from lotolab.shadow.ledger import ShadowLedger
from lotolab.storage.sqlite import SQLiteStore


def _draw(contest: int, numbers: tuple[int, ...]) -> Draw:
    raw = json.dumps({"numero": contest, "dezenas": numbers}, sort_keys=True)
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


def _db(tmp_path):
    db = tmp_path / "suite.db"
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
    return db


def _suite(description="teste") -> BenchmarkSuite:
    return BenchmarkSuite(
        suite_id="test-core",
        version="0.1.0",
        description=description,
        cases=(
            SuiteCase("random", "uniform_random", None, min_train_size=2, base_seed=7),
            SuiteCase("freq-w2", "frequency_rank", 2, min_train_size=2),
            SuiteCase("freq-w3", "frequency_rank", 3, min_train_size=2),
        ),
    )


def test_suite_manifest_ignores_description_but_tracks_config() -> None:
    first = _suite("descrição A")
    renamed = _suite("descrição B")
    changed = BenchmarkSuite(
        suite_id=first.suite_id,
        version=first.version,
        description=first.description,
        cases=(
            SuiteCase("random", "uniform_random", None, min_train_size=2, base_seed=8),
            *first.cases[1:],
        ),
    )
    assert first.manifest_hash == renamed.manifest_hash
    assert first.manifest_hash != changed.manifest_hash


def test_core_suite_contains_only_baselines() -> None:
    assert get_suite("lotofacil-core@0.1.0") is CORE_SUITE_V0_1
    assert len(CORE_SUITE_V0_1.cases) == 8
    assert {case.model_id for case in CORE_SUITE_V0_1.cases} == {
        "uniform_random",
        "frequency_rank",
    }


def test_suite_run_is_idempotent_and_append_only(tmp_path) -> None:
    db = _db(tmp_path)
    suite = _suite()

    first = run_benchmark_suite(db, suite=suite, code_revision="abc123")
    second = run_benchmark_suite(db, suite=suite, code_revision="abc123")

    assert first.stored_new_suite_run is True
    assert second.stored_new_suite_run is False
    assert first.suite_run_key == second.suite_run_key
    assert first.manifest_hash == suite.manifest_hash
    assert len(first.cases) == 3
    assert all(case.stored_new_experiment for case in first.cases)
    assert all(not case.reused_experiment for case in first.cases)
    assert all(not case.stored_new_experiment for case in second.cases)
    assert all(case.reused_experiment for case in second.cases)
    assert ExperimentLedger(db).summary()["experiments"] == 3

    conn = sqlite3.connect(db)
    try:
        count = conn.execute("SELECT COUNT(*) FROM benchmark_suite_runs").fetchone()[0]
        assert count == 1
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("DELETE FROM benchmark_suite_runs")
    finally:
        conn.close()


def test_overlapping_suite_only_executes_new_cases(tmp_path) -> None:
    db = _db(tmp_path)
    base = _suite()
    extended = BenchmarkSuite(
        suite_id="test-extended",
        version="0.1.0",
        description="base + um caso novo",
        cases=(
            *base.cases,
            SuiteCase("freq-w4", "frequency_rank", 4, min_train_size=2),
        ),
    )

    first = run_benchmark_suite(db, suite=base, code_revision="abc123")
    second = run_benchmark_suite(db, suite=extended, code_revision="abc123")

    assert len(first.cases) == 3
    assert len(second.cases) == 4
    assert all(case.stored_new_experiment for case in first.cases)
    assert all(case.reused_experiment for case in second.cases[:3])
    assert all(not case.stored_new_experiment for case in second.cases[:3])
    assert second.cases[-1].case_id == "freq-w4"
    assert second.cases[-1].stored_new_experiment is True
    assert second.cases[-1].reused_experiment is False
    assert ExperimentLedger(db).summary()["experiments"] == 4


def test_suite_revision_changes_run_identity_without_reusing_old_code_revision(tmp_path) -> None:
    db = _db(tmp_path)
    suite = _suite()
    first = run_benchmark_suite(db, suite=suite, code_revision="abc123")
    second = run_benchmark_suite(db, suite=suite, code_revision="def456")

    assert first.suite_run_key != second.suite_run_key
    assert second.stored_new_suite_run is True
    assert all(case.stored_new_experiment for case in second.cases)
    assert all(not case.reused_experiment for case in second.cases)
    # A revisão do código integra experiment_key: tentativas ficam separadas.
    assert ExperimentLedger(db).summary()["experiments"] == 6


def test_duplicate_case_ids_are_rejected() -> None:
    with pytest.raises(ValueError, match="duplicado"):
        BenchmarkSuite(
            suite_id="bad",
            version="1",
            description="",
            cases=(
                SuiteCase("same", "uniform_random", None),
                SuiteCase("same", "frequency_rank", 10),
            ),
        )
