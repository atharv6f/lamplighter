"""The level row of `usage.set_caps`: a cap or limit raised is strong, lowered a press.

A higher cap or limit lets Lamplighter spend or do more, which adds power.
A lower one takes power away, and is still a press, never done at once.
The limits of a run are part of the version in use, so the act puts your
draft in use, and any other change it holds is classed as every act on
your draft classes it.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, FieldRule, LevelRow
from lamplighter.core.link.levels_draft import DRAFT_ROW, RUN, run_limits_raised
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# The day's caps, as a difference names them: dollars in millionths of a
# dollar, and runs.
DAY_COST = "day_cost"
DAY_RUNS = "day_runs"


def cap_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of one of the day's caps: strong when it rises."""
    del facts
    before, after = difference.before, difference.after
    if not isinstance(before, int) or not isinstance(after, int) or after > before:
        return "strong"
    return "press"


def limits_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the limits of a run: strong when one rises."""
    del facts
    if run_limits_raised(difference.before, difference.after):
        return "strong"
    return "press"


_USAGE_ROW: Mapping[str, FieldRule] = {
    **DRAFT_ROW,
    RUN: limits_level,
    DAY_COST: cap_level,
    DAY_RUNS: cap_level,
}

USAGE_LEVELS: Mapping[str, LevelRow] = {"usage.set_caps": _USAGE_ROW}
