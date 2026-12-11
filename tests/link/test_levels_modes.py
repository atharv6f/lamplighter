"""How much a yes a change of a session's mode takes, by its level row."""

import pytest

from lamplighter.core.link import Difference, level_of
from lamplighter.core.link.levels import LEVELS
from lamplighter.core.link.levels_modes import mode_level
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_records import ConfirmLevel

CLEAN = {"read_outside": False}
OUTSIDE = {"read_outside": True}


@pytest.mark.parametrize(
    ("before", "after", "level"),
    [
        ("auto", "ask", "none"),
        ("auto", "read_only", "none"),
        ("ask", "read_only", "none"),
        ("ask", "ask", "none"),
        ("read_only", "ask", "press"),
        ("read_only", "auto", "press"),
        ("ask", "auto", "press"),
    ],
)
def test_a_tighter_move_is_done_and_a_looser_one_is_a_press(
    before: str, after: str, level: ConfirmLevel
) -> None:
    assert mode_level(Difference("mode", before, after), CLEAN) == level


def test_auto_after_outside_text_is_strong_and_ask_is_still_a_press() -> None:
    assert mode_level(Difference("mode", "ask", "auto"), OUTSIDE) == "strong"
    assert mode_level(Difference("mode", "read_only", "auto"), OUTSIDE) == "strong"
    assert mode_level(Difference("mode", "read_only", "ask"), OUTSIDE) == "press"
    assert mode_level(Difference("mode", "auto", "read_only"), OUTSIDE) == "none"


def test_a_looser_move_with_no_word_on_outside_text_is_strong() -> None:
    assert mode_level(Difference("mode", "ask", "auto"), {}) == "strong"


@pytest.mark.parametrize(
    ("before", "after"), [("ask", "everything"), (None, "ask"), ("auto", 3)]
)
def test_a_value_that_is_no_mode_is_strong(before: JsonValue, after: JsonValue) -> None:
    assert mode_level(Difference("mode", before, after), CLEAN) == "strong"


def test_the_row_is_the_one_the_runner_reads() -> None:
    row = LEVELS["session.set_mode"]
    found = level_of(row, (Difference("mode", "ask", "auto"),), OUTSIDE)
    assert found.level == "strong"
    helpers = (
        Difference("mode", "ask", "read_only"),
        Difference("mode", "ask", "auto"),
    )
    assert level_of(row, helpers, CLEAN).level == "press"
