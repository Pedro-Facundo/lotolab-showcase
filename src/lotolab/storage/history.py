"""Consultas somente-leitura sobre o histórico persistido."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class HistoricalDraw:
    contest_number: int
    draw_date: str
    numbers: tuple[int, ...]


class HistoryReader:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self, *, start: int | None = None, end: int | None = None) -> tuple[HistoricalDraw, ...]:
        path = self.path.resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        conditions: list[str] = []
        params: list[int] = []
        if start is not None:
            conditions.append("d.contest_number >= ?")
            params.append(start)
        if end is not None:
            conditions.append("d.contest_number <= ?")
            params.append(end)
        where = "" if not conditions else "WHERE " + " AND ".join(conditions)

        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        try:
            rows = conn.execute(
                f"""
                SELECT d.contest_number, d.draw_date, n.number
                FROM draws d
                JOIN draw_numbers n ON n.contest_number = d.contest_number
                {where}
                ORDER BY d.contest_number, n.number
                """,
                params,
            ).fetchall()
        finally:
            conn.close()

        grouped: dict[int, dict[str, object]] = {}
        for row in rows:
            bucket = grouped.setdefault(
                int(row["contest_number"]),
                {"draw_date": str(row["draw_date"]), "numbers": []},
            )
            bucket["numbers"].append(int(row["number"]))

        result: list[HistoricalDraw] = []
        for contest, bucket in sorted(grouped.items()):
            numbers = tuple(bucket["numbers"])
            if len(numbers) != 15:
                raise RuntimeError(f"concurso {contest} possui {len(numbers)} dezenas no banco")
            result.append(
                HistoricalDraw(
                    contest_number=contest,
                    draw_date=str(bucket["draw_date"]),
                    numbers=numbers,
                )
            )
        return tuple(result)
