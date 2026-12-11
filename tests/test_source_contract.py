import hashlib
import json
from datetime import datetime, timezone

import pytest

from lotolab.ingestion.caixa import CaixaApiError, CaixaLotofacilClient, parse_caixa_draw
from lotolab.ingestion.source_contract import (
    SOURCE_CONTRACT_VERSION,
    contract_fingerprint,
    inspect_caixa_payload,
    observed_shape_fingerprint,
    probe_caixa_source,
)
from lotolab.ingestion.source_probe_cli import main as source_probe_main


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


def draw_from_payload(payload: dict):
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return parse_caixa_draw(
        payload,
        source_url="https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil/3778",
        source_hash=digest,
        captured_at=datetime(2026, 9, 5, tzinfo=timezone.utc),
        raw_payload=raw,
    )


class FakeClient:
    def __init__(self, payload: dict | None = None, *, error: Exception | None = None) -> None:
        self.payload = payload
        self.error = error
        self.requested = []

    def fetch_latest(self):
        self.requested.append("latest")
        if self.error:
            raise self.error
        assert self.payload is not None
        return draw_from_payload(self.payload)

    def fetch_contest(self, contest_number: int):
        self.requested.append(contest_number)
        if self.error:
            raise self.error
        assert self.payload is not None
        return draw_from_payload(self.payload)


class FakeRawClient:
    base_url = "https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil"

    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.raw_requested: list[int | str] = []

    def fetch_latest_payload(self):
        self.raw_requested.append("latest")
        return self.payload

    def fetch_contest_payload(self, contest_number: int):
        self.raw_requested.append(contest_number)
        return self.payload

    def fetch_latest(self):
        raise AssertionError("parser normal não deveria ser chamado pelo probe bruto")

    def fetch_contest(self, contest_number: int):
        raise AssertionError("parser normal não deveria ser chamado pelo probe bruto")


class FakeResponse:
    def __init__(self, payload: object) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.calls: list[tuple[str, float]] = []

    def get(self, url: str, *, timeout: float):
        self.calls.append((url, timeout))
        return FakeResponse(self.payload)


def test_complete_payload_is_ingestion_and_economic_ready() -> None:
    report = inspect_caixa_payload(payload_base())
    assert report.contract_version == SOURCE_CONTRACT_VERSION
    assert len(report.contract_fingerprint) == 64
    assert report.status == "compatible"
    assert report.ingestion_compatible is True
    assert report.economic_ready is True
    assert report.contest_number == 3778
    assert report.draw_date == "2026-09-02"
    assert report.prize_hits == (11, 12, 13, 14, 15)
    assert report.missing_core_fields == ()
    assert report.missing_recommended_fields == ()
    assert report.warnings == ()


def test_known_provider_fields_do_not_create_false_drift_warning() -> None:
    payload = payload_base()
    payload.update(
        {
            "dataProximoConcurso": "15/09/2026",
            "exibirDetalhamentoPorCidade": False,
            "id": None,
            "listaDezenasSegundoSorteio": None,
            "listaMunicipioUFGanhadores": [],
            "listaResultadoEquipeEsportiva": None,
            "localSorteio": "ESPAÇO DA SORTE",
            "nomeMunicipioUFSorteio": "SÃO PAULO, SP",
            "nomeTimeCoracaoMesSorte": "",
            "numeroConcursoAnterior": 3777,
            "numeroConcursoFinal_0_5": 3780,
            "numeroConcursoProximo": 3779,
            "numeroJogo": 8,
            "observacao": "",
            "premiacaoContingencia": None,
            "tipoJogo": "LOTOFACIL",
            "tipoPublicacao": 3,
            "ultimoConcurso": True,
            "valorAcumuladoConcurso_0_5": 0.0,
            "valorAcumuladoConcursoEspecial": 0.0,
            "valorAcumuladoProximoConcurso": 0.0,
            "valorEstimadoProximoConcurso": 1800000.0,
            "valorSaldoReservaGarantidora": 0.0,
            "valorTotalPremioFaixaUm": 0.0,
        }
    )
    report = inspect_caixa_payload(payload)
    assert report.ingestion_compatible is True
    assert report.unknown_top_level_fields == ()
    assert "unknown_fields_observed" not in report.warnings


def test_unknown_field_changes_shape_but_does_not_break_ingestion() -> None:
    original = payload_base()
    changed = payload_base()
    changed["novoCampoDaCaixa"] = {"versao": 2}

    report = inspect_caixa_payload(changed)
    assert report.ingestion_compatible is True
    assert report.economic_ready is True
    assert report.unknown_top_level_fields == ("novoCampoDaCaixa",)
    assert "unknown_fields_observed" in report.warnings
    assert observed_shape_fingerprint(changed) != observed_shape_fingerprint(original)


def test_missing_economic_fields_is_warning_not_core_breakage() -> None:
    payload = payload_base()
    payload.pop("valorArrecadado")
    payload.pop("listaRateioPremio")

    report = inspect_caixa_payload(payload)
    assert report.status == "compatible_with_warnings"
    assert report.ingestion_compatible is True
    assert report.economic_ready is False
    assert set(report.missing_recommended_fields) == {"valorArrecadado", "listaRateioPremio"}
    assert "revenue_unavailable" in report.warnings
    assert "prize_tiers_incomplete" in report.warnings


def test_missing_core_field_is_incompatible() -> None:
    payload = payload_base()
    payload.pop("listaDezenas")

    report = inspect_caixa_payload(payload)
    assert report.status == "incompatible"
    assert report.ingestion_compatible is False
    assert report.economic_ready is False
    assert report.missing_core_fields == ("listaDezenas",)
    assert report.error is not None


def test_semantically_invalid_draw_is_incompatible() -> None:
    payload = payload_base()
    payload["listaDezenas"][-1] = "20"

    report = inspect_caixa_payload(payload)
    assert report.ingestion_compatible is False
    assert report.status == "incompatible"


def test_official_client_raw_path_precedes_domain_parsing() -> None:
    broken_payload = payload_base()
    broken_payload.pop("listaDezenas")
    session = FakeSession(broken_payload)
    client = CaixaLotofacilClient(session=session, timeout=7.5)

    assert client.fetch_latest_payload() == broken_payload
    with pytest.raises(CaixaApiError, match="payload inválido"):
        client.fetch_latest()
    assert len(session.calls) == 2
    assert all(timeout == 7.5 for _, timeout in session.calls)


def test_raw_probe_classifies_contract_breakage_before_domain_parser() -> None:
    payload = payload_base()
    payload.pop("listaDezenas")
    client = FakeRawClient(payload)

    report = probe_caixa_source(client=client)
    assert report.status == "incompatible"
    assert report.ingestion_compatible is False
    assert report.missing_core_fields == ("listaDezenas",)
    assert client.raw_requested == ["latest"]


def test_raw_probe_accepts_non_object_json_as_contract_breakage() -> None:
    client = FakeRawClient(["unexpected", "array"])
    report = probe_caixa_source(client=client)
    assert report.status == "incompatible"
    assert report.ingestion_compatible is False
    assert report.error == "payload JSON não é objeto"


def test_contract_fingerprint_is_stable_and_independent_from_payload() -> None:
    first = contract_fingerprint()
    second = contract_fingerprint()
    assert first == second
    assert len(first) == 64


def test_probe_can_check_specific_contest_without_database() -> None:
    client = FakeClient(payload_base())
    report = probe_caixa_source(client=client, contest_number=3778)
    assert report.ingestion_compatible is True
    assert client.requested == [3778]


def test_raw_probe_can_check_specific_contest_without_domain_parser() -> None:
    client = FakeRawClient(payload_base())
    report = probe_caixa_source(client=client, contest_number=3778)
    assert report.ingestion_compatible is True
    assert client.raw_requested == [3778]


def test_probe_transport_error_is_explicit() -> None:
    client = FakeClient(error=RuntimeError("rede indisponível"))
    report = probe_caixa_source(client=client)
    assert report.status == "transport_error"
    assert report.ingestion_compatible is False
    assert "rede indisponível" in str(report.error)


def test_source_probe_cli_exit_codes_and_json(capsys) -> None:
    complete = FakeClient(payload_base())
    assert source_probe_main([], client=complete) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ingestion_compatible"] is True
    assert payload["economic_ready"] is True

    incomplete_payload = payload_base()
    incomplete_payload.pop("valorArrecadado")
    incomplete_payload.pop("listaRateioPremio")
    incomplete = FakeClient(incomplete_payload)
    assert source_probe_main(["--require-economic-ready"], client=incomplete) == 3
    payload = json.loads(capsys.readouterr().out)
    assert payload["ingestion_compatible"] is True
    assert payload["economic_ready"] is False

    broken = FakeClient(error=RuntimeError("offline"))
    assert source_probe_main([], client=broken) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "transport_error"


def test_source_probe_cli_rejects_invalid_arguments() -> None:
    with pytest.raises(SystemExit):
        source_probe_main(["--contest", "0"], client=FakeClient(payload_base()))
    with pytest.raises(SystemExit):
        source_probe_main(["--timeout", "0"], client=FakeClient(payload_base()))
