import hashlib
import json
import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from lotolab.api.app import create_app
from lotolab.domain import Draw, PrizeTier
from lotolab.evaluation.wallet import VirtualWallet
from lotolab.shadow.ledger import ShadowLedger
from lotolab.storage.sqlite import SQLiteStore


def _make_draw(contest: int, numbers: tuple[int, ...], revenue: str) -> Draw:
    raw = json.dumps(
        {"numero": contest, "dezenas": list(numbers), "arrecadacao": revenue},
        sort_keys=True,
    )
    return Draw(
        contest_number=contest,
        draw_date=date(2026, 9, 1 + (contest - 3440)),
        numbers=tuple(sorted(numbers)),
        draw_order=numbers,
        accumulated=False,
        revenue=Decimal(revenue),
        special_indicator=0,
        prize_tiers=tuple(
            PrizeTier(
                hits=hits,
                winners={11: 1000, 12: 400, 13: 80, 14: 12 + contest - 3440, 15: 1}.get(hits, 0),
                prize=Decimal(str((hits - 10) * 100)),
            )
            for hits in range(11, 16)
        ),
        source_url=f"https://example.test/{contest}",
        source_hash=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw,
    )


def _build_db(tmp_path):
    db = tmp_path / "lotolab.db"
    store = SQLiteStore(db)
    store.initialize()
    ShadowLedger(db).initialize()
    VirtualWallet(db).initialize()

    store.save_draw(_make_draw(3440, tuple(range(1, 16)), "1000000"))
    store.save_draw(_make_draw(3441, tuple(range(6, 21)), "1200000"))
    store.save_draw(_make_draw(3442, tuple(range(11, 26)), "1400000"))

    conn = sqlite3.connect(db)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    return db


def _sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_api_endpoints_are_read_only_at_file_level(tmp_path) -> None:
    db = _build_db(tmp_path)
    before = _sha256(db)
    client = TestClient(create_app(db))

    health = client.get("/api/v1/health")
    status = client.get("/api/v1/status")
    theory = client.get("/api/v1/theory")
    numbers = client.get("/api/v1/analysis/numbers", params={"window": 2})
    pairs = client.get("/api/v1/analysis/pairs", params={"limit": 5})
    crowd = client.get("/api/v1/crowd/summary")
    shadow = client.get("/api/v1/shadow/scoreboard")
    audit = client.get("/api/v1/shadow/audit", params={"simulations": 10})
    gate = client.get("/api/v1/gate")
    experiments = client.get("/api/v1/experiments")

    assert health.status_code == 200
    assert health.json()["ok"] is True
    assert status.status_code == 200
    assert status.json()["total"] == 3
    assert status.json()["experiments"] == {"experiments": 0, "models": 0}
    assert theory.status_code == 200
    assert theory.json()["expected_hits"] == 9.0
    assert numbers.status_code == 200
    assert len(numbers.json()["numbers"]) == 25
    assert pairs.status_code == 200
    assert len(pairs.json()["pairs"]) == 5
    assert crowd.status_code == 200
    assert crowd.json()["observations"] == 3
    assert shadow.status_code == 200
    assert shadow.json()["models"] == []
    assert audit.status_code == 200
    assert audit.json()["verdict"] == "INSUFFICIENT_DATA"
    assert gate.status_code == 422
    assert "CompetitionPlan" in gate.json()["detail"]
    assert experiments.status_code == 200
    assert experiments.json() == {"experiments": 0, "records": []}

    after = _sha256(db)
    assert after == before


def test_api_missing_database_is_explicit(tmp_path) -> None:
    client = TestClient(create_app(tmp_path / "missing.db"))
    assert client.get("/api/v1/health").status_code == 503
    assert client.get("/api/v1/status").status_code == 503
    assert client.get("/api/v1/gate").status_code == 422
    assert client.get("/api/v1/shadow/audit").status_code == 503
