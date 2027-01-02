"""Deleting a comment on an artifact: its helper stops, and both are put aside.

What the comment changed in the artifact stays there. Undo takes that back.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.core import SavedSession, sessions_brought_back, sessions_deleted
from lamplighter.core.link.project_session import FIRST_WORDS
from lamplighter.ports import (
    ActChange,
    ActStore,
    ArtifactComment,
    ChangedBy,
    ChangeWord,
    DeletedThing,
    EventLog,
    Failure,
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


@dataclass(frozen=True)
class CommentDelete:
    """What deleting a comment works with.

    `helpers` are those that answer comments, `log` has the session of each,
    and `acts` saves a delete that is part of a larger one.
    """

    helpers: CommentHelpers
    log: EventLog
    acts: ActStore

    async def change(
        self, comment: ArtifactComment, kept_here: bool, by: ChangedBy, at: str
    ) -> ActChange | Failure:
        """Stop the comment's helper, and give the change that deletes the comment.

        `kept_here` says whether its artifact is.
        """
        await self.helpers.let_go(comment.comment_id)
        # Read once the helper has stopped, so nothing is saved after it.
        session_id = comment_session_id(comment.comment_id)
        events = await self.log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        thing = DeletedThing(
            name=ThingName("comment", comment.comment_id),
            # Cut as a chat's is, since the list shows many. The kept rows have
            # all of it.
            title=comment.lines[0].text[:FIRST_WORDS],
            kept_here=kept_here,
            at=at,
            kept={ON_ARTIFACT: comment.artifact_id},
        )
        return ActChange(
            set_aside=(thing,),
            service=sessions_deleted((SavedSession(session_id, events),), at),
            changes=(_line(thing, "deleted", at, by),),
        )

    async def save(
        self, comment: ArtifactComment, kept_here: bool, by: ChangedBy, at: str
    ) -> Failure | None:
        """Delete the comment by itself, as `change` says."""
        change = await self.change(comment, kept_here, by, at)
        if isinstance(change, Failure):
            return change
        saved = await self.acts.save(None, change)
        return saved if isinstance(saved, Failure) else None


def comment_brought_back(thing: DeletedThing, at: str, by: ChangedBy) -> ActChange:
    """Give the change that puts a comment and its helper's session back."""
    return ActChange(
        restore=(thing.name,),
        service=sessions_brought_back((comment_session_id(thing.name.id),), at),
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
