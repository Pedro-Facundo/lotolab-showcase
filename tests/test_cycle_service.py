import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from lotolab.domain import Draw, PrizeTier
from lotolab.models.baselines import FrequencyRankModel, UniformRandomModel
from lotolab.services.cycle import CycleService
from lotolab.shadow.competition import CompetitionPlan, Competitor, ModelRole
from lotolab.storage.sqlite import SQLiteStore


def make_draw(
    contest: int,
    numbers: tuple[int, ...],
    *,
    with_prizes: bool = True,
) -> Draw:
    raw = json.dumps(
        {"numero": contest, "dezenas": numbers, "with_prizes": with_prizes},
        sort_keys=True,
    )
    return Draw(
        contest_number=contest,
        draw_date=date(2025, 7, 10),
        numbers=tuple(sorted(numbers)),
        draw_order=tuple(numbers),
        accumulated=False,
        revenue=Decimal("1000000") if with_prizes else None,
        special_indicator=0,
        prize_tiers=(
            tuple(
                PrizeTier(hits=hits, winners=1, prize=Decimal(str((hits - 10) * 100)))
                for hits in range(11, 16)
            )
            if with_prizes
            else ()
        ),
        source_url=f"https://example.test/{contest}",
        source_hash=hashlib.sha256(raw.encode()).hexdigest(),
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw,
    )


def make_plan(plan_id: str = "test-plan-v1") -> CompetitionPlan:
    return CompetitionPlan.build(
        plan_id,
        [
            Competitor(FrequencyRankModel(window=2), ModelRole.SHADOW_CHAMPION),
            Competitor(UniformRandomModel(), ModelRole.BASELINE),
        ],
    )


def test_cycle_is_idempotent_before_next_result(tmp_path) -> None:
    db = tmp_path / "lotolab.db"
    store = SQLiteStore(db)
    store.initialize()
    base_numbers = tuple(range(1, 16))
    store.save_draw(make_draw(3440, base_numbers))
    store.save_draw(make_draw(3441, base_numbers))

    service = CycleService(db)
    first = service.process(make_plan())
    second = service.process(make_plan())

    assert first.next_target_contest == second.next_target_contest == 3442
    assert len(first.frozen_models) == 2
    assert first.already_frozen_models == ()
    assert second.frozen_models == ()
    assert len(second.already_frozen_models) == 2
    assert second.evaluated_predictions == 0
    assert second.wallet_entries == 0
    assert second.deferred_wallet_entries == 0
    assert service.ledger.summary()["predictions"] == 2


def test_cycle_freezes_then_evaluates_and_refreezes(tmp_path) -> None:
    db = tmp_path / "lotolab.db"
    store = SQLiteStore(db)
    store.initialize()
    base_numbers = tuple(range(1, 16))
    store.save_draw(make_draw(3440, base_numbers))
    store.save_draw(make_draw(3441, base_numbers))

    service = CycleService(db)
    first = service.process(make_plan())
    assert first.next_target_contest == 3442
    assert first.evaluated_predictions == 0
    assert any("frequency_rank@1.0.0[shadow_champion]/test-plan-v1" == x for x in first.frozen_models)
    assert any("uniform_random@1.0.0[baseline]/test-plan-v1" == x for x in first.frozen_models)

    store.save_draw(make_draw(3442, base_numbers))
    second = service.process(make_plan())
    assert second.evaluated_predictions == 2
    assert second.wallet_entries == 2
    assert second.deferred_wallet_entries == 0
    assert second.next_target_contest == 3443
    assert len(second.frozen_models) == 2
    assert service.wallet.summary()["entries"] == 2
    assert service.wallet.summary()["total_cost"] == "7.00"

    third = service.process(make_plan())
    assert third.evaluated_predictions == 0
    assert third.wallet_entries == 0
    assert third.deferred_wallet_entries == 0
    assert third.frozen_models == ()
    assert len(third.already_frozen_models) == 2
    assert service.wallet.summary()["entries"] == 2


def test_cycle_defers_wallet_until_prizes_arrive_and_reconciles_later(tmp_path) -> None:
    db = tmp_path / "lotolab.db"
    store = SQLiteStore(db)
    store.initialize()
    base_numbers = tuple(range(1, 16))
    store.save_draw(make_draw(3440, base_numbers))
    store.save_draw(make_draw(3441, base_numbers))

    service = CycleService(db)
    service.process(make_plan())

    # O resultado existe, mas o provider ainda não publicou as faixas de prêmio.
    store.save_draw(make_draw(3442, base_numbers, with_prizes=False))
    partial = service.process(make_plan())
    assert partial.evaluated_predictions == 2
    assert partial.wallet_entries + partial.deferred_wallet_entries == 2
    assert partial.deferred_wallet_entries >= 1
    assert service.ledger.summary()["evaluated"] == 2

    entries_before = int(service.wallet.summary()["entries"])

    # A mesma competição é revisada pela fonte com a parte econômica completa.
    assert store.save_draw(make_draw(3442, base_numbers, with_prizes=True)) is True
    reconciled = service.process(make_plan())
    assert reconciled.evaluated_predictions == 0
    assert reconciled.wallet_entries == partial.deferred_wallet_entries
    assert reconciled.deferred_wallet_entries == 0
    assert int(service.wallet.summary()["entries"]) == entries_before + partial.deferred_wallet_entries
    assert service.ledger.summary()["evaluated"] == 2


def test_cycle_refuses_different_plan_for_already_frozen_target(tmp_path) -> None:
    db = tmp_path / "lotolab.db"
    store = SQLiteStore(db)
    store.initialize()
    base_numbers = tuple(range(1, 16))
    store.save_draw(make_draw(3440, base_numbers))
    store.save_draw(make_draw(3441, base_numbers))

    service = CycleService(db)
    service.process(make_plan("plan-a"))

    with pytest.raises(RuntimeError, match="incompatível"):
        service.process(make_plan("plan-b"))

    assert service.ledger.summary()["predictions"] == 2
