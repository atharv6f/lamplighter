"""The level an act's differences ask for, and the three rules for every row."""

import inspect
from collections.abc import Collection, Mapping

from lamplighter.app.link import built_capabilities
from lamplighter.core.link.confirm_level import (
    Difference,
    LevelRow,
    level_of,
)
from lamplighter.core.link.levels import LEVELS
from lamplighter.ports import owner_records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import CallRow, ConfirmLevel

NO_FACTS: JsonObject = {}


def _raised(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    # Illustration only: a cap that goes up adds power, one that goes down
    # takes it away and is done at once.
    before, after = difference.before, difference.after
    assert isinstance(before, int) and isinstance(after, int)
    return "strong" if after > before else "none"


def _looser(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    # Illustration only: a looser mode is a press challenge, unless the
    # session read outside text.
    if difference.after != "auto":
        return "none"
    return "strong" if facts.get("read_outside") is True else "press"


ROW: LevelRow = {"day_cost": _raised, "mode": _looser}


def test_no_difference_is_done_at_once() -> None:
    found = level_of(ROW, (), NO_FACTS)
    assert (found.level, found.lines) == ("none", ())


def test_the_strongest_difference_decides() -> None:
    lower = Difference("day_cost", 8, 5)
    looser = Difference("mode", "ask", "auto")
    raised = Difference("day_cost", 5, 8)
    assert level_of(ROW, (lower,), NO_FACTS).level == "none"
    assert level_of(ROW, (lower, looser), NO_FACTS).level == "press"
    assert level_of(ROW, (looser, raised, lower), NO_FACTS).level == "strong"


def test_the_facts_the_handler_read_reach_the_rule() -> None:
    looser = Difference("mode", "ask", "auto")
    assert level_of(ROW, (looser,), {"read_outside": True}).level == "strong"


def test_a_field_the_row_does_not_name_is_strong_and_its_line_says_so() -> None:
    found = level_of(ROW, (Difference("telling", "always", "never"),), NO_FACTS)
    assert found.level == "strong"
    assert [line.text for line in found.lines] == ["telling changes."]
    assert {line.source for line in found.lines} == {"harness"}


def test_the_level_is_worked_out_only_from_what_it_is_given() -> None:
    # The function takes the row, the differences and the facts. Reading
    # no file or setting is kept by review: this pins what it is given.
    assert list(inspect.signature(level_of).parameters) == [
        "row",
        "differences",
        "facts",
    ]


def _missing_rows(
    calls: Mapping[str, CallRow],
    built: Collection[str],
    levels: Mapping[str, LevelRow],
) -> list[str]:
    return [
        row.name
        for row in calls.values()
        if row.confirm == "service"
        and row.capability in built
        and row.name not in levels
    ]


def test_every_built_act_whose_level_the_service_decides_has_a_row() -> None:
    assert _missing_rows(owner_records.CALLS, built_capabilities(), LEVELS) == []


def test_the_walk_finds_a_built_act_with_no_row() -> None:
    calls = owner_records.CALLS
    assert calls["session.set_mode"].confirm == "service"
    assert _missing_rows(calls, {"modes"}, LEVELS) == ["session.set_mode"]
    assert _missing_rows(calls, {"modes"}, {"session.set_mode": ROW}) == []
