"""Serviços para executar e registrar benchmarks formais."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from lotolab.backtest.walk_forward import BacktestReport, walk_forward
from lotolab.experiments.ledger import ExperimentLedger, history_fingerprint
from lotolab.experiments.record import ExperimentRecord
from lotolab.models.factory import build_model, effective_model_parameters
from lotolab.storage.history import HistoryReader


@dataclass(frozen=True, slots=True)
class RecordedBacktest:
    report: BacktestReport
    record: ExperimentRecord
    stored: bool


def run_recorded_backtest(
    db_path: str | Path,
    *,
    model_id: str,
    window: int | None = 50,
    min_train_size: int = 200,
    base_seed: int = 0,
    code_revision: str | None = None,
) -> RecordedBacktest:
    history = HistoryReader(db_path).load()
    if not history:
        raise ValueError("histórico vazio")

    draws = [item.numbers for item in history]
    contests = [item.contest_number for item in history]
    model = build_model(model_id, window=window)
    report = walk_forward(
        draws,
        model,
        min_train_size=min_train_size,
        contest_numbers=contests,
        base_seed=base_seed,
    )
    fingerprint, count = history_fingerprint(
        db_path,
        start_contest=contests[0],
        end_contest=contests[-1],
    )
    if count != len(history):
        raise RuntimeError("fingerprint histórico não cobre todos os concursos carregados")

    parameters = {
        "model": effective_model_parameters(model),
        "backtest": {
            "min_train_size": min_train_size,
            "base_seed": base_seed,
        },
    }
    record = ExperimentRecord.from_backtest(
        report,
        parameters=parameters,
        history_first_contest=contests[0],
        history_last_contest=contests[-1],
        history_fingerprint=fingerprint,
        code_revision=code_revision,
    )
    stored = ExperimentLedger(db_path).save(record)
    return RecordedBacktest(report=report, record=record, stored=stored)
