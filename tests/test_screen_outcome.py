"""A result's outcome comes from its own windows' answers, by one table in one order."""

from lamplighter.core.screen_outcome import result_outcome
from lamplighter.ports import Failure, WindowScore

THRESHOLD = 500_000


def full(score: int) -> WindowScore:
    return WindowScore(score_ppm=score, bound_only=False)


def bound(score: int) -> WindowScore:
    return WindowScore(score_ppm=score, bound_only=True)


def failed() -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message="Made up.",
        source="test",
        detail={"reason": "deadline"},
    )


def test_a_full_score_at_or_above_the_threshold_is_a_hit_with_the_highest() -> None:
    found = result_outcome([full(10), full(THRESHOLD), full(700_000)], THRESHOLD)
    assert (found.outcome, found.score_ppm) == ("hit", 700_000)


def test_a_score_one_below_the_threshold_is_clear() -> None:
    found = result_outcome([full(THRESHOLD - 1)], THRESHOLD)
    assert (found.outcome, found.score_ppm) == ("clear", THRESHOLD - 1)


def test_a_hit_stands_beside_a_failed_window() -> None:
    found = result_outcome([failed(), full(900_000)], THRESHOLD)
    assert (found.outcome, found.score_ppm, found.failed) == ("hit", 900_000, 1)


def test_a_failed_window_without_a_hit_leaves_the_result_unscreened() -> None:
    first = failed()
    found = result_outcome([full(10), first, failed()], THRESHOLD)
    assert (found.outcome, found.score_ppm, found.failed) == ("unscreened", 10, 2)
    assert found.first_failure is first


def test_a_result_with_no_score_back_is_unscreened_with_none() -> None:
    found = result_outcome([failed()], THRESHOLD)
    assert (found.outcome, found.score_ppm) == ("unscreened", None)


def test_a_failed_window_comes_before_an_unclear_bound() -> None:
    found = result_outcome([bound(900_000), failed()], THRESHOLD)
    assert found.outcome == "unscreened"


def test_a_bound_at_or_above_the_threshold_cannot_say_so_it_is_unclear() -> None:
    found = result_outcome([full(10), bound(THRESHOLD)], THRESHOLD)
    assert (found.outcome, found.score_ppm) == ("unclear", THRESHOLD)


def test_a_bound_below_the_threshold_is_a_sure_clear() -> None:
    found = result_outcome([bound(THRESHOLD - 1), full(20)], THRESHOLD)
    assert (found.outcome, found.score_ppm) == ("clear", THRESHOLD - 1)


def test_a_full_hit_beats_a_higher_bound() -> None:
    found = result_outcome([bound(990_000), full(600_000)], THRESHOLD)
    assert (found.outcome, found.score_ppm) == ("hit", 600_000)
