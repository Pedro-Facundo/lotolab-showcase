import hashlib
import json
import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal

from lotolab.domain import Draw, PrizeTier
from lotolab.evaluation.wallet import VirtualWallet
from lotolab.health import run_healthcheck
from lotolab.shadow.ledger import ShadowLedger
from lotolab.storage.sqlite import SQLiteStore


def make_draw(contest: int = 3440) -> Draw:
    raw = json.dumps({"numero": contest, "dezenas": list(range(1, 16))}, sort_keys=True)
    return Draw(
        contest_number=contest,
        draw_date=date(2025, 7, 10),
        numbers=tuple(range(1, 16)),
        draw_order=tuple(range(1, 16)),
        accumulated=False,
        revenue=Decimal("1000000"),
        special_indicator=0,
        prize_tiers=(PrizeTier(hits=15, winners=1, prize=Decimal("1000")),),
        source_url=f"https://example.test/{contest}",
        source_hash=hashlib.sha256(raw.encode()).hexdigest(),
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw,
    )


def prepare_db(path) -> None:
    store = SQLiteStore(path)
    store.initialize()
    store.save_draw(make_draw())
    ShadowLedger(path).initialize()
    VirtualWallet(path).initialize()


def test_healthcheck_accepts_consistent_database(tmp_path) -> None:
    db = tmp_path / "lotolab.db"
    prepare_db(db)
    report = run_healthcheck(db)
    assert report.ok is True
    assert all(check.ok for check in report.checks)


def test_healthcheck_detects_tampered_source_revision(tmp_path) -> None:
    db = tmp_path / "lotolab.db"
    prepare_db(db)
    conn = sqlite3.connect(db)
    try:
        conn.execute("UPDATE source_revisions SET payload_json = '{}' WHERE contest_number = 3440")
        conn.commit()
    finally:
        conn.close()
    report = run_healthcheck(db)
    assert report.ok is False
    by_name = {check.name: check for check in report.checks}
    assert by_name["source_revision_hashes"].ok is False
