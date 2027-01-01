"""The level of a job's save: strong where it may do more by itself, else a press."""

import pytest

from lamplighter.core.link import LEVELS
from lamplighter.core.link.confirm_level import Difference, level_of
from lamplighter.core.link.levels_job_edit import PRESS_FIELDS
from lamplighter.ports.json_value import JsonValue

ROW = LEVELS["job.save"]


def level(field: str, before: JsonValue, after: JsonValue) -> str:
    return level_of(ROW, (Difference(field, before, after),), {}).level


@pytest.mark.parametrize("field", ["limits.steps", "limits.seconds", "limits.cost"])
def test_any_change_of_a_limit_is_a_press(field: str) -> None:
    assert level(field, 30, 10) == "press"
    assert level(field, 10, 30) == "press"
    assert level(field, None, 10) == "press"
    assert level(field, 10, None) == "press"


def test_a_tighter_mode_is_a_press_and_a_looser_one_strong() -> None:
    assert level("mode", "auto", "ask") == "press"
    assert level("mode", "ask", "read_only") == "press"
    assert level("mode", "ask", "auto") == "strong"
    assert level("mode", "ask", "no mode") == "strong"


def test_only_fewer_places_to_send_to_is_a_press() -> None:
    club: JsonValue = {"tool": "chat__post", "to": "C1", "name": "#club", "most": 1}
    shed: JsonValue = {"tool": "chat__post", "to": "C2", "name": "#shed", "most": 1}
    assert level("sends", [club, shed], [club]) == "press"
    assert level("sends", [club], None) == "press"
    assert level("sends", None, [club]) == "strong"
    assert level("sends", [club], [shed]) == "strong"
    more: JsonValue = {"tool": "chat__post", "to": "C1", "name": "#club", "most": 2}
    assert level("sends", [club], [more]) == "strong"


@pytest.mark.parametrize("field", PRESS_FIELDS)
def test_every_other_field_is_a_press_either_way_with_no_line_of_its_own(
    field: str,
) -> None:
    found = level_of(ROW, (Difference(field, 1, 0),), {})
    assert (found.level, found.lines) == ("press", ())


def test_a_field_the_row_does_not_name_is_strong() -> None:
    assert level("made_up", 1, 0) == "strong"


def test_one_strong_difference_makes_the_whole_save_strong() -> None:
    differences = (
        Difference("brief", "Read.", "Read twice."),
        Difference("mode", "ask", "auto"),
    )
    assert level_of(ROW, differences, {}).level == "strong"


def test_no_difference_is_done_at_once() -> None:
    assert level_of(ROW, (), {}).level == "none"


def put_back(field: str, before: JsonValue, after: JsonValue) -> str:
    row = LEVELS["job.put_back"]
    return level_of(row, (Difference(field, before, after),), {}).level


@pytest.mark.parametrize("field", ["connector_tools", "sends"])
def test_what_comes_back_is_strong_when_the_job_reaches_further(field: str) -> None:
    assert put_back(field, ["a", "b"], ["a"]) == "press"
    assert put_back(field, ["a"], ["a", "b"]) == "strong"
    assert put_back(field, None, ["a"]) == "strong"
    assert level(field, ["a"], ["a", "b"]) == "strong"


def test_a_looser_mode_comes_back_only_by_your_touch() -> None:
    assert put_back("mode", "ask", "auto") == "strong"
    assert put_back("mode", "auto", "ask") == "press"
    assert put_back("repo", "garden", "shed") == "press"


def test_a_job_turned_back_on_is_a_press_unless_it_sends_by_itself() -> None:
    row = LEVELS["job.resume"]
    on = Difference("enabled", False, True)
    assert level_of(row, (on,), {}).level == "press"
    sends = Difference("sends", [], ["chat__post"])
    assert level_of(row, (on, sends), {}).level == "strong"
