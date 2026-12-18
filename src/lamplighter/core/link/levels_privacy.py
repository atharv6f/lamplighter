"""The level row of `privacy.set_keep_here`: switching off is strong, on a press.

Switching the hold off lets every held piece of work go on at once, and
lets work leave this Mac again with nobody watching, so it takes the
stronger confirmation. Switching it on takes power away, and is a press.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# The switch, as a difference names it.
KEEP_HERE = "keep_here"


def keep_here_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the switch: strong when it goes off."""
    del facts
    return "press" if difference.after is True else "strong"


PRIVACY_LEVELS: Mapping[str, LevelRow] = {
    "privacy.set_keep_here": {KEEP_HERE: keep_here_level}
}
