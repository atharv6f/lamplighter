"""The level row of `settings.set`: how much a yes a change of your settings takes.

A looser default mode gives every new chat more than before, which adds
power, so it asks for the stronger confirmation. So does asking you to authenticate
less often. Every other change of a
setting, either way, is a press, and a press here is the request itself:
it is done at once, with no challenge. Only three acts send a press
challenge, and this is none of them.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.core.mode_in_force import as_mode, looser
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel


def default_mode_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the default mode: a looser one is strong, any other done.

    A value that is no mode is strong, as a field with no rule is.
    """
    del facts
    before, after = as_mode(difference.before), as_mode(difference.after)
    if before is None or after is None or looser(after, before):
        return "strong"
    return "none"


def authentication_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class when a yes takes your touch: less often is strong, more often is done."""
    del facts
    order = ("never", "sensitive", "all")
    before, after = str(difference.before), str(difference.after)
    return "strong" if order.index(after) < order.index(before) else "none"


def press(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of a setting that adds no power: done at once, either way."""
    del difference, facts
    return "none"


SETTINGS_LEVELS: Mapping[str, LevelRow] = {
    "settings.set": {
        "default_mode": default_mode_level,
        "default_thinking": press,
        "default_answers": press,
        "zone": press,
        "notices_to_phone": press,
        "trace_port": press,
        "day_follows_zone": press,
        "stay_awake": press,
        "tell_questions": press,
        "tell_job_trouble": press,
        "tell_job_news": press,
        "tell_long_answers": press,
        "authentication": authentication_level,
    }
}
