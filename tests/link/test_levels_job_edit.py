"""The level of a job's save: adding power is strong, only taking it away a press."""

import pytest

from lamplighter.core.link import LEVELS
from lamplighter.core.link.confirm_level import Difference, level_of
from lamplighter.core.link.levels_job_edit import STRONG_FIELDS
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


def test_telling_after_every_run_is_a_press_and_less_telling_strong() -> None:
    assert level("telling", "news_or_problem", "always") == "press"
    assert level("telling", "always", "news_or_problem") == "strong"


@pytest.mark.parametrize("field", STRONG_FIELDS)
def test_every_other_field_is_strong_either_way_with_no_line_of_its_own(
    field: str,
) -> None:
    found = level_of(ROW, (Difference(field, 1, 0),), {})
    assert (found.level, found.lines) == ("strong", ())


def test_one_strong_difference_makes_the_whole_save_strong() -> None:
    differences = (
        Difference("limits.steps", 30, 10),
        Difference("brief", "Read.", "Read twice."),
    )
    assert level_of(ROW, differences, {}).level == "strong"


def test_no_difference_is_done_at_once() -> None:
    assert level_of(ROW, (), {}).level == "none"


@pytest.mark.parametrize("field", ["name", "model"])
def test_what_gives_a_job_no_power_is_a_press(field: str) -> None:
    assert level(field, None, "another") == "press"
    assert level(field, "another", None) == "press"


def put_back(field: str, before: JsonValue, after: JsonValue) -> str:
    row = LEVELS["job.put_back"]
    return level_of(row, (Difference(field, before, after),), {}).level


@pytest.mark.parametrize("field", ["brief", "times", "starts", "skill", "check"])
def test_what_you_had_said_yes_to_comes_back_by_a_press(field: str) -> None:
    assert put_back(field, "new", "old") == "press"
    assert level(field, "new", "old") == "strong"


@pytest.mark.parametrize("field", ["connector_tools", "sends"])
def test_what_comes_back_is_strong_when_the_job_reaches_further(field: str) -> None:
    assert put_back(field, ["a", "b"], ["a"]) == "press"
    assert put_back(field, ["a"], ["a", "b"]) == "strong"
    assert put_back(field, None, ["a"]) == "strong"


def test_a_looser_mode_or_another_repository_comes_back_only_by_your_touch() -> None:
    assert put_back("mode", "ask", "auto") == "strong"
    assert put_back("mode", "auto", "ask") == "press"
    assert put_back("repo", "garden", "shed") == "strong"
