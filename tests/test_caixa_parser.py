from datetime import datetime, timezone
import hashlib
import json

import pytest

from lotolab.domain import ValidationError
from lotolab.ingestion.caixa import parse_caixa_draw


def payload_base() -> dict:
    return {
        "numero": 3778,
        "dataApuracao": "02/09/2026",
        "listaDezenas": [
            "01", "02", "03", "05", "06", "08", "09", "10",
            "13", "14", "16", "17", "18", "20", "22",
        ],
        "dezenasSorteadasOrdemSorteio": [
            "16", "08", "18", "10", "22", "13", "17", "03",
            "06", "20", "01", "09", "14", "05", "02",
        ],
        "acumulado": True,
        "valorArrecadado": 19224653.0,
        "indicadorConcursoEspecial": 1,
        "listaRateioPremio": [
            {"descricaoFaixa": "15 acertos", "numeroDeGanhadores": 0, "valorPremio": 0.0},
            {"descricaoFaixa": "14 acertos", "numeroDeGanhadores": 193, "valorPremio": 1777.12},
            {"descricaoFaixa": "13 acertos", "numeroDeGanhadores": 6457, "valorPremio": 35.0},
            {"descricaoFaixa": "12 acertos", "numeroDeGanhadores": 83514, "valorPremio": 14.0},
            {"descricaoFaixa": "11 acertos", "numeroDeGanhadores": 464890, "valorPremio": 7.0},
        ],
    }


def parse(payload: dict):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode()).hexdigest()
    return parse_caixa_draw(
        payload,
        source_url="https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil/3778",
        source_hash=digest,
        captured_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
        raw_payload=raw,
    )


def test_parse_payload_oficial() -> None:
    draw = parse(payload_base())
    assert draw.contest_number == 3778
    assert draw.numbers[0] == 1
    assert draw.numbers[-1] == 22
    assert len(draw.numbers) == 15
    assert draw.draw_order is not None
    assert draw.draw_order[0] == 16
    assert [tier.hits for tier in draw.prize_tiers] == [15, 14, 13, 12, 11]
    assert draw.prize_tiers[1].winners == 193


def test_rejeita_dezena_duplicada() -> None:
    payload = payload_base()
    payload["listaDezenas"][-1] = "20"
    with pytest.raises(ValidationError):
        parse(payload)


def test_rejeita_ordem_incompatível() -> None:
    payload = payload_base()
    payload["dezenasSorteadasOrdemSorteio"][-1] = "25"
    with pytest.raises(ValidationError):
        parse(payload)
