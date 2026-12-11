from lotolab.backtest.walk_forward import walk_forward
from lotolab.models.base import Prediction
from lotolab.models.baselines import FrequencyRankModel, UniformRandomModel


class SpyModel:
    model_id = "spy"
    model_version = "1"

    def __init__(self) -> None:
        self.history_sizes = []

    def predict(self, history, *, seed=None):
        self.history_sizes.append(len(history))
        return Prediction(
            model_id=self.model_id,
            model_version=self.model_version,
            numbers=tuple(range(1, 16)),
        )


def synthetic_draw(i: int) -> tuple[int, ...]:
    return tuple(sorted((((i * 3 + j) % 25) + 1) for j in range(15)))


def test_walk_forward_never_includes_target_in_history() -> None:
    draws = [synthetic_draw(i) for i in range(70)]
    model = SpyModel()
    report = walk_forward(draws, model, min_train_size=50)
    assert report.observations == 20
    assert model.history_sizes == list(range(50, 70))
    assert report.expected_mean_hits == 9.0


def test_uniform_random_is_reproducible() -> None:
    model = UniformRandomModel()
    p1 = model.predict([], seed=123)
    p2 = model.predict([], seed=123)
    assert p1.numbers == p2.numbers


def test_frequency_model_returns_fifteen_numbers() -> None:
    draws = [synthetic_draw(i) for i in range(60)]
    prediction = FrequencyRankModel(window=20).predict(draws)
    assert len(prediction.numbers) == 15
    assert tuple(sorted(prediction.numbers)) == prediction.numbers
