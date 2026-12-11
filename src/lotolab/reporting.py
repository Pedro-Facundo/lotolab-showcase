"""Relatórios read-only compartilhados por API, CLI e futuro dashboard."""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal
from pathlib import Path

from lotolab.statistics.associations import analyze_pairs
from lotolab.statistics.randomness import analyze_randomness
from lotolab.storage.history import HistoryReader


def _connect_ro(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def status_report(db_path: str | Path) -> dict[str, object]:
    conn = _connect_ro(db_path)
    try:
        tables = {
            str(row["name"])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "draws" not in tables:
            raise RuntimeError("tabela draws ausente")
        draw = conn.execute(
            "SELECT COUNT(*) total, MIN(contest_number) first_n, MAX(contest_number) last_n FROM draws"
        ).fetchone()
        revisions = (
            int(conn.execute("SELECT COUNT(*) FROM source_revisions").fetchone()[0])
            if "source_revisions" in tables
            else 0
        )
        shadow = _shadow_summary_conn(conn, tables)
        wallet = _wallet_summary_conn(conn, tables)
        experiments = _experiment_summary_conn(conn, tables)
    finally:
        conn.close()
    return {
        "total": int(draw["total"]),
        "first_contest": None if draw["first_n"] is None else int(draw["first_n"]),
        "last_contest": None if draw["last_n"] is None else int(draw["last_n"]),
        "source_revisions": revisions,
        "shadow": shadow,
        "virtual_wallet": wallet,
        "experiments": experiments,
        "models": shadow_scoreboard(db_path),
    }


def number_report(db_path: str | Path, *, window: int = 50) -> dict[str, object]:
    if window <= 0:
        raise ValueError("window deve ser positiva")
    history = HistoryReader(db_path).load()
    draws = [draw.numbers for draw in history]
    randomness = {item.number: item for item in analyze_randomness(draws)}
    recent = draws[-window:]
    total = len(draws)
    p = 15 / 25
    rows = []
    for number in range(1, 26):
        count = sum(1 for numbers in recent if number in numbers)
        n = len(recent)
        z = (count - n * p) / ((n * p * (1 - p)) ** 0.5) if n else 0.0
        rows.append(
            {
                "number": number,
                "frequency": count / n if n else 0.0,
                "count": count,
                "zscore": z,
                "total_frequency": (
                    sum(1 for numbers in draws if number in numbers) / total if total else 0.0
                ),
                "entropy": randomness[number].binary_entropy,
                "lag1_autocorrelation": randomness[number].lag1_autocorrelation,
                "runs_zscore": randomness[number].runs_zscore,
            }
        )
    rows.sort(key=lambda item: (-item["zscore"], item["number"]))
    return {"draws": total, "window": window, "numbers": rows}


def pair_report(db_path: str | Path, *, limit: int = 20) -> dict[str, object]:
    if limit <= 0:
        raise ValueError("limit deve ser positivo")
    history = HistoryReader(db_path).load()
    rows = analyze_pairs([draw.numbers for draw in history])[:limit]
    return {
        "draws": len(history),
        "pairs": [
            {
                "a": item.a,
                "b": item.b,
                "observed": item.observed,
                "expected": item.expected,
                "support": item.support,
                "lift": item.lift,
                "zscore": item.zscore,
                "p_value_approx": item.p_value,
                "q_value_bh": item.q_value,
            }
            for item in rows
        ],
    }


def shadow_scoreboard(db_path: str | Path) -> list[dict[str, object]]:
    conn = _connect_ro(db_path)
    try:
        tables = {
            str(row["name"])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "shadow_predictions" not in tables:
            return []
        rows = conn.execute(
            """
            SELECT p.model_id, p.model_version, p.metadata_json,
                   COUNT(*) predictions,
                   COUNT(e.prediction_hash) evaluated,
                   AVG(e.hits) mean_hits,
                   MAX(p.target_contest) last_target
            FROM shadow_predictions p
            LEFT JOIN shadow_evaluations e ON e.prediction_hash = p.payload_hash
            GROUP BY p.model_id, p.model_version, p.metadata_json
            ORDER BY p.model_id, p.model_version
            """
        ).fetchall()
    finally:
        conn.close()

    result: list[dict[str, object]] = []
    for row in rows:
        try:
            metadata = json.loads(row["metadata_json"])
        except (TypeError, json.JSONDecodeError):
            metadata = {}
        result.append(
            {
                "model_id": row["model_id"],
                "model_version": row["model_version"],
                "competition_plan": metadata.get("competition_plan"),
                "competition_role": metadata.get("competition_role", "manual"),
                "predictions": int(row["predictions"]),
                "evaluated": int(row["evaluated"]),
                "pending": int(row["predictions"]) - int(row["evaluated"]),
                "mean_hits": None if row["mean_hits"] is None else float(row["mean_hits"]),
                "last_target": int(row["last_target"]),
            }
        )
    return result


def experiment_scoreboard(
    db_path: str | Path,
    *,
    limit: int = 50,
) -> dict[str, object]:
    if limit <= 0:
        raise ValueError("limit deve ser positivo")
    conn = _connect_ro(db_path)
    try:
        tables = {
            str(row["name"])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "experiment_records" not in tables:
            return {"experiments": 0, "records": []}
        total = int(conn.execute("SELECT COUNT(*) FROM experiment_records").fetchone()[0])
        rows = conn.execute(
            """
            SELECT experiment_key, result_hash, created_at, model_id, model_version,
                   history_first_contest, history_last_contest, history_fingerprint,
                   code_revision, observations, parameters_json, metrics_json
            FROM experiment_records
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    records: list[dict[str, object]] = []
    for row in rows:
        records.append(
            {
                "experiment_key": row["experiment_key"],
                "result_hash": row["result_hash"],
                "created_at": row["created_at"],
                "model_id": row["model_id"],
                "model_version": row["model_version"],
                "history_first_contest": int(row["history_first_contest"]),
                "history_last_contest": int(row["history_last_contest"]),
                "history_fingerprint": row["history_fingerprint"],
                "code_revision": row["code_revision"],
                "observations": int(row["observations"]),
                "parameters": json.loads(row["parameters_json"]),
                "metrics": json.loads(row["metrics_json"]),
            }
        )
    return {"experiments": total, "records": records}


def _shadow_summary_conn(conn: sqlite3.Connection, tables: set[str]) -> dict[str, object]:
    if "shadow_predictions" not in tables:
        return {"predictions": 0, "evaluated": 0, "pending": 0, "mean_hits": None}
    row = conn.execute(
        """
        SELECT COUNT(*) predictions, COUNT(e.prediction_hash) evaluated, AVG(e.hits) mean_hits
        FROM shadow_predictions p
        LEFT JOIN shadow_evaluations e ON e.prediction_hash = p.payload_hash
        """
    ).fetchone()
    predictions = int(row["predictions"])
    evaluated = int(row["evaluated"])
    return {
        "predictions": predictions,
        "evaluated": evaluated,
        "pending": predictions - evaluated,
        "mean_hits": None if row["mean_hits"] is None else float(row["mean_hits"]),
    }


def _wallet_summary_conn(conn: sqlite3.Connection, tables: set[str]) -> dict[str, object]:
    if "virtual_wallet_entries" not in tables:
        return {"entries": 0, "total_cost": "0", "total_payout": "0", "net": "0", "roi": None}
    rows = conn.execute("SELECT cost, payout FROM virtual_wallet_entries").fetchall()
    total_cost = sum((Decimal(row["cost"]) for row in rows), Decimal("0"))
    total_payout = sum((Decimal(row["payout"]) for row in rows), Decimal("0"))
    net = total_payout - total_cost
    return {
        "entries": len(rows),
        "total_cost": str(total_cost),
        "total_payout": str(total_payout),
        "net": str(net),
        "roi": None if total_cost == 0 else float(net / total_cost),
    }


def _experiment_summary_conn(conn: sqlite3.Connection, tables: set[str]) -> dict[str, object]:
    if "experiment_records" not in tables:
        return {"experiments": 0, "models": 0}
    row = conn.execute(
        "SELECT COUNT(*) experiments, COUNT(DISTINCT model_id || '@' || model_version) models FROM experiment_records"
    ).fetchone()
    return {"experiments": int(row["experiments"]), "models": int(row["models"])}
