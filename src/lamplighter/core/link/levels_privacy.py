"""The level row of `privacy.set_keep_here`: off is a press on a challenge.

Switching the hold off lets every held piece of work go on at once, and
lets work leave this Mac again, so it is a press on a challenge that lists that
work. Switching it on is a press too.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# The switch, as a difference names it.
KEEP_HERE = "keep_here"


def keep_here_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the switch: a press, either way."""
    del difference, facts
    return "press"


PRIVACY_LEVELS: Mapping[str, LevelRow] = {
    "privacy.set_keep_here": {KEEP_HERE: keep_here_level}
}
