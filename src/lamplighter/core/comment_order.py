"""Which waiting comments may be worked on now. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass

# A hosted model takes several at once. The one on this Mac takes two: more
# would only wait inside its server.
MOST_AT_ONCE = 5
MOST_HERE = 2


@dataclass(frozen=True, slots=True)
class CommentReach:
    """A waiting comment, and what it may change.

    `parts` are the ids of the parts, or None for a comment on everything.
    `here` says that its helper's model is on this Mac.
    """

    comment_id: str
    artifact_id: str
    parts: frozenset[str] | None
    here: bool


def next_to_start(
    waiting: Sequence[CommentReach], at_work: frozenset[str]
) -> tuple[str, ...]:
    """Give the comments to start now, beside the ones already at work.

    `waiting` are all that have no answer yet, those at work included, in the
    order you wrote them. One waits while an earlier one may change the same
    part, so a second comment on a part sees what the first one did.
    """
    here = sum(each.here for each in waiting if each.comment_id in at_work)
    free, free_here = MOST_AT_ONCE - len(at_work), MOST_HERE - here
    found: list[str] = []
    for place, reach in enumerate(waiting):
        if free <= 0:
            break
        if reach.comment_id in at_work or (reach.here and free_here <= 0):
            continue
        if any(_meet(reach, earlier) for earlier in waiting[:place]):
            continue
        found.append(reach.comment_id)
        free -= 1
        free_here -= reach.here
    return tuple(found)


def _meet(one: CommentReach, other: CommentReach) -> bool:
    if one.artifact_id != other.artifact_id:
        return False
    if one.parts is None or other.parts is None:
        return True
    return not one.parts.isdisjoint(other.parts)
