"""The undo recipe of a change to a check: what it was, and what it became.

It has the form of a connector's undo, one call of a tool of a server, so the
undo carries it out as it does any other. No connector can take the server's
name: a connector's has no underscore.
"""

from dataclasses import dataclass
from typing import cast

from lamplighter.ports.job_fields import job_from_json, job_hash, job_json
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.scheduled_job import ScheduledJob

CHECKS_SERVER = "lamplighter_checks"
_PUT_BACK = "put_back"


@dataclass(frozen=True, slots=True)
class CheckChanged:
    """A check as it was before a change, and the hash of what the change made it."""

    before: ScheduledJob
    after_hash: str


def put_check_back(before: ScheduledJob, after: ScheduledJob) -> JsonObject:
    """Give the recipe that takes a change of a check back."""
    return {
        "kind": "compensate",
        "v": 1,
        "server": CHECKS_SERVER,
        "tool": _PUT_BACK,
        "arguments": {
            "before": job_json(before),
            "after": job_hash(job_json(after)),
        },
    }


def check_changed_in(recipe: JsonObject) -> CheckChanged | None:
    """Give the change a recipe takes back, or None for any other recipe."""
    if recipe.get("server") != CHECKS_SERVER:
        return None
    given = recipe.get("arguments")
    if recipe.get("kind") != "compensate" or recipe.get("tool") != _PUT_BACK:
        raise ValueError("not a recipe of a check")
    if not isinstance(given, dict) or not {"before", "after"} <= set(given):
        raise ValueError("a check's recipe names no check")
    before = job_from_json(cast(str, given["before"]))
    return CheckChanged(before, cast(str, given["after"]))
