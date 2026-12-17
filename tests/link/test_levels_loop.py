"""How much a yes each change of the loop's settings takes."""

import pytest

from lamplighter.core.link import Difference, level_of
from lamplighter.core.link.levels_loop import LOOP_LEVELS
from lamplighter.ports.json_value import JsonValue

ROW = LOOP_LEVELS["improvement.set"]


@pytest.mark.parametrize(
    ("field", "before", "after"),
    [
        ("wait", False, True),
        ("month_dollars", 40, 41),
        ("machine_hours", 10, 20),
        ("machine_hours", 10, None),
        ("month_dollars", 40, 40.5),
        ("only_idle_on_power", True, False),
    ],
)
def test_a_change_that_lets_the_loop_do_more_alone_is_strong(
    field: str, before: JsonValue, after: JsonValue
) -> None:
    assert level_of(ROW, (Difference(field, before, after),), {}).level == "strong"


@pytest.mark.parametrize(
    ("field", "before", "after"),
    [
        ("wait", True, False),
        ("month_dollars", 40, 39),
        ("machine_hours", 10, 9),
        ("machine_hours", None, 10),
        ("only_idle_on_power", False, True),
    ],
)
def test_a_change_that_takes_power_away_is_done_at_once(
    field: str, before: JsonValue, after: JsonValue
) -> None:
    assert level_of(ROW, (Difference(field, before, after),), {}).level == "none"


def test_a_field_with_no_rule_is_strong() -> None:
    assert level_of(ROW, (Difference("made_up", 1, 2),), {}).level == "strong"
