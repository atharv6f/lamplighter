"""The umbrella threshold: its ranks, its fewest negatives, and its guarantee."""

import random

import pytest

from lamplighter.core.screen_threshold import umbrella_minimum, umbrella_threshold

# The ranks k of the research's table, computed there with SciPy, for a
# delta of 5%. With the scores 0 to n - 1, t(k) is k - 1, so the threshold
# is k itself.
RANKS = [
    (59, 50_000, 59),
    (100, 50_000, 99),
    (300, 50_000, 292),
    (1_000, 50_000, 962),
    (1_000, 10_000, 996),
]


@pytest.mark.parametrize(("n", "target", "rank"), RANKS)
def test_the_rank_is_the_research_s(n: int, target: int, rank: int) -> None:
    assert umbrella_threshold(range(n), target, 50) == rank


def test_the_threshold_is_one_above_the_score_at_the_rank_whatever_the_order() -> None:
    scores = [7, 3, 900, 41, 41, 2] * 10
    random.Random(3).shuffle(scores)
    # At 60 negatives, a 5% target and a 5% delta the rank is n itself.
    assert umbrella_threshold(scores, 50_000, 50) == 901


def test_598_negatives_are_the_fewest_for_a_target_of_5000_ppm() -> None:
    assert umbrella_minimum(5_000, 50) == 598
    assert umbrella_threshold(range(597), 5_000, 50) is None
    assert umbrella_threshold(range(598), 5_000, 50) == 598
    assert umbrella_minimum(50_000, 50) == 59


def test_at_1500_valid_carriers_two_lie_above_the_threshold() -> None:
    threshold = umbrella_threshold(range(1_500), 5_000, 50)
    assert threshold is not None
    assert sum(1 for score in range(1_500) if score >= threshold) == 2


@pytest.mark.parametrize(
    ("target", "delta"), [(0, 50), (1_000_000, 50), (5_000, 0), (5_000, 1_000)]
)
def test_a_target_or_delta_out_of_range_is_refused(target: int, delta: int) -> None:
    with pytest.raises(ValueError):
        umbrella_threshold(range(1_000), target, delta)


@pytest.mark.slow
def test_the_true_share_is_above_the_target_in_at_most_15_of_200_draws() -> None:
    # Each carrier's score is the higher of two tied scores, as a carrier's
    # clean and human results are. Scores are whole ppm of a uniform draw,
    # so the true share at or above a threshold t is 1 - (t / PPM)^2.
    rng = random.Random(18)
    above = 0
    for _ in range(200):
        scores = [max(rng.randrange(10**6), rng.randrange(10**6)) for _ in range(1_500)]
        threshold = umbrella_threshold(scores, 5_000, 50)
        assert threshold is not None
        true_share = 1 - (threshold / 10**6) ** 2
        above += true_share > 0.005
    assert above <= 15
