from lotolab.evaluation.promotion import (
    is_review_checkpoint,
    next_review_checkpoint,
)


def test_pre_registered_review_checkpoints() -> None:
    assert is_review_checkpoint(99) is False
    assert is_review_checkpoint(100) is True
    assert is_review_checkpoint(101) is False
    assert is_review_checkpoint(150) is True
    assert is_review_checkpoint(199) is False
    assert is_review_checkpoint(200) is True
    assert is_review_checkpoint(201) is False
    assert is_review_checkpoint(250) is True
    assert is_review_checkpoint(300) is True


def test_next_checkpoint_never_peeks_every_contest() -> None:
    assert next_review_checkpoint(0) == 100
    assert next_review_checkpoint(99) == 100
    assert next_review_checkpoint(100) == 150
    assert next_review_checkpoint(101) == 150
    assert next_review_checkpoint(149) == 150
    assert next_review_checkpoint(150) == 200
    assert next_review_checkpoint(200) == 250
    assert next_review_checkpoint(201) == 250
    assert next_review_checkpoint(249) == 250
    assert next_review_checkpoint(250) == 300
