"""The level row of `improvement.set`: how much a yes a change of the loop's settings takes.

The test is whether the loop can do more with nobody watching after the
change. Switching the wait on lets a change go in use with no answer
from you, a higher limit lets trials spend or run longer, and switching
"only while idle and on power" off lets a trial run while you work: each
is strong. The other way round takes power away: the request is the
press, and it is done at once.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel


def switched_on_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a switch that lets the loop act alone: on is strong, off is done."""
    del facts
    return "strong" if difference.after is True else "none"


def switched_off_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a switch that holds the loop back: off is strong, on is done."""
    del facts
    return "strong" if difference.after is False else "none"


def limit_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of a limit: lower is done, higher or none at all is strong.

    None is no limit, the highest of all. A value that is not a whole
    number is strong, as a field with no rule is.
    """
    del facts
    before, after = difference.before, difference.after
    if after is None or type(after) is not int:
        return "strong"
    if before is None or (type(before) is int and after < before):
        return "none"
    return "strong"


LOOP_LEVELS: Mapping[str, LevelRow] = {
    "improvement.set": {
        "wait": switched_on_level,
        "month_dollars": limit_level,
        "machine_hours": limit_level,
        "only_idle_on_power": switched_off_level,
    }
}
