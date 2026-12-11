"""Carteira virtual para avaliar retorno econômico sem dinheiro real."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


# Histórico da aposta simples da Lotofácil, indexado pelo primeiro concurso
# que usa cada preço. A rastreabilidade das fontes fica documentada em
# docs/CROWD_AND_PORTFOLIO.md. Novos regimes só entram com evidência publicada.
_SIMPLE_BET_PRICE_REGIMES: tuple[tuple[int, Decimal], ...] = (
    (3439, Decimal("3.50")),
    (2801, Decimal("3.00")),
    (1889, Decimal("2.50")),
    (1213, Decimal("2.00")),
    (1054, Decimal("1.50")),
    (460, Decimal("1.25")),
    (1, Decimal("1.00")),
)

CURRENT_PRICE_FROM_CONTEST, CURRENT_SIMPLE_BET_COST = _SIMPLE_BET_PRICE_REGIMES[0]
PREVIOUS_PRICE_FROM_CONTEST, PREVIOUS_SIMPLE_BET_COST = _SIMPLE_BET_PRICE_REGIMES[1]


@dataclass(frozen=True, slots=True)
class VirtualEntry:
    prediction_hash: str
    contest_number: int
    hits: int
    cost: Decimal
    payout: Decimal

    @property
    def net(self) -> Decimal:
        return self.payout - self.cost


@dataclass(frozen=True, slots=True)
class WalletReconciliation:
    recorded: int
    deferred: int
    deferred_prediction_hashes: tuple[str, ...]


def simple_bet_cost(contest_number: int) -> Decimal:
    """Retorna o preço documentado da aposta simples no concurso informado.

    O histórico cobre a Lotofácil desde o concurso 1. A função continua
    falhando fechada para números de concurso inválidos, em vez de extrapolar.
    """
    if contest_number < 1:
        raise ValueError("número de concurso precisa ser positivo")
    for first_contest, cost in _SIMPLE_BET_PRICE_REGIMES:
        if contest_number >= first_contest:
            return cost
    raise RuntimeError("regime de preço não encontrado para concurso válido")


class VirtualWallet:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS virtual_wallet_entries (
                    prediction_hash TEXT PRIMARY KEY,
                    contest_number INTEGER NOT NULL,
                    hits INTEGER NOT NULL CHECK(hits BETWEEN 5 AND 15),
                    cost TEXT NOT NULL,
                    payout TEXT NOT NULL,
                    net TEXT NOT NULL,
                    FOREIGN KEY(prediction_hash)
                        REFERENCES shadow_predictions(payload_hash)
                        ON DELETE RESTRICT
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

    def payout_for(self, contest_number: int, hits: int) -> Decimal:
        if hits < 11:
            return Decimal("0")
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT prize FROM prize_tiers WHERE contest_number = ? AND hits = ?",
                (contest_number, hits),
            ).fetchone()
        finally:
            conn.close()
        if row is None or row["prize"] is None:
            raise KeyError(f"premiação não disponível para concurso {contest_number}, faixa {hits}")
        return Decimal(str(row["prize"]))

    def record(self, *, prediction_hash: str, contest_number: int, hits: int) -> VirtualEntry:
        self.initialize()
        cost = simple_bet_cost(contest_number)
        payout = self.payout_for(contest_number, hits)
        entry = VirtualEntry(
            prediction_hash=prediction_hash,
            contest_number=contest_number,
            hits=hits,
            cost=cost,
            payout=payout,
        )
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT OR IGNORE INTO virtual_wallet_entries(
                    prediction_hash, contest_number, hits, cost, payout, net
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.prediction_hash,
                    entry.contest_number,
                    entry.hits,
                    str(entry.cost),
                    str(entry.payout),
                    str(entry.net),
                ),
            )
            row = conn.execute(
                "SELECT contest_number, hits, cost, payout FROM virtual_wallet_entries WHERE prediction_hash = ?",
                (prediction_hash,),
            ).fetchone()
            conn.commit()
        finally:
            conn.close()
        if row is None:
            raise RuntimeError("lançamento econômico não foi persistido")
        if int(row["contest_number"]) != contest_number or int(row["hits"]) != hits:
            raise RuntimeError("lançamento econômico existente diverge da avaliação atual")
        if Decimal(str(row["cost"])) != entry.cost or Decimal(str(row["payout"])) != entry.payout:
            raise RuntimeError("lançamento econômico existente diverge dos valores atuais")
        return entry

    def reconcile_evaluations(self, *, up_to_contest: int | None = None) -> WalletReconciliation:
        """Liquida avaliações Shadow ainda sem lançamento econômico.

        A avaliação científica não depende da publicação imediata das faixas de
        prêmio. Quando o payout necessário ainda não estiver disponível, o item
        permanece sem entrada na carteira e será tentado novamente em outro ciclo.
        Nenhum valor é estimado ou substituído por zero para faixas premiadas.
        """
        self.initialize()
        conn = self._connect()
        try:
            params: tuple[object, ...] = () if up_to_contest is None else (up_to_contest,)
            upper = "" if up_to_contest is None else "AND p.target_contest <= ?"
            rows = conn.execute(
                f"""
                SELECT e.prediction_hash, p.target_contest, e.hits
                FROM shadow_evaluations e
                JOIN shadow_predictions p ON p.payload_hash = e.prediction_hash
                LEFT JOIN virtual_wallet_entries w ON w.prediction_hash = e.prediction_hash
                WHERE w.prediction_hash IS NULL {upper}
                ORDER BY p.target_contest, p.model_id, p.model_version
                """,
                params,
            ).fetchall()
        finally:
            conn.close()

        recorded = 0
        deferred: list[str] = []
        for row in rows:
            prediction_hash = str(row["prediction_hash"])
            try:
                self.record(
                    prediction_hash=prediction_hash,
                    contest_number=int(row["target_contest"]),
                    hits=int(row["hits"]),
                )
            except (KeyError, ValueError):
                deferred.append(prediction_hash)
                continue
            recorded += 1
        return WalletReconciliation(
            recorded=recorded,
            deferred=len(deferred),
            deferred_prediction_hashes=tuple(deferred),
        )

    def summary(self) -> dict[str, object]:
        self.initialize()
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT cost, payout, net FROM virtual_wallet_entries"
            ).fetchall()
        finally:
            conn.close()
        total_cost = sum((Decimal(row["cost"]) for row in rows), Decimal("0"))
        total_payout = sum((Decimal(row["payout"]) for row in rows), Decimal("0"))
        total_net = total_payout - total_cost
        roi = None if total_cost == 0 else float(total_net / total_cost)
        return {
            "entries": len(rows),
            "total_cost": str(total_cost),
            "total_payout": str(total_payout),
            "net": str(total_net),
            "roi": roi,
        }
