"""The level row of `settings.set`: how much a yes a change of your settings takes.

A looser default mode gives every new chat more than before, which adds
power, so it asks for the stronger confirmation. Every other change of a
setting, either way, is a press.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.core.mode_in_force import as_mode, looser
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel


def default_mode_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the default mode: a looser one is strong.

    A value that is no mode is strong, as a field with no rule is.
    """
    del facts
    before, after = as_mode(difference.before), as_mode(difference.after)
    if before is None or after is None or looser(after, before):
        return "strong"
    return "press"


def press(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of a setting that adds no power: a press, either way."""
    del difference, facts
    return "press"


SETTINGS_LEVELS: Mapping[str, LevelRow] = {
    "settings.set": {
        "default_mode": default_mode_level,
        "zone": press,
        "notices_to_phone": press,
        "trace_port": press,
        "day_follows_zone": press,
    }
}
