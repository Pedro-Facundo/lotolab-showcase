"""Sincronização da base local com a fonte oficial da Lotofácil."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from lotolab.domain import Draw
from lotolab.ingestion.caixa import CaixaLotofacilClient
from lotolab.storage.sqlite import SQLiteStore


ProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True, slots=True)
class SyncResult:
    remote_latest: int
    requested_start: int
    fetched: int
    changed: int
    unchanged: int
    gaps_after_sync: tuple[int, ...]

    @property
    def complete(self) -> bool:
        return not self.gaps_after_sync


class SyncService:
    def __init__(
        self,
        store: SQLiteStore,
        client: CaixaLotofacilClient,
        *,
        delay_seconds: float = 0.20,
    ) -> None:
        if delay_seconds < 0:
            raise ValueError("delay_seconds não pode ser negativo")
        self.store = store
        self.client = client
        self.delay_seconds = delay_seconds

    def sync(
        self,
        *,
        from_contest: int | None = None,
        progress: ProgressCallback | None = None,
        prefetched_latest: Draw | None = None,
    ) -> SyncResult:
        """Sincroniza concursos, podendo reutilizar o último Draw já consultado.

        `prefetched_latest` existe para o ciclo operacional reutilizar o mesmo
        payload que acabou de passar pelo Source Contract, evitando uma segunda
        requisição ao provider antes da sincronização.
        """
        self.store.initialize()

        latest_remote_draw = prefetched_latest or self.client.fetch_latest()
        remote_latest = latest_remote_draw.contest_number

        local_latest = self.store.latest_contest_number()
        if from_contest is None:
            requested_start = 1 if local_latest is None else 1
        else:
            if from_contest <= 0:
                raise ValueError("from_contest deve ser positivo")
            requested_start = from_contest

        if requested_start > remote_latest:
            raise ValueError(
                f"from_contest={requested_start} é maior que o último concurso {remote_latest}"
            )

        missing = self.store.missing_contests(requested_start, remote_latest)

        # O último concurso é sempre reconsultado/salvo nesta execução. Isso permite
        # detectar correções posteriores da CAIXA sem precisar rebaixar toda a série.
        # Quando o caller já o consultou para o Source Contract, o Draw validado é
        # reutilizado em vez de fazer outra chamada HTTP.
        targets = list(missing)
        if remote_latest not in targets:
            targets.append(remote_latest)
        targets.sort()

        changed = 0
        unchanged = 0
        fetched = 0
        total = len(targets)

        for index, contest_number in enumerate(targets, start=1):
            if contest_number == remote_latest:
                draw = latest_remote_draw
            else:
                draw = self.client.fetch_contest(contest_number)

            if draw.contest_number != contest_number:
                raise RuntimeError(
                    "fonte retornou concurso diferente do solicitado: "
                    f"esperado={contest_number}, recebido={draw.contest_number}"
                )

            if self.store.save_draw(draw):
                changed += 1
                status = "changed"
            else:
                unchanged += 1
                status = "unchanged"

            fetched += 1
            if progress is not None:
                progress(index, total, f"concurso {contest_number}: {status}")

            if self.delay_seconds and index < total:
                time.sleep(self.delay_seconds)

        gaps = tuple(self.store.missing_contests(requested_start, remote_latest))
        return SyncResult(
            remote_latest=remote_latest,
            requested_start=requested_start,
            fetched=fetched,
            changed=changed,
            unchanged=unchanged,
            gaps_after_sync=gaps,
        )
