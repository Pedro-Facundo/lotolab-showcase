"""Runner temporal do benchmark de políticas de portfolio."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from lotolab.models.factory import build_model
from lotolab.portfolio.benchmark import (
    PortfolioContestBenchmark,
    benchmark_portfolio_contest,
    summarize_portfolio_benchmarks,
)
from lotolab.portfolio.optimizer import generate_candidates
from lotolab.storage.history import HistoryReader


def run_historical_portfolio_benchmark(
    db_path: str | Path,
    *,
    model_id: str,
    window: int | None,
    min_train_size: int,
    candidate_count: int,
    portfolio_size: int,
    science_weight: float,
    overlap_weight: float,
    crowd_weight: float,
    random_seed_offset: int = 1_000_000,
    limit: int | None = None,
) -> dict[str, object]:
    """Executa o benchmark concurso a concurso com cutoff temporal explícito.

    Para cada alvo, scores e candidatos são construídos somente com concursos
    anteriores. O resultado alvo é passado ao benchmark apenas depois que as três
    políticas já selecionaram seus jogos.
    """
    if min_train_size <= 0:
        raise ValueError("min_train_size deve ser positivo")
    if candidate_count < portfolio_size:
        raise ValueError("candidate_count deve ser >= portfolio_size")
    if limit is not None and limit <= 0:
        raise ValueError("limit deve ser positivo")

    history = HistoryReader(db_path).load()
    if len(history) <= min_train_size:
        raise ValueError("histórico insuficiente para benchmark de portfolio")

    model = build_model(model_id, window=window)
    draws = [item.numbers for item in history]
    reports: list[PortfolioContestBenchmark] = []
    serialized: list[dict[str, object]] = []

    for index in range(min_train_size, len(history)):
        target = history[index]
        prediction = model.predict(draws[:index], seed=target.contest_number)
        if set(prediction.scores) != set(range(1, 26)):
            raise ValueError(
                f"modelo {prediction.model_id} não expõe scores completos 1..25 para portfolio"
            )

        candidate_seed = target.contest_number
        random_seed = target.contest_number + random_seed_offset
        candidates = generate_candidates(
            prediction.scores,
            count=candidate_count,
            seed=candidate_seed,
        )
        if len(candidates) != candidate_count:
            raise RuntimeError(
                "geração de candidatos não atingiu a quantidade pré-registrada: "
                f"alvo={target.contest_number}, esperado={candidate_count}, obtido={len(candidates)}"
            )

        report = benchmark_portfolio_contest(
            candidates,
            target_contest=target.contest_number,
            actual_numbers=target.numbers,
            size=portfolio_size,
            random_seed=random_seed,
            science_weight=science_weight,
            overlap_weight=overlap_weight,
            crowd_weight=crowd_weight,
        )
        reports.append(report)
        serialized.append(
            {
                "training_first_contest": history[0].contest_number,
                "training_last_contest": history[index - 1].contest_number,
                "candidate_seed": candidate_seed,
                **asdict(report),
            }
        )
        if limit is not None and len(reports) >= limit:
            break

    summary = summarize_portfolio_benchmarks(reports)
    return {
        "benchmark_id": "portfolio-policy-benchmark-v1",
        "model_id": model.model_id,
        "model_version": model.model_version,
        "parameters": {
            "window": window,
            "min_train_size": min_train_size,
            "candidate_count": candidate_count,
            "portfolio_size": portfolio_size,
            "science_weight": science_weight,
            "overlap_weight": overlap_weight,
            "crowd_weight": crowd_weight,
            "candidate_seed_rule": "target_contest",
            "random_seed_offset": random_seed_offset,
        },
        "partial": limit is not None,
        "summary": summary,
        "contests": serialized,
    }
