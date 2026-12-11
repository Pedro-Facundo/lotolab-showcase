"""Tipos de domínio e validações centrais da LotoLab.

Este módulo não conhece HTTP, SQLite ou interface de linha de comando. Ele define
o que é um concurso válido para que todas as fontes e persistências usem a mesma
regra de integridade.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterable


LOTOFACIL_POOL = frozenset(range(1, 26))
LOTOFACIL_DRAW_SIZE = 15
LOTOFACIL_PRIZE_HITS = frozenset({11, 12, 13, 14, 15})


class ValidationError(ValueError):
    """Indica dado de loteria inválido ou inconsistente."""


@dataclass(frozen=True, slots=True)
class PrizeTier:
    hits: int
    winners: int
    prize: Decimal | None

    def __post_init__(self) -> None:
        if self.hits not in LOTOFACIL_PRIZE_HITS:
            raise ValidationError(f"faixa de prêmio inválida: {self.hits}")
        if self.winners < 0:
            raise ValidationError("número de ganhadores não pode ser negativo")
        if self.prize is not None and self.prize < 0:
            raise ValidationError("valor de prêmio não pode ser negativo")


@dataclass(frozen=True, slots=True)
class Draw:
    contest_number: int
    draw_date: date
    numbers: tuple[int, ...]
    draw_order: tuple[int, ...] | None
    accumulated: bool | None
    revenue: Decimal | None
    special_indicator: int | None
    prize_tiers: tuple[PrizeTier, ...]
    source_url: str
    source_hash: str
    captured_at: datetime
    raw_payload: str

    def __post_init__(self) -> None:
        if self.contest_number <= 0:
            raise ValidationError("número do concurso deve ser positivo")

        _validate_numbers(self.numbers, "dezenas")

        if tuple(sorted(self.numbers)) != self.numbers:
            raise ValidationError("dezenas devem estar em ordem crescente")

        if self.draw_order is not None:
            _validate_numbers(self.draw_order, "ordem do sorteio")
            if set(self.draw_order) != set(self.numbers):
                raise ValidationError(
                    "ordem do sorteio e lista de dezenas possuem conjuntos diferentes"
                )

        hits = [tier.hits for tier in self.prize_tiers]
        if len(hits) != len(set(hits)):
            raise ValidationError("faixas de prêmio duplicadas")

        if self.revenue is not None and self.revenue < 0:
            raise ValidationError("arrecadação não pode ser negativa")

        if not self.source_url.startswith("https://"):
            raise ValidationError("fonte deve usar HTTPS")

        if len(self.source_hash) != 64:
            raise ValidationError("hash SHA-256 deve possuir 64 caracteres hexadecimais")
        try:
            int(self.source_hash, 16)
        except ValueError as exc:
            raise ValidationError("hash de origem não é hexadecimal") from exc

        actual_hash = hashlib.sha256(self.raw_payload.encode("utf-8")).hexdigest()
        if actual_hash != self.source_hash:
            raise ValidationError("hash de origem não corresponde ao payload bruto")

        if self.captured_at.tzinfo is None:
            raise ValidationError("captured_at deve possuir timezone")

    @property
    def numbers_set(self) -> frozenset[int]:
        return frozenset(self.numbers)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(str(value))


def _validate_numbers(numbers: Iterable[int], field: str) -> None:
    values = tuple(numbers)
    if len(values) != LOTOFACIL_DRAW_SIZE:
        raise ValidationError(
            f"{field} deve conter exatamente {LOTOFACIL_DRAW_SIZE} números"
        )
    if len(set(values)) != LOTOFACIL_DRAW_SIZE:
        raise ValidationError(f"{field} contém números duplicados")
    invalid = sorted(set(values) - LOTOFACIL_POOL)
    if invalid:
        raise ValidationError(f"{field} contém números fora de 1..25: {invalid}")
