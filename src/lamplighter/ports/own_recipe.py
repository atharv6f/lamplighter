"""The undo recipe of a change to a skill or a job: what it was, and what it became.

It has the form of a connector's undo, one call of a tool of a server, so the undo
carries it out as it does any other. No connector can take the server's name: a
connector's has no underscore.
"""

from dataclasses import dataclass
from typing import Literal, cast

from lamplighter.ports.json_value import JsonObject

OWN_SERVER = "own_things"
_TOOLS = {"skill": "put_skill_back", "job": "put_job_back"}


@dataclass(frozen=True, slots=True)
class OwnChange:
    """A change of a skill or a job, by its name or its id.

    `after` is the mark of what the change made it. `before` is what it was, or None
    for a skill the change made: the id of the config that holds the skill's text, or
    the job's fields.
    """

    kind: Literal["skill", "job"]
    id: str
    before: str | JsonObject | None
    after: str


def undo_of(change: OwnChange) -> JsonObject:
    """Give the recipe that takes the change back."""
    return {
        "kind": "compensate",
        "v": 1,
        "server": OWN_SERVER,
        "tool": _TOOLS[change.kind],
        "arguments": {
            "id": change.id,
            "before": change.before,
            "after": change.after,
        },
    }


def own_change_of(recipe: JsonObject) -> OwnChange | None:
    """Give the change a recipe takes back, or None for any other recipe."""
    if recipe.get("server") != OWN_SERVER:
        return None
    kinds = [kind for kind, tool in _TOOLS.items() if tool == recipe.get("tool")]
    given = recipe.get("arguments")
    if recipe.get("kind") != "compensate" or not kinds or not isinstance(given, dict):
        raise ValueError("not a recipe of a skill or a job")
    return OwnChange(
        cast(Literal["skill", "job"], kinds[0]),
        cast(str, given["id"]),
        cast(str | JsonObject | None, given["before"]),
        cast(str, given["after"]),
    )
