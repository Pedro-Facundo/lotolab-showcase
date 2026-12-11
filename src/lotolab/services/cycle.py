"""Ciclo operacional local da LotoLab.

Depois que a base está sincronizada, este serviço:
1. avalia previsões prospectivas cujo resultado já está no SQLite;
2. reconcilia a carteira virtual quando os dados econômicos estão disponíveis;
3. congela um plano Champion x Challengers para o próximo concurso.

Nenhuma aposta real é executada aqui.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from lotolab.evaluation.wallet import VirtualWallet
from lotolab.shadow.competition import CompetitionPlan, predict_with_role
from lotolab.shadow.ledger import ShadowLedger
from lotolab.shadow.record import FrozenPrediction
from lotolab.storage.history import HistoryReader


@dataclass(frozen=True, slots=True)
class CycleResult:
    latest_contest: int
    evaluated_predictions: int
    wallet_entries: int
    deferred_wallet_entries: int
    next_target_contest: int
    frozen_models: tuple[str, ...]
    already_frozen_models: tuple[str, ...]


class CycleService:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.reader = HistoryReader(self.db_path)
        self.ledger = ShadowLedger(self.db_path)
        self.wallet = VirtualWallet(self.db_path)

    def process(self, plan: CompetitionPlan) -> CycleResult:
        history = self.reader.load()
        if not history:
            raise RuntimeError("base histórica vazia")
        latest = history[-1].contest_number
        by_contest = {draw.contest_number: draw for draw in history}

        evaluated_count = 0
        now = datetime.now(timezone.utc)
        for target in self.ledger.pending_targets(up_to_contest=latest):
            draw = by_contest.get(target)
            if draw is None:
                continue
            evaluations = self.ledger.evaluate_pending(
                target_contest=target,
                actual_numbers=draw.numbers,
                evaluated_at=now,
            )
            evaluated_count += len(evaluations)

        # A liquidação econômica é deliberadamente separada da avaliação Shadow.
        # Se a CAIXA publicar as dezenas antes do rateio completo, preservamos a
        # observação prospectiva imediatamente e tentamos a carteira novamente nos
        # próximos ciclos, sem inventar payout nem perder a avaliação já auditada.
        reconciliation = self.wallet.reconcile_evaluations(up_to_contest=latest)

        next_target = latest + 1
        known_draws = [draw.numbers for draw in history]
        frozen: list[str] = []
        already: list[str] = []
        for competitor in plan.competitors:
            marker = (
                f"{competitor.model.model_id}@{competitor.model.model_version}"
                f"[{competitor.role.value}]"
                f"/{plan.plan_id}"
            )
            existing = self.ledger.existing_official_prediction(
                target_contest=next_target,
                model_id=competitor.model.model_id,
                model_version=competitor.model.model_version,
            )
            if existing is not None:
                metadata = existing["metadata"]
                same_plan = metadata.get("competition_plan") == plan.plan_id
                same_role = metadata.get("competition_role") == competitor.role.value
                same_cutoff = int(existing["training_end_contest"]) == latest
                if not (same_plan and same_role and same_cutoff):
                    raise RuntimeError(
                        "já existe previsão oficial incompatível para o próximo concurso: "
                        f"{marker}"
                    )
                already.append(marker)
                continue

            prediction = predict_with_role(
                plan,
                competitor,
                known_draws,
                seed=next_target,
            )
            record = FrozenPrediction.create(
                target_contest=next_target,
                created_at=now,
                training_end_contest=latest,
                prediction=prediction,
            )
            changed = self.ledger.freeze(record)
            if not changed:
                # O pre-check acima torna este caso improvável; se ocorrer por corrida
                # concorrente, não aceitar silenciosamente um registro não validado.
                raise RuntimeError(f"previsão não foi inserida após pre-check: {marker}")
            frozen.append(marker)

        return CycleResult(
            latest_contest=latest,
            evaluated_predictions=evaluated_count,
            wallet_entries=reconciliation.recorded,
            deferred_wallet_entries=reconciliation.deferred,
            next_target_contest=next_target,
            frozen_models=tuple(frozen),
            already_frozen_models=tuple(already),
        )
