"""Dataset para estudar popularidade das escolhas dos apostadores.

Este módulo NÃO prediz sorteios. Ele organiza arrecadação, ganhadores de 14 pontos
e geometria do resultado para investigar densidade de apostas humanas e potencial
de rateio condicionado a um eventual acerto.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from lotolab.evaluation.wallet import simple_bet_cost


@dataclass(frozen=True, slots=True)
class DrawShape:
    """Descrição geométrica mínima de um resultado."""

    total_sum: int
    even_count: int
    odd_count: int
    repeated_from_previous: int | None


def draw_shape(numbers: tuple[int, ...], previous: tuple[int, ...] | None) -> DrawShape:
    odd = sum(1 for n in numbers if n % 2)
    return DrawShape(
        total_sum=sum(numbers),
        even_count=len(numbers) - odd,
        odd_count=odd,
        repeated_from_previous=(
            None if previous is None else len(set(numbers) & set(previous))
        ),
    )


@dataclass(frozen=True, slots=True)
class CrowdObservation:
    contest_number: int
    draw_date: str
    revenue: Decimal
    winners_14: int
    prize_14: Decimal | None
    winners_14_per_million_revenue: float
    simple_bet_cost: Decimal | None
    special_indicator: int | None
    shape: DrawShape

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["revenue"] = str(self.revenue)
        payload["prize_14"] = None if self.prize_14 is None else str(self.prize_14)
        payload["simple_bet_cost"] = (
            None if self.simple_bet_cost is None else str(self.simple_bet_cost)
        )
        return payload


def build_crowd_dataset(db_path: str | Path) -> tuple[CrowdObservation, ...]:
    path = Path(db_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        rows = conn.execute(
            """
            SELECT d.contest_number, d.draw_date, d.revenue, d.special_indicator,
                   p.winners winners_14, p.prize prize_14
            FROM draws d
            JOIN prize_tiers p
              ON p.contest_number = d.contest_number AND p.hits = 14
            WHERE d.revenue IS NOT NULL
            ORDER BY d.contest_number
            """
        ).fetchall()
        number_rows = conn.execute(
            """
            SELECT contest_number, number
            FROM draw_numbers
            ORDER BY contest_number, sorted_position
            """
        ).fetchall()
    finally:
        conn.close()

    numbers_by_contest: dict[int, list[int]] = {}
    for row in number_rows:
        numbers_by_contest.setdefault(int(row["contest_number"]), []).append(int(row["number"]))

    observations: list[CrowdObservation] = []
    previous_numbers: tuple[int, ...] | None = None
    previous_contest: int | None = None
    for row in rows:
        contest = int(row["contest_number"])
        numbers = tuple(numbers_by_contest.get(contest, ()))
        if len(numbers) != 15:
            continue
        revenue = Decimal(str(row["revenue"]))
        if revenue <= 0:
            continue
        winners = int(row["winners_14"])
        previous = previous_numbers if previous_contest == contest - 1 else None
        shape = draw_shape(numbers, previous)
        try:
            bet_cost = simple_bet_cost(contest)
        except ValueError:
            bet_cost = None
        observations.append(
            CrowdObservation(
                contest_number=contest,
                draw_date=str(row["draw_date"]),
                revenue=revenue,
                winners_14=winners,
                prize_14=(None if row["prize_14"] is None else Decimal(str(row["prize_14"]))),
                winners_14_per_million_revenue=float(Decimal(winners) * Decimal("1000000") / revenue),
                simple_bet_cost=bet_cost,
                special_indicator=(
                    None if row["special_indicator"] is None else int(row["special_indicator"])
                ),
                shape=shape,
            )
        )
        previous_numbers = numbers
        previous_contest = contest
    return tuple(observations)


def crowd_dataset_summary(db_path: str | Path) -> dict[str, object]:
    rows = build_crowd_dataset(db_path)
    if not rows:
        return {"observations": 0}
    rates = [row.winners_14_per_million_revenue for row in rows]
    return {
        "observations": len(rows),
        "first_contest": rows[0].contest_number,
        "last_contest": rows[-1].contest_number,
        "first_date": rows[0].draw_date,
        "last_date": rows[-1].draw_date,
        "mean_winners_14_per_million_revenue": sum(rates) / len(rates),
        "min_winners_14_per_million_revenue": min(rates),
        "max_winners_14_per_million_revenue": max(rates),
        "warning": (
            "métrica descritiva; preço da aposta, especiais e outros confundidores "
            "precisam ser controlados antes de inferência de crowd popularity"
        ),
    }
