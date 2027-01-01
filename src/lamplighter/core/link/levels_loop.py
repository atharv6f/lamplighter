"""The level rows of the loop: how strong a yes its changes and moves take.

The test is whether the loop can do more with nobody watching after the
change. Switching the wait on lets a change go in use with no answer
from you, and a higher limit lets trials spend or run longer: each is
strong. The other way round takes power away: the request is the press,
and it is done at once.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# The version a move is about, as a difference names it.
VERSION = "version"


def switched_on_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a switch that lets the service act alone: on is strong, off is done."""
    del facts
    return "strong" if difference.after is True else "none"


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


def press_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a move you make with a candidate: a press on a challenge that shows it."""
    del difference, facts
    return "press"


LOOP_LEVELS: Mapping[str, LevelRow] = {
    "improvement.set": {
        "wait": switched_on_level,
        "month_dollars": limit_level,
        "machine_hours": limit_level,
    },
    # Each puts another version in use, which going back undoes.
    "candidate.try": {VERSION: press_level},
    "candidate.promote": {VERSION: press_level},
    "improvement.go_back": {VERSION: press_level},
}
