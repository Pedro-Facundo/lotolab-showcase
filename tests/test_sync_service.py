import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal

from lotolab.domain import Draw
from lotolab.services.sync import SyncService
from lotolab.storage.sqlite import SQLiteStore


def make_draw(n: int) -> Draw:
    raw_payload = f'{{"numero":{n}}}'
    source_hash = hashlib.sha256(raw_payload.encode("utf-8")).hexdigest()
    return Draw(
        contest_number=n,
        draw_date=date(2026, 9, min(n, 28)),
        numbers=tuple(range(1, 16)),
        draw_order=tuple(range(1, 16)),
        accumulated=False,
        revenue=Decimal("1000.00") + n,
        special_indicator=0,
        prize_tiers=(),
        source_url=f"https://example.test/{n}",
        source_hash=source_hash,
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw_payload,
    )


class FakeClient:
    def __init__(self) -> None:
        self.draws = {n: make_draw(n) for n in (1, 2, 3)}
        self.requested: list[int | str] = []

    def fetch_latest(self) -> Draw:
        self.requested.append("latest")
        return self.draws[3]

    def fetch_contest(self, contest_number: int) -> Draw:
        self.requested.append(contest_number)
        return self.draws[contest_number]


def test_first_sync_backfills_series(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "lotolab.db")
    client = FakeClient()
    service = SyncService(store, client, delay_seconds=0)

    result = service.sync(from_contest=1)

    assert result.complete is True
    assert result.changed == 3
    assert result.fetched == 3
    assert store.stats()["total"] == 3
    assert client.requested == ["latest", 1, 2]


def test_prefetched_latest_avoids_second_latest_request(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "lotolab.db")
    client = FakeClient()
    service = SyncService(store, client, delay_seconds=0)

    result = service.sync(from_contest=1, prefetched_latest=client.draws[3])

    assert result.complete is True
    assert result.changed == 3
    assert result.remote_latest == 3
    assert client.requested == [1, 2]


def test_second_sync_rechecks_only_latest_when_no_gaps(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "lotolab.db")
    client = FakeClient()
    service = SyncService(store, client, delay_seconds=0)
    service.sync(from_contest=1)

    client.requested.clear()
    result = service.sync(from_contest=1)

    assert result.changed == 0
    assert result.unchanged == 1
    assert result.fetched == 1
    assert client.requested == ["latest"]


def test_sync_repairs_gap(tmp_path) -> None:
    store = SQLiteStore(tmp_path / "lotolab.db")
    store.initialize()
    store.save_draw(make_draw(1))
    store.save_draw(make_draw(3))

    client = FakeClient()
    service = SyncService(store, client, delay_seconds=0)
    result = service.sync(from_contest=1)

    assert result.complete is True
    assert 2 in client.requested
    assert store.missing_contests(1, 3) == []
