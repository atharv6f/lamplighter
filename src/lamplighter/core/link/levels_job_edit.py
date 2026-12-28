"""The level row of `job.save`: how much a yes setting up or changing a job takes.

A job runs later with nobody watching, so setting one up, or changing
what it does, when, where its result goes, what it may use or what
judges it, adds standing power and asks for the stronger confirmation.
A change that only takes power away is a press: a tighter mode, telling you
after every run, or fewer places to send to by itself. So is any change of the
job's own limits, since a job has none unless you want one. Every field a draft
can change is named here, so none falls to the rule for an unnamed field by
accident.
"""

from collections.abc import Mapping

from lamplighter.core.link.confirm_level import Difference, LevelRow
from lamplighter.core.mode_in_force import as_mode, looser
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import ConfirmLevel

# The fields whose every change adds power. `job` is a new job as a whole.
STRONG_FIELDS = (
    "job",
    "brief",
    "times",
    "days",
    "every_minutes",
    "once",
    "zone",
    "reply_place",
    "private",
    "read_outside",
    "catch_up_hours",
    "wait_hours",
    "enabled",
    "check",
    "first_look",
    "connector_tools",
    "repo",
    "base",
    "skill",
    "starts",
    "until.date",
    "until.words",
    "model",
    "paused_until",
    "ended_at",
)
# What a job is called gives it no power.
NAME_FIELDS = ("name",)
LIMIT_FIELDS = ("limits.steps", "limits.seconds", "limits.cost")


def strong(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change that adds power, either way: strong."""
    del difference, facts
    return "strong"


def limit_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of a limit, set, moved or taken away: a press."""
    del difference, facts
    return "press"


def name_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the job's name: a press."""
    del difference, facts
    return "press"


def mode_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the job's mode: tighter is a press, looser is strong."""
    del facts
    before, after = as_mode(difference.before), as_mode(difference.after)
    if before is None or after is None or looser(after, before):
        return "strong"
    return "press"


def telling_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of telling: to every run is a press, to fewer is strong.

    Telling you less is watching less, so it adds power.
    """
    del facts
    return "press" if difference.after == "always" else "strong"


def sends_level(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    """Class a change of the places it sends to by itself: only fewer is a press."""
    del facts
    before, after = difference.before or [], difference.after or []
    if not isinstance(before, list) or not isinstance(after, list):
        return "strong"
    return "press" if all(place in before for place in after) else "strong"


JOB_EDIT_LEVELS: Mapping[str, LevelRow] = {
    "job.save": {
        **dict.fromkeys(STRONG_FIELDS, strong),
        **dict.fromkeys(LIMIT_FIELDS, limit_level),
        **dict.fromkeys(NAME_FIELDS, name_level),
        "mode": mode_level,
        "telling": telling_level,
        "sends": sends_level,
    }
}
