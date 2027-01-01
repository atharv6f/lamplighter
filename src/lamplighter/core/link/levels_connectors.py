"""The level rows of the accounts' acts: how strong a yes giving more takes.

What gives every later run a power it did not have, a job's with nobody
watching too, is strong. What takes one away is the press itself, and so is a
name and which account is the main one: neither lets a run into an account it
was not already let into.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# From what gives a run least to what gives it most.
_ANSWERS = ("never", "ask", "allow")
_USES = ("private", "named", "fits")


def _more_of(order: tuple[str, ...], difference: Difference) -> ConfirmLevel:
    before, after = str(difference.before), str(difference.after)
    return "strong" if order.index(after) > order.index(before) else "none"


def answer_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class what a run may do with a tool: more is strong, less is done."""
    del facts
    return _more_of(_ANSWERS, difference)


def use_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class when an account is used: in more chats is strong, in fewer is done."""
    del facts
    return _more_of(_USES, difference)


def no_more_power(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change that lets no run do more: it is done at once."""
    del difference, facts
    return "none"


CONNECTOR_LEVELS: Mapping[str, LevelRow] = {
    "connector.set_answers": {"answer": answer_level},
    "connector.change": {
        "name": no_more_power,
        "main": no_more_power,
        "symbol": no_more_power,
        "colour": no_more_power,
        "use": use_level,
    },
}
