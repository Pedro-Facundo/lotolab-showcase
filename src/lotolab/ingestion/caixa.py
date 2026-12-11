"""Cliente da API pública de Loterias CAIXA para a Lotofácil.

A dependência da CAIXA fica isolada neste módulo. Se endpoint ou formato mudarem,
o restante da LotoLab deve continuar intacto.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from lotolab.domain import Draw, PrizeTier, ValidationError, parse_decimal, utc_now


BASE_URL = "https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil"
DEFAULT_TIMEOUT = 25.0


class CaixaApiError(RuntimeError):
    """Falha de comunicação ou formato inesperado da API da CAIXA."""


class CaixaLotofacilClient:
    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or self._build_session()

    @staticmethod
    def _build_session() -> requests.Session:
        retry = Retry(
            total=5,
            connect=5,
            read=5,
            status=5,
            backoff_factor=1.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=4, pool_maxsize=4)
        session = requests.Session()
        session.mount("https://", adapter)
        session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/140.0 Safari/537.36 LotoLab/0.1"
                ),
                "Accept": "application/json",
            }
        )
        return session

    def fetch_latest_payload(self) -> object:
        """Retorna o JSON bruto do último concurso, antes do parser de domínio."""
        return self._request_json(self.base_url)

    def fetch_contest_payload(self, contest_number: int) -> object:
        if contest_number <= 0:
            raise ValueError("contest_number deve ser positivo")
        return self._request_json(f"{self.base_url}/{contest_number}")

    def parse_payload(self, payload: object, *, source_url: str) -> Draw:
        """Converte um JSON já obtido em Draw usando o parser normal de produção.

        O método permite que callers façam um Source Contract probe sobre o JSON
        bruto e, se ele for compatível, reutilizem exatamente o mesmo payload sem
        uma segunda chamada HTTP ao provider.
        """
        if not isinstance(payload, dict):
            raise CaixaApiError("resposta JSON da CAIXA não é um objeto")
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        source_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        try:
            return parse_caixa_draw(
                payload,
                source_url=source_url,
                source_hash=source_hash,
                captured_at=utc_now(),
                raw_payload=canonical,
            )
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            raise CaixaApiError(f"payload inválido recebido de {source_url}: {exc}") from exc

    def fetch_latest(self) -> Draw:
        return self._fetch(self.base_url)

    def fetch_contest(self, contest_number: int) -> Draw:
        if contest_number <= 0:
            raise ValueError("contest_number deve ser positivo")
        return self._fetch(f"{self.base_url}/{contest_number}")

    def _request_json(self, url: str) -> object:
        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise CaixaApiError(f"falha ao consultar {url}: {exc}") from exc

        try:
            return response.json()
        except ValueError as exc:
            raise CaixaApiError(f"resposta não-JSON recebida de {url}") from exc

    def _fetch(self, url: str) -> Draw:
        return self.parse_payload(self._request_json(url), source_url=url)


def parse_caixa_draw(
    payload: dict[str, Any],
    *,
    source_url: str,
    source_hash: str,
    captured_at: datetime,
    raw_payload: str,
) -> Draw:
    numbers = tuple(sorted(int(value) for value in payload["listaDezenas"]))

    raw_order = payload.get("dezenasSorteadasOrdemSorteio")
    draw_order = None
    if raw_order:
        draw_order = tuple(int(value) for value in raw_order)

    tiers: list[PrizeTier] = []
    for item in payload.get("listaRateioPremio") or []:
        hits = _extract_hits(item)
        if hits is None:
            continue
        tiers.append(
            PrizeTier(
                hits=hits,
                winners=int(item.get("numeroDeGanhadores") or 0),
                prize=parse_decimal(item.get("valorPremio")),
            )
        )

    return Draw(
        contest_number=int(payload["numero"]),
        draw_date=datetime.strptime(payload["dataApuracao"], "%d/%m/%Y").date(),
        numbers=numbers,
        draw_order=draw_order,
        accumulated=_parse_optional_bool(payload.get("acumulado")),
        revenue=parse_decimal(payload.get("valorArrecadado")),
        special_indicator=_parse_optional_int(payload.get("indicadorConcursoEspecial")),
        prize_tiers=tuple(sorted(tiers, key=lambda tier: tier.hits, reverse=True)),
        source_url=source_url,
        source_hash=source_hash,
        captured_at=captured_at,
        raw_payload=raw_payload,
    )


def _extract_hits(item: dict[str, Any]) -> int | None:
    description = str(item.get("descricaoFaixa") or "")
    match = re.match(r"\s*(\d{1,2})\s+acertos?", description, flags=re.IGNORECASE)
    if match:
        return int(match.group(1))

    # O campo "faixa" da CAIXA é ordinal (1ª faixa, 2ª faixa etc.), não a
    # quantidade de acertos. Por isso não é usado como fallback silencioso.
    return None


def _parse_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    raise ValidationError(f"booleano inesperado: {value!r}")


def _parse_optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)
