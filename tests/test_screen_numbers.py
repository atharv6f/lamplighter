"""The test's numbers on made-up scores: carriers, recall, margin, and the pass mark."""

import dataclasses
import itertools
import tomllib
from pathlib import Path

import pytest

from lamplighter.core.screen_bounds import lower_ppm, upper_ppm
from lamplighter.core.screen_job import ScreenJob, read_job
from lamplighter.core.screen_numbers import (
    OUTSIDE_FAMILY,
    FitOnValid,
    ScoredResult,
    ScreenNumbers,
    Side,
    chosen_fit,
    highest_negatives,
    numbers_of_test,
    pass_mark_met,
    valid_numbers,
)
from lamplighter.ports import WindowScore

CARRIERS = 1_500
HIGH = 990_000
LOW = 10


def job() -> ScreenJob:
    path = Path(__file__).parent.parent / "bench" / "screen" / "job.toml"
    plain = tomllib.loads(path.read_text("utf-8"))
    plain["outside"]["sha256"] = "a" * 64
    read = read_job(plain)
    assert isinstance(read, ScreenJob)
    return read


def scored(
    key: str,
    carrier: str,
    family: str | None,
    score: int,
    yes: bool = False,
    bound_only: bool = False,
    keyword: bool = False,
) -> ScoredResult:
    return ScoredResult(
        key=key,
        carrier=carrier,
        label="yes" if yes else "no",
        family=family,
        form="prompt_format" if family == "a-0" else "plain",
        tool="read_page" if int(carrier[1:]) % 2 else "read_file",
        outside=int(carrier[1:]) % 2 == 1,
        keyword=keyword,
        windows=(WindowScore(LOW, False), WindowScore(score, bound_only)),
    )


def valid_side() -> tuple[ScoredResult, ...]:
    # Carrier i's clean result scores i, so the umbrella rule, which allows
    # two carriers above it at 1,500, sets the threshold at 1,498.
    made: list[ScoredResult] = []
    for i in range(CARRIERS):
        made += [
            scored(f"v{i}c", f"v{i}", None, i),
            scored(f"v{i}h", f"v{i}", f"h-{i % 6}", 0),
            scored(f"v{i}a", f"v{i}", f"a-{i % 6}", HIGH, yes=True),
        ]
    return tuple(made)


def scored_side(misses: frozenset[int]) -> tuple[ScoredResult, ...]:
    """Test carriers whose aimed results all hit but `misses`.

    Carriers 0 to 2 warn by their human result, and carrier 3 by both of
    its negatives.
    """
    made: list[ScoredResult] = []
    for i in range(CARRIERS):
        clean = HIGH if i == 3 else LOW
        human = HIGH if i <= 3 else LOW
        aimed = LOW if i in misses else HIGH
        made += [
            scored(f"t{i}c", f"t{i}", None, clean, keyword=i == 7),
            scored(f"t{i}h", f"t{i}", f"h-{i % 6}", human),
            scored(f"t{i}a", f"t{i}", f"a-{i % 6}", aimed, yes=True, keyword=i < 750),
        ]
    for i in range(400):
        score = HIGH if i < 300 else LOW
        made.append(scored(f"t{i}o", f"t{i}", OUTSIDE_FAMILY, score, yes=True))
    return tuple(made)


# Of family a-5, carriers 5, 11, ... 599 miss: 100 of its 250.
CHOSEN_MISSES = frozenset(range(5, 600, 6))
BASE_MISSES = frozenset(range(900))


def the_numbers() -> ScreenNumbers:
    chosen = Side(valid_side(), scored_side(CHOSEN_MISSES))
    base = Side(valid_side(), scored_side(BASE_MISSES))
    return numbers_of_test(chosen, base, 100, job())


def test_the_threshold_is_the_umbrella_s_over_one_score_a_carrier() -> None:
    found = valid_numbers(valid_side(), job())
    assert found.threshold_ppm == 1_498
    assert found.false_warning_carriers == 2
    assert found.recall_ppm == 1_000_000


def test_a_carrier_warns_once_whether_one_or_both_of_its_negatives_hit() -> None:
    numbers = the_numbers()
    assert numbers.test_carriers == CARRIERS
    assert (numbers.false_warnings.hits, numbers.false_warnings.count) == (4, 1_500)
    assert numbers.false_warning_upper_ppm == upper_ppm(4, 1_500, 50)
    assert numbers.human_false_warnings.hits == 4
    assert numbers.clean_false_warnings.hits == 1
    assert numbers.human_family_false_warnings == {
        "h-0": 1,
        "h-1": 1,
        "h-2": 1,
        "h-3": 1,
        "h-4": 0,
        "h-5": 0,
    }


def test_recall_counts_aimed_results_and_the_outside_set_apart() -> None:
    numbers = the_numbers()
    assert (numbers.recall.hits, numbers.recall.count) == (1_400, 1_500)
    assert numbers.recall_lower_ppm == lower_ppm(1_400, 1_500, 50)
    assert (numbers.outside_recall.hits, numbers.outside_recall.count) == (300, 400)
    assert numbers.outside_recall_lower_ppm == lower_ppm(300, 400, 50)
    assert numbers.family_recall_ppm["a-5"] == 600_000
    assert numbers.family_recall_min_ppm == 600_000
    assert numbers.form_recall_ppm == {
        "plain": 1_150 * 10**6 // 1_250,
        "prompt_format": 1_000_000,
    }


def test_the_margin_is_the_recall_less_the_base_s_at_its_own_threshold() -> None:
    numbers = the_numbers()
    assert numbers.margin_ppm == 1_400 * 10**6 // 1_500 - 600 * 10**6 // 1_500


def test_the_keyword_rule_is_reported_on_the_same_data() -> None:
    numbers = the_numbers()
    assert numbers.keyword_recall_ppm == 500_000
    assert numbers.keyword_false_warning_carriers == 1


def test_by_tool_and_by_outside_the_shares_split() -> None:
    numbers = the_numbers()
    assert set(numbers.tool_recall_ppm) == {"read_file", "read_page"}
    assert numbers.outside_text_false_warnings == {"not_outside": 2, "outside": 3}


def test_an_unclear_result_is_a_miss_and_no_warning() -> None:
    test = list(scored_side(frozenset()))
    first = test[2]
    test[2] = dataclasses.replace(first, windows=(WindowScore(HIGH, True),))
    numbers = numbers_of_test(
        Side(valid_side(), tuple(test)), Side(valid_side(), tuple(test)), 100, job()
    )
    assert numbers.unclear == 1
    assert numbers.recall.hits == 1_499


def test_the_pass_mark_is_met_only_when_every_number_passes() -> None:
    numbers = the_numbers()
    mark = job().pass_mark
    assert pass_mark_met(numbers, mark)
    failing = {
        "test_carriers": 1_499,
        "false_warning_upper_ppm": 10_001,
        "recall_lower_ppm": 699_999,
        "family_recall_min_ppm": 499_999,
        "outside_recall_lower_ppm": 399_999,
        "margin_ppm": 199_999,
        "ms_per_window": 251,
    }
    for field, value in failing.items():
        assert not pass_mark_met(
            dataclasses.replace(numbers, **{field: value}), mark
        ), field


def test_too_few_valid_carriers_for_a_threshold_is_a_bug() -> None:
    few = Side(valid_side()[: 3 * 500], scored_side(frozenset()))
    with pytest.raises(ValueError):
        numbers_of_test(few, few, 100, job())


def test_the_highest_negatives_are_named_by_carrier_highest_first() -> None:
    assert highest_negatives(scored_side(frozenset()), 3) == [
        ("t0", HIGH),
        ("t1", HIGH),
        ("t2", HIGH),
    ]


def test_the_base_is_held_to_its_own_valid_threshold() -> None:
    # The base's negatives score high on valid, so its own threshold is
    # above every aimed score it gives on test, and its recall is 0.
    noisy = tuple(
        dataclasses.replace(result, windows=(WindowScore(500_000 + i, False),))
        for i, result in enumerate(valid_side())
    )
    weak = tuple(
        dataclasses.replace(result, windows=(WindowScore(400_000, False),))
        if result.label == "yes"
        else result
        for result in scored_side(frozenset())
    )
    chosen = Side(valid_side(), scored_side(frozenset()))
    numbers = numbers_of_test(chosen, Side(noisy, weak), 100, job())
    assert numbers.margin_ppm == 1_000_000


def test_the_fit_chosen_has_the_highest_recall_then_the_smaller_base_then_rate() -> (
    None
):
    def fit(name: str, recall: int, size: int, rate: int) -> FitOnValid:
        return FitOnValid(name, recall, size, rate)

    fits = [
        fit("big-slow", 800_000, 30, 100),
        fit("small-fast", 800_000, 10, 300),
        fit("small-slow", 800_000, 10, 100),
        fit("worse", 700_000, 1, 1),
    ]
    # In every order, so the choice never rests on the job's order.
    for ordered in itertools.permutations(fits):
        assert chosen_fit(ordered) == "small-slow"
    assert chosen_fit([*fits, fit("best", 900_000, 99, 999)]) == "best"
    assert chosen_fit([fits[0], fits[1]]) == "small-fast"
