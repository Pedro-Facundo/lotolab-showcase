import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal

from lotolab.crowd.dataset import build_crowd_dataset, crowd_dataset_summary
from lotolab.domain import Draw, PrizeTier
from lotolab.storage.sqlite import SQLiteStore


def _draw(contest: int, numbers: tuple[int, ...], revenue: str, winners_14: int) -> Draw:
    raw = json.dumps({"numero": contest, "dezenas": numbers, "revenue": revenue}, sort_keys=True)
    return Draw(
        contest_number=contest,
        draw_date=date(2026, 8, 1 + contest - 3440),
        numbers=tuple(sorted(numbers)),
        draw_order=numbers,
        accumulated=False,
        revenue=Decimal(revenue),
        special_indicator=0,
        prize_tiers=(
            PrizeTier(11, 1000, Decimal("7")),
            PrizeTier(12, 300, Decimal("14")),
            PrizeTier(13, 100, Decimal("35")),
            PrizeTier(14, winners_14, Decimal("1500")),
            PrizeTier(15, 1, Decimal("1000000")),
        ),
        source_url=f"https://example.test/{contest}",
        source_hash=hashlib.sha256(raw.encode()).hexdigest(),
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw,
    )


def test_crowd_dataset_preserves_exposure_and_previous_draw_shape(tmp_path) -> None:
    db = tmp_path / "crowd.db"
    store = SQLiteStore(db)
    store.initialize()
    store.save_draw(_draw(3440, tuple(range(1, 16)), "1000000", 10))
    store.save_draw(_draw(3441, tuple(range(6, 21)), "2000000", 20))

    rows = build_crowd_dataset(db)
    assert len(rows) == 2
    assert rows[0].winners_14_per_million_revenue == 10.0
    assert rows[1].winners_14_per_million_revenue == 10.0
    assert rows[0].simple_bet_cost == Decimal("3.50")
    assert rows[1].shape.repeated_from_previous == 10

    summary = crowd_dataset_summary(db)
    assert summary["observations"] == 2
    assert summary["mean_winners_14_per_million_revenue"] == 10.0
    assert "confundidores" in summary["warning"]
