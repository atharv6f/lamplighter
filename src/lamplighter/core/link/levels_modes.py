"""The level row of `session.set_mode`: how much a yes a change of mode takes.

A move to a tighter mode, or to the same one, takes power away and is
done at once. A looser move asks for a press, so it is never an
accident. A move to auto in a session that has read outside text gives
the owner's rules back to text nobody wrote here, and asks for the
stronger confirmation.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.core.mode_in_force import as_mode, looser
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel


def mode_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class one session's change of mode, given whether it read outside text.

    A value that is no mode is strong, as a field with no rule is: the
    handler gives only modes, and a slip must not make a change a press.
    """
    before, after = as_mode(difference.before), as_mode(difference.after)
    if before is None or after is None:
        return "strong"
    if not looser(after, before):
        return "none"
    if after == "auto" and facts.get("read_outside") is not False:
        return "strong"
    return "press"


MODE_LEVELS: Mapping[str, LevelRow] = {"session.set_mode": {"mode": mode_level}}
