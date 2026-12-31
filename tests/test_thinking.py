"""What each of your words for thinking is sent as, for the steps a model has."""

import dataclasses

import pytest

from lamplighter.core.thinking import (
    effort_for,
    least_effort,
    thinking_used,
    thinking_words,
)
from lamplighter.ports import Effort, ModelProfile
from lamplighter.ports.owner_records import THINKING_VALUES, Thinking
from tests.model_samples import PROFILE


def model(
    *efforts: Effort, usual: Effort | None = None, here: bool = False
) -> ModelProfile:
    return dataclasses.replace(
        PROFILE, efforts=efforts, usual_effort=usual, stays_on_mac=here
    )


FIVE = model("low", "medium", "high", "xhigh", "max", usual="medium")
HERE = model("none", "low", "high", "xhigh", usual="high", here=True)
TOP = model("low", "high", usual="high")
SWITCH = model("none", "high", usual="high")
# Its server lists the steps and not which one is its own.
UNSAID = model("none", "low", "medium", "high")
FIXED = model()


@pytest.mark.parametrize(
    ("profile", "sent"),
    [
        (FIVE, {"quick": "low", "normal": None, "deep": "high", "max": "max"}),
        (HERE, {"quick": "low", "normal": None, "deep": "xhigh"}),
        (TOP, {"quick": "low", "normal": None}),
        (SWITCH, {"quick": "none", "normal": None}),
        (UNSAID, {"quick": "low", "normal": None, "max": "high"}),
        (FIXED, {}),
    ],
)
def test_a_model_has_the_words_its_own_steps_leave_room_for(
    profile: ModelProfile, sent: dict[Thinking, Effort | None]
) -> None:
    assert thinking_words(profile) == tuple(sent)
    assert {word: effort_for(profile, word) for word in sent} == sent


@pytest.mark.parametrize(
    ("profile", "wanted", "used"),
    [
        (HERE, "max", "deep"),
        (TOP, "max", "normal"),
        (TOP, "deep", "normal"),
        (UNSAID, "deep", "normal"),
        (model("low", "high", usual="low"), "quick", "normal"),
    ],
)
def test_a_word_a_model_lacks_goes_to_the_nearest_it_has(
    profile: ModelProfile, wanted: Thinking, used: Thinking
) -> None:
    assert thinking_used(profile, wanted) == used
    assert effort_for(profile, wanted) == effort_for(profile, used)


@pytest.mark.parametrize("wanted", THINKING_VALUES)
def test_a_model_with_no_steps_is_told_nothing_whatever_you_want(
    wanted: Thinking,
) -> None:
    assert thinking_used(FIXED, wanted) is None
    assert effort_for(FIXED, wanted) is None


def test_the_least_is_the_first_step_and_none_on_this_mac_when_none_are_known() -> None:
    assert least_effort(FIVE) == "low"
    assert least_effort(HERE) == "none"
    assert least_effort(FIXED) is None
    assert least_effort(model(here=True)) == "none"
