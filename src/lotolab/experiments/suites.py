"""Suites de benchmark pré-registradas.

As configurações ficam versionadas em código antes de observar os resultados da
base real. Isso reduz liberdade retrospectiva para escolher somente janelas que
pareceram funcionar melhor.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from lotolab.models.factory import MODEL_IDS


@dataclass(frozen=True, slots=True)
class SuiteCase:
    case_id: str
    model_id: str
    window: int | None
    min_train_size: int = 200
    base_seed: int = 0

    def __post_init__(self) -> None:
        if not self.case_id or not self.model_id:
            raise ValueError("case_id e model_id são obrigatórios")
        if self.model_id not in MODEL_IDS:
            raise ValueError(f"model_id desconhecido: {self.model_id}")
        if self.window is not None and self.window <= 0:
            raise ValueError("window deve ser positiva ou None")
        if self.min_train_size <= 0:
            raise ValueError("min_train_size deve ser positivo")


@dataclass(frozen=True, slots=True)
class BenchmarkSuite:
    suite_id: str
    version: str
    description: str
    cases: tuple[SuiteCase, ...]

    def __post_init__(self) -> None:
        if not self.suite_id or not self.version:
            raise ValueError("suite_id e version são obrigatórios")
        if not self.cases:
            raise ValueError("suite deve conter ao menos um caso")
        ids = [case.case_id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("case_id duplicado na suite")

    def manifest(self) -> dict[str, object]:
        """Manifesto científico: somente campos que alteram a execução."""
        return {
            "suite_id": self.suite_id,
            "version": self.version,
            "cases": [
                {
                    "case_id": case.case_id,
                    "model_id": case.model_id,
                    "window": case.window,
                    "min_train_size": case.min_train_size,
                    "base_seed": case.base_seed,
                }
                for case in self.cases
            ],
        }

    def manifest_json(self) -> str:
        return json.dumps(
            self.manifest(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    @property
    def manifest_hash(self) -> str:
        return hashlib.sha256(self.manifest_json().encode("utf-8")).hexdigest()


CORE_SUITE_V0_1 = BenchmarkSuite(
    suite_id="lotofacil-core",
    version="0.1.0",
    description=(
        "Suite de baselines: sorteio uniforme e ranking de frequência em várias janelas."
    ),
    cases=(
        SuiteCase("uniform-random-seed0", "uniform_random", None, base_seed=0),
        SuiteCase("frequency-all", "frequency_rank", None),
        SuiteCase("frequency-w10", "frequency_rank", 10),
        SuiteCase("frequency-w20", "frequency_rank", 20),
        SuiteCase("frequency-w50", "frequency_rank", 50),
        SuiteCase("frequency-w100", "frequency_rank", 100),
        SuiteCase("frequency-w250", "frequency_rank", 250),
        SuiteCase("frequency-w500", "frequency_rank", 500),
    ),
)


SUITES = {
    f"{CORE_SUITE_V0_1.suite_id}@{CORE_SUITE_V0_1.version}": CORE_SUITE_V0_1,
}


def get_suite(name: str) -> BenchmarkSuite:
    try:
        return SUITES[name]
    except KeyError as exc:
        raise ValueError(f"suite desconhecida: {name}") from exc
