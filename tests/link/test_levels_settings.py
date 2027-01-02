"""How much a yes each change of your settings takes."""

import pytest

from lamplighter.core.link import Difference, level_of
from lamplighter.core.link.levels_settings import SETTINGS_LEVELS
from lamplighter.ports.json_value import JsonValue

ROW = SETTINGS_LEVELS["settings.set"]


@pytest.mark.parametrize(
    ("before", "after", "level"),
    [
        ("ask", "auto", "strong"),
        ("read_only", "ask", "strong"),
        ("auto", "ask", "none"),
        ("ask", "read_only", "none"),
        ("ask", "ask", "none"),
        ("ask", "everything", "strong"),
    ],
)
def test_only_a_looser_default_mode_is_strong_and_any_other_is_done(
    before: JsonValue, after: JsonValue, level: str
) -> None:
    found = level_of(ROW, (Difference("default_mode", before, after),), {})
    assert found.level == level


@pytest.mark.parametrize(
    ("field", "before", "after"),
    [
        ("zone", None, "Asia/Tokyo"),
        ("zone", "Asia/Tokyo", "Europe/Lisbon"),
        ("notices_to_phone", True, False),
        ("notices_to_phone", False, True),
        ("trace_port", 6006, 7007),
        ("day_follows_zone", False, True),
        ("day_follows_zone", True, False),
        ("stay_awake", False, True),
        ("stay_awake", True, False),
        ("default_thinking", "normal", "max"),
        ("default_answers", "explain", "short"),
    ],
)
def test_every_other_change_is_a_press_done_at_once_either_way(
    field: str, before: JsonValue, after: JsonValue
) -> None:
    # A press here is the request itself: no challenge is sent.
    assert level_of(ROW, (Difference(field, before, after),), {}).level == "none"


def test_a_field_with_no_rule_is_strong() -> None:
    found = level_of(ROW, (Difference("made_up", 1, 2),), {})
    assert found.level == "strong"
