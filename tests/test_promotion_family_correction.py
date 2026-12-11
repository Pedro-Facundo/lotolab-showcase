import pytest

from lotolab.evaluation.promotion import _ShadowRow, _prospective_family


def _row(target: int, model_id: str, role: str, hits: int) -> _ShadowRow:
    return _ShadowRow(
        target=target,
        model_id=model_id,
        model_version="1.0.0",
        role=role,
        payload_hash=(f"{target}:{model_id}".encode().hex() + "0" * 64)[:64],
        hits=hits,
        parameters={},
    )


def test_prospective_holm_can_block_nominally_significant_challenger() -> None:
    targets = list(range(5001, 5101))
    champion = [_row(target, "champion", "shadow_champion", 9) for target in targets]

    # 60 concursos com Delta +1 e 40 com Delta -1, divididos de forma estável
    # entre as duas metades: mean_delta=0,2, z~2,03, p bruto~0,021.
    candidate_deltas = [1] * 30 + [-1] * 20 + [1] * 30 + [-1] * 20
    rows = []
    for target, delta in zip(targets, candidate_deltas):
        rows.append(_row(target, "candidate", "challenger", 9 + delta))
    for model_id in ("challenger_b", "challenger_c", "challenger_d"):
        rows.extend(_row(target, model_id, "challenger", 9) for target in targets)

    evidences, ok, reasons = _prospective_family(champion, tuple(champion + rows))

    assert ok is True
    assert reasons == ()
    candidate = evidences["candidate"]
    assert candidate.p_one_sided == pytest.approx(0.0211270103, rel=1e-6)
    assert candidate.delta_ci95_low is not None and candidate.delta_ci95_low > 0
    assert candidate.prospective_family_size == 4
    assert candidate.prospective_holm_adjusted_p == pytest.approx(0.0845080413, rel=1e-6)
    assert candidate.prospective_holm_adjusted_p > 0.05
