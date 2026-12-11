"""Contrato semântico e probe read-only da fonte oficial da CAIXA.

O objetivo não é exigir um JSON byte a byte idêntico. Campos novos podem aparecer
sem quebrar a ingestão. O probe separa:

- compatibilidade necessária para interpretar um concurso;
- disponibilidade dos campos recomendados para auditoria/economia;
- fingerprint da forma observada, útil para detectar drift do provider.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from lotolab.domain import Draw, ValidationError
from lotolab.ingestion.caixa import (
    BASE_URL,
    CaixaApiError,
    CaixaLotofacilClient,
    parse_caixa_draw,
)


SOURCE_CONTRACT_VERSION = "1.0.0"
CORE_REQUIRED_FIELDS = ("numero", "dataApuracao", "listaDezenas")
RECOMMENDED_FIELDS = (
    "dezenasSorteadasOrdemSorteio",
    "valorArrecadado",
    "listaRateioPremio",
)
EXPECTED_PRIZE_HITS = frozenset(range(11, 16))

# Campos observados no provider oficial em 05/09/2026. Eles não fazem parte do
# núcleo semântico obrigatório; servem apenas para que o detector de drift não
# trate a forma já conhecida da CAIXA como novidade. Campos adicionais continuam
# permitidos e são reportados, não bloqueados automaticamente.
KNOWN_TOP_LEVEL_FIELDS = frozenset(
    {
        "acumulado",
        "dataApuracao",
        "dataProximoConcurso",
        "dezenasSorteadasOrdemSorteio",
        "exibirDetalhamentoPorCidade",
        "id",
        "indicadorConcursoEspecial",
        "listaDezenas",
        "listaDezenasSegundoSorteio",
        "listaMunicipioUFGanhadores",
        "listaRateioPremio",
        "listaResultadoEquipeEsportiva",
        "localSorteio",
        "nomeMunicipioUFSorteio",
        "nomeTimeCoracaoMesSorte",
        "numero",
        "numeroConcursoAnterior",
        "numeroConcursoFinal_0_5",
        "numeroConcursoProximo",
        "numeroJogo",
        "observacao",
        "premiacaoContingencia",
        "tipoJogo",
        "tipoPublicacao",
        "ultimoConcurso",
        "valorArrecadado",
        "valorAcumuladoConcurso_0_5",
        "valorAcumuladoConcursoEspecial",
        "valorAcumuladoProximoConcurso",
        "valorEstimadoProximoConcurso",
        "valorSaldoReservaGarantidora",
        "valorTotalPremioFaixaUm",
    }
)


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _json_kind(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return type(value).__name__


def _shape(value: object) -> object:
    if isinstance(value, dict):
        return {
            "type": "object",
            "fields": {str(key): _shape(item) for key, item in sorted(value.items())},
        }
    if isinstance(value, list):
        item_shapes = {_canonical_json(_shape(item)) for item in value}
        return {
            "type": "array",
            "item_shapes": [json.loads(item) for item in sorted(item_shapes)],
        }
    return {"type": _json_kind(value)}


def observed_shape_fingerprint(payload: dict[str, Any]) -> str:
    return _sha256_text(_canonical_json(_shape(payload)))


def contract_fingerprint() -> str:
    contract = {
        "version": SOURCE_CONTRACT_VERSION,
        "core_required_fields": list(CORE_REQUIRED_FIELDS),
        "recommended_fields": list(RECOMMENDED_FIELDS),
        "expected_prize_hits": sorted(EXPECTED_PRIZE_HITS),
        "semantics": {
            "numbers": "exactly_15_unique_integers_1_to_25",
            "draw_order": "when_present_same_set_as_numbers",
            "revenue": "recommended_for_economic_evaluation",
            "prize_tiers": "recommended_11_to_15_for_economic_evaluation",
            "unknown_fields": "allowed_and_reported",
        },
    }
    return _sha256_text(_canonical_json(contract))


@dataclass(frozen=True, slots=True)
class SourceProbeReport:
    contract_version: str
    contract_fingerprint: str
    status: str
    ingestion_compatible: bool
    economic_ready: bool
    contest_number: int | None
    draw_date: str | None
    source_hash: str | None
    observed_shape_fingerprint: str | None
    missing_core_fields: tuple[str, ...]
    missing_recommended_fields: tuple[str, ...]
    unknown_top_level_fields: tuple[str, ...]
    prize_hits: tuple[int, ...]
    warnings: tuple[str, ...]
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def inspect_caixa_payload(
    payload: object,
    *,
    source_url: str = BASE_URL,
) -> SourceProbeReport:
    """Valida um payload sem persistir qualquer dado."""

    contract_sha = contract_fingerprint()
    if not isinstance(payload, dict):
        return SourceProbeReport(
            contract_version=SOURCE_CONTRACT_VERSION,
            contract_fingerprint=contract_sha,
            status="incompatible",
            ingestion_compatible=False,
            economic_ready=False,
            contest_number=None,
            draw_date=None,
            source_hash=None,
            observed_shape_fingerprint=None,
            missing_core_fields=CORE_REQUIRED_FIELDS,
            missing_recommended_fields=RECOMMENDED_FIELDS,
            unknown_top_level_fields=(),
            prize_hits=(),
            warnings=(),
            error="payload JSON não é objeto",
        )

    missing_core = tuple(field for field in CORE_REQUIRED_FIELDS if field not in payload)
    missing_recommended = tuple(field for field in RECOMMENDED_FIELDS if field not in payload)
    unknown = tuple(sorted(set(payload) - KNOWN_TOP_LEVEL_FIELDS))
    shape_sha = observed_shape_fingerprint(payload)
    raw = _canonical_json(payload)
    source_hash = _sha256_text(raw)

    try:
        draw = parse_caixa_draw(
            payload,
            source_url=source_url,
            source_hash=source_hash,
            captured_at=datetime.now(timezone.utc),
            raw_payload=raw,
        )
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        return SourceProbeReport(
            contract_version=SOURCE_CONTRACT_VERSION,
            contract_fingerprint=contract_sha,
            status="incompatible",
            ingestion_compatible=False,
            economic_ready=False,
            contest_number=None,
            draw_date=None,
            source_hash=source_hash,
            observed_shape_fingerprint=shape_sha,
            missing_core_fields=missing_core,
            missing_recommended_fields=missing_recommended,
            unknown_top_level_fields=unknown,
            prize_hits=(),
            warnings=(),
            error=f"{type(exc).__name__}: {exc}",
        )

    prize_hits = tuple(sorted(tier.hits for tier in draw.prize_tiers))
    warnings: list[str] = []
    if missing_recommended:
        warnings.append("recommended_fields_missing")
    if draw.draw_order is None:
        warnings.append("draw_order_unavailable")
    if draw.revenue is None:
        warnings.append("revenue_unavailable")
    missing_tiers = EXPECTED_PRIZE_HITS - set(prize_hits)
    if missing_tiers:
        warnings.append("prize_tiers_incomplete")
    if unknown:
        warnings.append("unknown_fields_observed")

    economic_ready = draw.revenue is not None and not missing_tiers
    status = "compatible" if not warnings else "compatible_with_warnings"
    return SourceProbeReport(
        contract_version=SOURCE_CONTRACT_VERSION,
        contract_fingerprint=contract_sha,
        status=status,
        ingestion_compatible=True,
        economic_ready=economic_ready,
        contest_number=draw.contest_number,
        draw_date=draw.draw_date.isoformat(),
        source_hash=draw.source_hash,
        observed_shape_fingerprint=shape_sha,
        missing_core_fields=missing_core,
        missing_recommended_fields=missing_recommended,
        unknown_top_level_fields=unknown,
        prize_hits=prize_hits,
        warnings=tuple(sorted(set(warnings))),
        error=None,
    )


def inspect_draw_raw_payload(draw: Draw) -> SourceProbeReport:
    """Revalida o payload bruto que originou um Draw já parseado."""

    try:
        payload = json.loads(draw.raw_payload)
    except json.JSONDecodeError as exc:
        return SourceProbeReport(
            contract_version=SOURCE_CONTRACT_VERSION,
            contract_fingerprint=contract_fingerprint(),
            status="incompatible",
            ingestion_compatible=False,
            economic_ready=False,
            contest_number=draw.contest_number,
            draw_date=draw.draw_date.isoformat(),
            source_hash=draw.source_hash,
            observed_shape_fingerprint=None,
            missing_core_fields=(),
            missing_recommended_fields=(),
            unknown_top_level_fields=(),
            prize_hits=(),
            warnings=(),
            error=f"raw_payload inválido: {exc}",
        )
    return inspect_caixa_payload(payload, source_url=draw.source_url)


def _raw_probe(
    api: object,
    *,
    contest_number: int | None,
) -> SourceProbeReport | None:
    """Usa o caminho JSON bruto quando o cliente o disponibiliza."""

    if contest_number is None:
        fetch_payload = getattr(api, "fetch_latest_payload", None)
        source_url = str(getattr(api, "base_url", BASE_URL))
        if not callable(fetch_payload):
            return None
        payload = fetch_payload()
    else:
        fetch_payload = getattr(api, "fetch_contest_payload", None)
        base_url = str(getattr(api, "base_url", BASE_URL)).rstrip("/")
        source_url = f"{base_url}/{contest_number}"
        if not callable(fetch_payload):
            return None
        payload = fetch_payload(contest_number)
    return inspect_caixa_payload(payload, source_url=source_url)


def probe_caixa_source(
    *,
    client: CaixaLotofacilClient | None = None,
    contest_number: int | None = None,
) -> SourceProbeReport:
    """Consulta um concurso e valida o contrato sem tocar no banco local.

    O cliente oficial expõe o JSON bruto antes do parser de domínio. Isso permite
    distinguir uma resposta semanticamente incompatível de uma falha de rede.
    Clientes injetados que não oferecem o caminho bruto continuam suportados por
    compatibilidade, revalidando o `raw_payload` do Draw retornado.
    """

    api = client or CaixaLotofacilClient()
    try:
        raw_report = _raw_probe(api, contest_number=contest_number)
        if raw_report is not None:
            return raw_report
        draw = api.fetch_latest() if contest_number is None else api.fetch_contest(contest_number)
    except (CaixaApiError, RuntimeError, ValueError) as exc:
        return SourceProbeReport(
            contract_version=SOURCE_CONTRACT_VERSION,
            contract_fingerprint=contract_fingerprint(),
            status="transport_error",
            ingestion_compatible=False,
            economic_ready=False,
            contest_number=contest_number,
            draw_date=None,
            source_hash=None,
            observed_shape_fingerprint=None,
            missing_core_fields=(),
            missing_recommended_fields=(),
            unknown_top_level_fields=(),
            prize_hits=(),
            warnings=(),
            error=f"{type(exc).__name__}: {exc}",
        )
    return inspect_draw_raw_payload(draw)
