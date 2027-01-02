"""The level rows of `job.save` and `job.put_back`: how much a yes to a job takes.

A job runs later with nobody watching, so setting one up or changing it takes
a press on a card that shows it. What lets a job do more by itself takes the
stronger confirmation: a place more that it sends to, a tool more that it may
use, or a looser mode. Every field a draft can change is named here, so none falls
to the rule for an unnamed field by accident.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.core.mode_in_force import as_mode, looser
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# The fields whose every change is a press. `job` is a new job as a whole.
PRESS_FIELDS = (
    "job",
    "brief",
    "times",
    "days",
    "every_minutes",
    "once",
    "zone",
    "reply_place",
    "read_outside",
    "catch_up_hours",
    "wait_hours",
    "enabled",
    "check",
    "first_look",
    "repo",
    "base",
    "skill",
    "starts",
    "until.date",
    "until.words",
    "paused_until",
    "ended_at",
    "keeps",
    "layout",
    "name",
    "model",
    "telling",
)
LIMIT_FIELDS = ("limits.steps", "limits.seconds", "limits.cost")


def press_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change that you read on the card and press: a press, either way."""
    del difference, facts
    return "press"


def tools_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the tools it may use: only fewer is a press."""
    del facts
    return _fewer(difference)


def mode_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the job's mode: tighter is a press, looser is strong."""
    del facts
    before, after = as_mode(difference.before), as_mode(difference.after)
    if before is None or after is None or looser(after, before):
        return "strong"
    return "press"


def sends_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the places it sends to by itself: only fewer is a press."""
    del facts
    return _fewer(difference)


def _fewer(difference: Difference) -> ConfirmLevel:
    before, after = difference.before or [], difference.after or []
    if not isinstance(before, list) or not isinstance(after, list):
        return "strong"
    return "press" if all(each in before for each in after) else "strong"


# Every field a draft can change is in one of these, and so is every one that
# putting a job back can.
_ROW: LevelRow = {
    **dict.fromkeys((*PRESS_FIELDS, *LIMIT_FIELDS), press_level),
    "mode": mode_level,
    "sends": sends_level,
    "connector_tools": tools_level,
}

JOB_EDIT_LEVELS: Mapping[str, LevelRow] = {
    "job.save": _ROW,
    "job.put_back": _ROW,
    # Turned back on, a job does again what it did: `enabled` is the change, and
    # `sends` stands beside it for one that sends by itself.
    "job.resume": {"enabled": press_level, "sends": sends_level},
}
