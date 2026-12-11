import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal

from lotolab.domain import Draw, PrizeTier
from lotolab.storage.sqlite import SQLiteStore


def make_draw(*, revenue: str = "1000.00") -> Draw:
    raw_payload = f'{{"numero":1,"revenue":"{revenue}"}}'
    source_hash = hashlib.sha256(raw_payload.encode("utf-8")).hexdigest()
    return Draw(
        contest_number=1,
        draw_date=date(2003, 9, 29),
        numbers=tuple(range(1, 16)),
        draw_order=tuple(range(15, 0, -1)),
        accumulated=False,
        revenue=Decimal(revenue),
        special_indicator=0,
        prize_tiers=(PrizeTier(hits=15, winners=1, prize=Decimal("100.00")),),
        source_url="https://example.test/lotofacil/1",
        source_hash=source_hash,
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw_payload,
    )


def test_save_draw_is_idempotent(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "lotolab.db")
    store.initialize()

    assert store.save_draw(make_draw()) is True
    assert store.save_draw(make_draw()) is False

    stats = store.stats()
    assert stats["total"] == 1
    assert stats["first_contest"] == 1
    assert stats["last_contest"] == 1
    assert store.revision_count(1) == 1


def test_changed_payload_creates_revision_and_updates_current(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "lotolab.db")
    store.initialize()

    store.save_draw(make_draw(revenue="1000.00"))
    changed = store.save_draw(make_draw(revenue="1100.00"))

    assert changed is True
    assert store.revision_count(1) == 2
    assert store.stats()["total"] == 1


def test_missing_contests(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "lotolab.db")
    store.initialize()
    store.save_draw(make_draw())

    assert store.missing_contests(1, 3) == [2, 3]
