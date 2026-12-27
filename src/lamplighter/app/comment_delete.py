"""Deleting a comment on an artifact: its helper stops, and both are put aside.

What the comment changed in the artifact stays there. Undo takes that back.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.core import session_brought_back, session_deleted
from lamplighter.ports import (
    ActChange,
    ArtifactComment,
    ChangedBy,
    ChangeWord,
    DeletedThing,
    ThingChange,
    ThingName,
    comment_session_id,
)

# What `DeletedThing.kept` calls the artifact a comment is on.
ON_ARTIFACT = "artifact"


@dataclass(frozen=True)
class CommentHelpers:
    """The hold a delete has on the helpers that answer comments.

    `let_go(comment)` stops the comment's helper, and starts no other for it
    until `take_up(comment)`. So nothing is written to the helper's session
    while it is put aside.
    """

    let_go: Callable[[str], Awaitable[None]]
    take_up: Callable[[str], None]


async def _none_at_work(comment_id: str) -> None:
    del comment_id


def _never_started(comment_id: str) -> None:
    del comment_id


# Where no helper ever runs: in safe mode, and beside a stopped service.
NO_HELPERS = CommentHelpers(_none_at_work, _never_started)


def deleted_comment(comment: ArtifactComment, private: bool, at: str) -> DeletedThing:
    """Give the comment as the list of deleted things shows it.

    `private` says whether its artifact is.
    """
    return DeletedThing(
        name=ThingName("comment", comment.comment_id),
        title=comment.lines[0].text,
        private=private,
        at=at,
        kept={ON_ARTIFACT: comment.artifact_id},
    )


def comment_deleted(thing: DeletedThing, events: int, by: ChangedBy) -> ActChange:
    """Give the change that deletes a comment, whose helper's session has `events`."""
    session_id = comment_session_id(thing.name.id)
    return ActChange(
        set_aside=(thing,),
        service=session_deleted(session_id, events, thing.at),
        changes=(_line(thing, "deleted", thing.at, by),),
    )


def comment_brought_back(thing: DeletedThing, at: str, by: ChangedBy) -> ActChange:
    """Give the change that puts a comment and its helper's session back."""
    return ActChange(
        restore=(thing.name,),
        service=session_brought_back(comment_session_id(thing.name.id), at),
        changes=(_line(thing, "brought_back", at, by),),
    )


def _line(thing: DeletedThing, what: ChangeWord, at: str, by: ChangedBy) -> ThingChange:
    """Give the line of a change that says what happened to a comment.

    It names the artifact and holds no word of the comment.
    """
    on = {ON_ARTIFACT: thing.kept[ON_ARTIFACT]}
    if what == "deleted":
        return ThingChange(thing.name, what, at, by, on, None)
    return ThingChange(thing.name, what, at, by, None, on)
