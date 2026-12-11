"""Política v1 para considerar troca do Shadow Champion.

A política é deliberadamente conservadora e NÃO altera o CompetitionPlan. Ela
somente avalia se um Challenger acumulou evidência suficiente para justificar uma
nova versão explícita do plano prospectivo.

As revisões formais acontecem apenas em checkpoints pré-registrados para evitar
optional stopping: 100, 150, 200 e depois a cada 50 concursos pareados.

Nos checkpoints, todos os Challengers ativos do plano formam uma família de testes
prospectivos. Os p-values pareados são ajustados por Holm-Bonferroni antes de um
Challenger poder ser considerado elegível.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from pathlib import Path
from statistics import mean, stdev

from lotolab.evaluation.suite_family import holm_adjust


POLICY_VERSION = "champion-promotion-v1.0.0"
MIN_PAIRED_CONTESTS = 100
ALPHA = 0.05
REVIEW_CHECKPOINTS = (100, 150, 200)
REVIEW_STEP_AFTER_200 = 50
_MODEL_PARAMETER_KEYS = ("window", "prior_strength", "half_life")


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


def _normal_survival(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _effective_shadow_parameters(metadata: dict[str, object]) -> dict[str, object]:
    """Espelha `effective_model_parameters` usando metadata congelada."""
    return {key: metadata[key] for key in _MODEL_PARAMETER_KEYS if key in metadata}


def is_review_checkpoint(paired_contests: int) -> bool:
    if paired_contests in REVIEW_CHECKPOINTS:
        return True
    return (
        paired_contests > REVIEW_CHECKPOINTS[-1]
        and paired_contests % REVIEW_STEP_AFTER_200 == 0
    )


def next_review_checkpoint(paired_contests: int) -> int:
    for checkpoint in REVIEW_CHECKPOINTS:
        if paired_contests < checkpoint:
            return checkpoint
    remainder = paired_contests % REVIEW_STEP_AFTER_200
    return paired_contests + (
        REVIEW_STEP_AFTER_200 - remainder if remainder else REVIEW_STEP_AFTER_200
    )


def _targets_are_contiguous(targets: set[int]) -> bool:
    if not targets:
        return False
    ordered = sorted(targets)
    return ordered == list(range(ordered[0], ordered[-1] + 1))


class PromotionStatus(StrEnum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    WAIT_FOR_REVIEW_CHECKPOINT = "WAIT_FOR_REVIEW_CHECKPOINT"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    ELIGIBLE_FOR_PLAN_CHANGE = "ELIGIBLE_FOR_PLAN_CHANGE"


@dataclass(frozen=True, slots=True)
class PairedEvidence:
    paired_contests: int
    first_target: int | None
    last_target: int | None
    champion_mean_hits: float | None
    challenger_mean_hits: float | None
    mean_delta_hits: float | None
    delta_standard_error: float | None
    delta_ci95_low: float | None
    delta_ci95_high: float | None
    p_one_sided: float | None
    prospective_holm_adjusted_p: float | None
    prospective_family_size: int | None
    first_half_mean_delta: float | None
    second_half_mean_delta: float | None
    evidence_fingerprint: str | None


@dataclass(frozen=True, slots=True)
class PromotionDecision:
    policy_version: str
    status: PromotionStatus
    plan_id: str
    champion_model_id: str | None
    champion_model_version: str | None
    challenger_model_id: str
    challenger_model_version: str | None
    family_evaluation_key: str
    family_case_id: str | None
    family_gate_passed: bool
    paired: PairedEvidence
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["status"] = self.status.value
        return payload


@dataclass(frozen=True, slots=True)
class _ShadowRow:
    target: int
    model_id: str
    model_version: str
    role: str
    payload_hash: str
    hits: int
    parameters: dict[str, object]


def _empty_paired_evidence() -> PairedEvidence:
    return PairedEvidence(
        paired_contests=0,
        first_target=None,
        last_target=None,
        champion_mean_hits=None,
        challenger_mean_hits=None,
        mean_delta_hits=None,
        delta_standard_error=None,
        delta_ci95_low=None,
        delta_ci95_high=None,
        p_one_sided=None,
        prospective_holm_adjusted_p=None,
        prospective_family_size=None,
        first_half_mean_delta=None,
        second_half_mean_delta=None,
        evidence_fingerprint=None,
    )


def _redact_inference(evidence: PairedEvidence) -> PairedEvidence:
    """Fora de checkpoint não expõe inferência formal que incentive peeking."""
    return replace(
        evidence,
        delta_ci95_low=None,
        delta_ci95_high=None,
        p_one_sided=None,
        prospective_holm_adjusted_p=None,
        prospective_family_size=None,
    )


def _load_family_gate(
    db: Path,
    *,
    evaluation_key: str,
    challenger_model_id: str,
    challenger_model_version: str,
    challenger_parameters: dict[str, object],
) -> tuple[bool, str | None, tuple[str, ...]]:
    conn = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        table = conn.execute(
            """
            SELECT 1 FROM sqlite_master
            WHERE type='table' AND name='benchmark_suite_evaluations'
            """
        ).fetchone()
        if table is None:
            return False, None, ("avaliação familiar ainda não existe",)
        row = conn.execute(
            """
            SELECT result_hash, payload_hash, payload_json
            FROM benchmark_suite_evaluations
            WHERE evaluation_key=?
            """,
            (evaluation_key,),
        ).fetchone()
        if row is None:
            return False, None, ("evaluation_key familiar não encontrado",)

        payload_json = str(row["payload_json"])
        if _sha256_text(payload_json) != str(row["payload_hash"]):
            raise RuntimeError("payload_hash da avaliação familiar não confere")
        payload = json.loads(payload_json)
        result_payload = {
            "verdict": payload["verdict"],
            "best_case_id": payload["best_case_id"],
            "holm_significant_cases": payload["holm_significant_cases"],
            "method": payload["method"],
            "cases": payload["cases"],
        }
        if _sha256_text(_canonical_json(result_payload)) != str(row["result_hash"]):
            raise RuntimeError("result_hash da avaliação familiar não confere")

        significant = set(str(value) for value in payload["holm_significant_cases"])
        candidates = [
            item
            for item in payload["cases"]
            if str(item.get("model_id")) == challenger_model_id
            and str(item.get("model_version")) == challenger_model_version
            and bool(item.get("holm_significant"))
            and str(item.get("case_id")) in significant
        ]
        candidates.sort(
            key=lambda item: (
                float(item.get("holm_adjusted_p") or 1.0),
                -float(item.get("mean_hits") or 0.0),
                str(item.get("case_id")),
            )
        )

        for item in candidates:
            experiment_key = str(item.get("experiment_key") or "")
            experiment = conn.execute(
                """
                SELECT result_hash, payload_hash, payload_json
                FROM experiment_records
                WHERE experiment_key=?
                """,
                (experiment_key,),
            ).fetchone()
            if experiment is None:
                continue
            experiment_json = str(experiment["payload_json"])
            if _sha256_text(experiment_json) != str(experiment["payload_hash"]):
                raise RuntimeError("payload_hash do experimento familiar não confere")
            experiment_payload = json.loads(experiment_json)
            if experiment_payload.get("result_hash") != str(experiment["result_hash"]):
                raise RuntimeError("result_hash interno do experimento familiar diverge")
            parameters = experiment_payload.get("parameters") or {}
            model_parameters = parameters.get("model") if isinstance(parameters, dict) else None
            if model_parameters == challenger_parameters:
                return True, str(item["case_id"]), ()
    finally:
        conn.close()

    return (
        False,
        None,
        (
            "challenger não possui case Holm-significativo com o mesmo modelo, versão e parâmetros do Shadow",
        ),
    )


def _load_shadow_rows(db: Path, *, plan_id: str) -> tuple[_ShadowRow, ...]:
    conn = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        rows = conn.execute(
            """
            SELECT p.target_contest, p.model_id, p.model_version,
                   p.payload_hash, p.metadata_json, e.hits
            FROM shadow_predictions p
            JOIN shadow_evaluations e ON e.prediction_hash = p.payload_hash
            WHERE p.model_id NOT LIKE 'manual:%'
            ORDER BY p.target_contest, p.model_id, p.model_version
            """
        ).fetchall()
    finally:
        conn.close()

    result: list[_ShadowRow] = []
    for row in rows:
        try:
            metadata = json.loads(str(row["metadata_json"]))
        except json.JSONDecodeError as exc:
            raise RuntimeError("metadata Shadow inválida") from exc
        if not isinstance(metadata, dict):
            raise RuntimeError("metadata Shadow não é objeto")
        if metadata.get("competition_plan") != plan_id:
            continue
        role = str(metadata.get("competition_role") or "")
        if role not in {"shadow_champion", "challenger", "baseline"}:
            raise RuntimeError("competition_role ausente/inválido em previsão oficial")
        result.append(
            _ShadowRow(
                target=int(row["target_contest"]),
                model_id=str(row["model_id"]),
                model_version=str(row["model_version"]),
                role=role,
                payload_hash=str(row["payload_hash"]),
                hits=int(row["hits"]),
                parameters=_effective_shadow_parameters(metadata),
            )
        )
    return tuple(result)


def _paired_evidence(
    champion: list[_ShadowRow],
    challenger: list[_ShadowRow],
) -> PairedEvidence:
    champ_by_target = {row.target: row for row in champion}
    challenge_by_target = {row.target: row for row in challenger}
    targets = sorted(set(champ_by_target) & set(challenge_by_target))
    if not targets:
        return _empty_paired_evidence()

    champ_hits = [champ_by_target[target].hits for target in targets]
    challenge_hits = [challenge_by_target[target].hits for target in targets]
    deltas = [candidate - current for candidate, current in zip(challenge_hits, champ_hits)]

    delta_mean = mean(deltas)
    if len(deltas) >= 2:
        se = stdev(deltas) / math.sqrt(len(deltas))
        ci_low = delta_mean - 1.96 * se
        ci_high = delta_mean + 1.96 * se
        if se == 0:
            p = 0.0 if delta_mean > 0 else 0.5 if delta_mean == 0 else 1.0
        else:
            p = _normal_survival(delta_mean / se)
    else:
        se = ci_low = ci_high = p = None

    midpoint = len(deltas) // 2
    first = deltas[:midpoint]
    second = deltas[midpoint:]
    fingerprint_payload = [
        {
            "target": target,
            "champion_hash": champ_by_target[target].payload_hash,
            "challenger_hash": challenge_by_target[target].payload_hash,
            "champion_hits": champ_by_target[target].hits,
            "challenger_hits": challenge_by_target[target].hits,
        }
        for target in targets
    ]
    return PairedEvidence(
        paired_contests=len(targets),
        first_target=targets[0],
        last_target=targets[-1],
        champion_mean_hits=mean(champ_hits),
        challenger_mean_hits=mean(challenge_hits),
        mean_delta_hits=delta_mean,
        delta_standard_error=se,
        delta_ci95_low=ci_low,
        delta_ci95_high=ci_high,
        p_one_sided=p,
        prospective_holm_adjusted_p=None,
        prospective_family_size=None,
        first_half_mean_delta=(mean(first) if first else None),
        second_half_mean_delta=(mean(second) if second else None),
        evidence_fingerprint=_sha256_text(_canonical_json(fingerprint_payload)),
    )


def _prospective_family(
    champion: list[_ShadowRow],
    rows: tuple[_ShadowRow, ...],
) -> tuple[dict[str, PairedEvidence], bool, tuple[str, ...]]:
    """Calcula Holm prospectivo para todos os Challengers ativos do plano."""
    groups: dict[str, list[_ShadowRow]] = {}
    for row in rows:
        if row.role == "challenger":
            groups.setdefault(row.model_id, []).append(row)

    reasons: list[str] = []
    if not groups:
        return {}, False, ("plano não possui Challengers para correção prospectiva",)

    champion_targets = {row.target for row in champion}
    evidences: dict[str, PairedEvidence] = {}
    raw_p: list[float] = []
    ordered_ids = sorted(groups)

    for model_id in ordered_ids:
        candidate_rows = groups[model_id]
        configs = {
            (row.model_version, _canonical_json(row.parameters)) for row in candidate_rows
        }
        if len(configs) != 1:
            reasons.append(
                f"challenger {model_id} possui múltiplas configurações no mesmo plano"
            )
            continue

        targets = {row.target for row in candidate_rows}
        if targets != champion_targets:
            reasons.append(
                f"challenger {model_id} possui série assimétrica em relação ao Champion"
            )
            continue
        if not _targets_are_contiguous(targets):
            reasons.append(f"challenger {model_id} possui gaps na série prospectiva")
            continue

        evidence = _paired_evidence(champion, candidate_rows)
        if evidence.p_one_sided is None:
            reasons.append(f"challenger {model_id} sem p-value prospectivo calculável")
            continue
        evidences[model_id] = evidence
        raw_p.append(evidence.p_one_sided)

    if reasons or len(evidences) != len(groups):
        return evidences, False, tuple(reasons)

    adjusted = holm_adjust(raw_p)
    family_size = len(ordered_ids)
    for index, model_id in enumerate(ordered_ids):
        evidences[model_id] = replace(
            evidences[model_id],
            prospective_holm_adjusted_p=adjusted[index],
            prospective_family_size=family_size,
        )
    return evidences, True, ()


def _evaluate_champion_promotion(
    db_path: str | Path,
    *,
    plan_id: str,
    challenger_model_id: str,
    family_evaluation_key: str,
    min_paired_contests: int,
    alpha: float,
    enforce_checkpoints: bool,
) -> PromotionDecision:
    """Implementação interna. A API pública usa constantes congeladas da política."""
    if min_paired_contests < 30:
        raise ValueError("min_paired_contests deve ser >= 30")
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha deve estar entre 0 e 1")
    db = Path(db_path)
    if not db.is_file():
        raise FileNotFoundError(db)

    rows = _load_shadow_rows(db, plan_id=plan_id)
    champions = [row for row in rows if row.role == "shadow_champion"]
    champion_configs = {
        (row.model_id, row.model_version, _canonical_json(row.parameters))
        for row in champions
    }
    if len(champion_configs) != 1:
        return PromotionDecision(
            POLICY_VERSION,
            PromotionStatus.NOT_ELIGIBLE,
            plan_id,
            None,
            None,
            challenger_model_id,
            None,
            family_evaluation_key,
            None,
            False,
            _empty_paired_evidence(),
            ("plano não possui uma configuração única de Champion avaliado",),
        )

    champion_model_id, champion_model_version, _ = next(iter(champion_configs))
    challenger_rows = [
        row
        for row in rows
        if row.role == "challenger" and row.model_id == challenger_model_id
    ]
    challenger_configs = {
        (row.model_id, row.model_version, _canonical_json(row.parameters))
        for row in challenger_rows
    }
    if len(challenger_configs) != 1:
        return PromotionDecision(
            POLICY_VERSION,
            PromotionStatus.NOT_ELIGIBLE,
            plan_id,
            champion_model_id,
            champion_model_version,
            challenger_model_id,
            None,
            family_evaluation_key,
            None,
            False,
            _paired_evidence(champions, challenger_rows),
            ("challenger não possui uma configuração única no plano avaliado",),
        )

    _, challenger_version, challenger_params_json = next(iter(challenger_configs))
    challenger_parameters = json.loads(challenger_params_json)
    family_ok, family_case_id, family_reasons = _load_family_gate(
        db,
        evaluation_key=family_evaluation_key,
        challenger_model_id=challenger_model_id,
        challenger_model_version=challenger_version,
        challenger_parameters=challenger_parameters,
    )
    reasons = list(family_reasons)
    paired = _paired_evidence(champions, challenger_rows)

    champion_targets = {row.target for row in champions}
    challenger_targets = {row.target for row in challenger_rows}
    series_symmetric = champion_targets == challenger_targets
    series_contiguous = (
        series_symmetric
        and _targets_are_contiguous(champion_targets)
        and _targets_are_contiguous(challenger_targets)
    )
    if not series_symmetric:
        reasons.append(
            "séries prospectivas avaliadas são assimétricas entre Champion e Challenger; promoção recusada"
        )
    elif not series_contiguous:
        reasons.append(
            "série prospectiva pareada possui gaps de concursos; promoção recusada"
        )

    if not family_ok:
        reasons.append(
            "gate histórico familiar ainda não foi satisfeito para a configuração atual"
        )
    if paired.paired_contests < min_paired_contests:
        reasons.append(
            f"amostra prospectiva pareada insuficiente: {paired.paired_contests}/{min_paired_contests}"
        )
        return PromotionDecision(
            POLICY_VERSION,
            PromotionStatus.INSUFFICIENT_DATA,
            plan_id,
            champion_model_id,
            champion_model_version,
            challenger_model_id,
            challenger_version,
            family_evaluation_key,
            family_case_id,
            family_ok,
            _redact_inference(paired),
            tuple(reasons),
        )

    if enforce_checkpoints and not is_review_checkpoint(paired.paired_contests):
        next_checkpoint = next_review_checkpoint(paired.paired_contests)
        reasons.append(
            "revisão formal fora de checkpoint pré-registrado; "
            f"próxima revisão em {next_checkpoint} concursos pareados"
        )
        return PromotionDecision(
            POLICY_VERSION,
            PromotionStatus.WAIT_FOR_REVIEW_CHECKPOINT,
            plan_id,
            champion_model_id,
            champion_model_version,
            challenger_model_id,
            challenger_version,
            family_evaluation_key,
            family_case_id,
            family_ok,
            _redact_inference(paired),
            tuple(reasons),
        )

    prospective_evidence, prospective_family_ok, prospective_reasons = _prospective_family(
        champions,
        rows,
    )
    reasons.extend(prospective_reasons)
    paired = prospective_evidence.get(challenger_model_id, paired)
    if not prospective_family_ok:
        reasons.append(
            "família prospectiva de Challengers não pôde ser corrigida integralmente por Holm"
        )

    statistical_ok = (
        paired.mean_delta_hits is not None
        and paired.mean_delta_hits > 0
        and paired.delta_ci95_low is not None
        and paired.delta_ci95_low > 0
        and paired.prospective_holm_adjusted_p is not None
        and paired.prospective_holm_adjusted_p <= alpha
    )
    stability_ok = (
        paired.first_half_mean_delta is not None
        and paired.second_half_mean_delta is not None
        and paired.first_half_mean_delta >= 0
        and paired.second_half_mean_delta > 0
    )
    if not statistical_ok:
        reasons.append(
            "vantagem pareada prospectiva não supera zero após IC95% e Holm entre Challengers"
        )
    if not stability_ok:
        reasons.append(
            "vantagem não é estável entre primeira e segunda metade da amostra"
        )

    eligible = (
        family_ok
        and series_symmetric
        and series_contiguous
        and prospective_family_ok
        and statistical_ok
        and stability_ok
    )
    if eligible:
        reasons.append(
            "challenger pode ser considerado para NOVA versão explícita do Shadow Plan; "
            "nenhuma promoção automática foi executada"
        )
    return PromotionDecision(
        POLICY_VERSION,
        (
            PromotionStatus.ELIGIBLE_FOR_PLAN_CHANGE
            if eligible
            else PromotionStatus.NOT_ELIGIBLE
        ),
        plan_id,
        champion_model_id,
        champion_model_version,
        challenger_model_id,
        challenger_version,
        family_evaluation_key,
        family_case_id,
        family_ok,
        paired,
        tuple(reasons),
    )


def evaluate_champion_promotion(
    db_path: str | Path,
    *,
    plan_id: str,
    challenger_model_id: str,
    family_evaluation_key: str,
) -> PromotionDecision:
    """Executa a política v1 com parâmetros públicos imutáveis.

    Alterar alpha, amostra mínima ou checkpoints exige nova POLICY_VERSION, não
    argumento de chamada. Isso impede afrouxar o gate depois de observar dados.
    """
    return _evaluate_champion_promotion(
        db_path,
        plan_id=plan_id,
        challenger_model_id=challenger_model_id,
        family_evaluation_key=family_evaluation_key,
        min_paired_contests=MIN_PAIRED_CONTESTS,
        alpha=ALPHA,
        enforce_checkpoints=True,
    )
