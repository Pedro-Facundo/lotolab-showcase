"""ResearchPlan pré-registrado para a primeira execução sobre a base oficial real.

O plano congela decisões que podem ser definidas antes de observar os resultados
completos. Alterações futuras exigem uma nova versão do plano; não se reescreve o
manifesto v1 depois de conhecer os resultados.
"""

from __future__ import annotations

import hashlib
import json

from lotolab.experiments.suites import CORE_SUITE_V0_1


PLAN_ID = "preinstall-research-v1"
PLAN_VERSION = "1.0.0"


def research_plan_v1_manifest() -> dict[str, object]:
    return {
        "plan_id": PLAN_ID,
        "version": PLAN_VERSION,
        "status": "preregistered_before_first_real_execution",
        "data": {
            "source": "caixa_official_lotofacil",
            "history_scope": "full_history_available_at_execution",
            "minimum_training_contests": 200,
            "target_order": "strictly_temporal",
            "future_information_allowed_in_selection": False,
        },
        "benchmark_suites": [
            {
                "suite_id": CORE_SUITE_V0_1.suite_id,
                "version": CORE_SUITE_V0_1.version,
                "manifest_sha256": CORE_SUITE_V0_1.manifest_hash,
            },
        ],
        "crowd": {
            "stage": "specification_diagnostic_only",
            "outcome": "winners_14",
            "exposure": "revenue_divided_by_documented_simple_bet_cost",
            "reference": "poisson_intercept_only_with_exposure",
            "automatic_model_family_selection": False,
            "required_observations_for_diagnostic": 2,
            "decision": (
                "inspect dispersion, zeros, price regimes and special contests before "
                "registering any inferential crowd model"
            ),
        },
        "portfolio": {
            "benchmark_id": "portfolio-policy-benchmark-v1",
            "scientific_model": "frequency_rank",
            "window": 50,
            "minimum_training_contests": 200,
            "candidate_count": 500,
            "portfolio_size": 10,
            "candidate_seed_rule": "target_contest",
            "random_seed_rule": "target_contest_plus_1000000",
            "science_weight": 1.0,
            "overlap_weight": 0.75,
            "crowd_weight": 0.0,
            "policies": ["optimized", "top_n", "random"],
            "unit_of_analysis": "contest",
            "selection_before_target_reveal": True,
            "note": (
                "crowd_weight remains zero until an inferential crowd model is separately "
                "specified and validated"
            ),
        },
        "multiplicity": {
            "benchmark_family": "all_preregistered_suite_cases",
            "post_hoc_strategy_promotion_allowed": False,
            "new_hypotheses_require_new_plan_version": True,
        },
        "decision_rules": [
            "no model is promoted from in-sample performance",
            "no crowd family is selected automatically by the diagnostic",
            "portfolio optimization is evaluated separately from predictive probability",
            "negative or null results are valid outcomes",
            "real-money eligibility remains blocked until prospective Shadow evidence exists",
        ],
    }


def _canonical_json(payload: object) -> str:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def research_plan_v1_json() -> str:
    return _canonical_json(research_plan_v1_manifest())


def research_plan_v1_fingerprint() -> str:
    return hashlib.sha256(research_plan_v1_json().encode("utf-8")).hexdigest()
