"""Saves a helper's change, its answer and "done" in one write."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.core.artifact_edits import edited_parts, with_edits
from lamplighter.core.artifact_replies import version_line
from lamplighter.core.comment_answer import without_artifact_text
from lamplighter.core.comment_change import CommentChange
from lamplighter.core.comment_end import CommentEnd
from lamplighter.core.comment_texts import (
    KEPT_CHANGING,
    NOT_TAKEN,
    NOTHING_TO_CHANGE,
    NOTHING_WAS_CHANGED,
    changed_a,
)
from lamplighter.ports import (
    ArtifactChange,
    ArtifactComment,
    ArtifactComments,
    ArtifactEdit,
    ArtifactStore,
    Asker,
    ByRun,
    CommentState,
    Failure,
    NewCommentLine,
    Unreadable,
)

# How often a helper starts over because its part had changed.
MOST_ATTEMPTS = 3
# What the store says of a comment or an artifact that has moved on. There is
# then nothing left to save: it was answered, or it went.
_MOVED_ON = ("comment_moved", "deleted")
# What it says of a change it will never take, however often it is tried.
_REFUSED = ("conflict", "invalid_input", "too_large")


@dataclass(frozen=True, slots=True)
class Landing:
    """What is to be saved, for which comment, and as whose writing."""

    comment: ArtifactComment
    change: CommentChange
    end: CommentEnd
    attempt: int
    by: ByRun
    asker: Asker


async def land(
    landing: Landing, store: ArtifactStore, comments: ArtifactComments
) -> Literal["over", "try_again"] | Failure:
    """Save the answer, with the change if there is one, or say to start over.

    Made again after a kill it writes nothing more: the store knows the
    change by its id, and the comment's line by its number.
    """
    end, change = landing.end, landing.change
    if not end.went_well:
        if end.again and landing.attempt < MOST_ATTEMPTS:
            return "try_again"
        return await _answer(landing, comments, "asks", end.words)
    words = without_artifact_text(end.words, change.form.type)
    if end.new_text is None:
        if words != end.words:
            # It wrote the change to you and most likely says that it made it.
            said = f"{words}\n{NOTHING_WAS_CHANGED}" if words else NOT_TAKEN
            return await _answer(landing, comments, "asks", said)
        asks = words.endswith("?")
        return await _answer(landing, comments, "asks" if asks else "done", words)
    edits = await change.edits(end.new_text)
    if isinstance(edits, Unreadable | Failure):
        # The text could be read when it was kept. Since then the form has
        # changed, in another version of the app, or what it asks, such as a
        # sheet's calculator, gives no answer now.
        return await _answer(landing, comments, "asks", NOT_TAKEN)
    if not edits:
        return await _answer(landing, comments, "done", words or NOTHING_TO_CHANGE)
    return await _save(landing, edits, words, store, comments)


async def _save(
    landing: Landing,
    edits: tuple[ArtifactEdit, ...],
    words: str,
    store: ArtifactStore,
    comments: ArtifactComments,
) -> Literal["over", "try_again"] | Failure:
    change, end = landing.change, landing.end
    changed = changed_a(_word(landing))
    comment = landing.comment
    line = NewCommentLine(
        comment.comment_id, comment.lines[-1].number, "done", words or changed
    )
    saved = await store.save(
        ArtifactChange(
            artifact_id=landing.comment.artifact_id,
            change_id=change.message_id,
            edits=edits,
            by=landing.by,
            asker=landing.asker,
            outside=end.outside,
            line=version_line(
                with_edits(change.at, edits), change.form, edited_parts(edits)
            ),
            comment_line=line,
        )
    )
    if not isinstance(saved, Failure):
        return "over"
    check = (saved.detail or {}).get("check")
    if check in _MOVED_ON:
        return "over"
    if check == "part_changed":
        if landing.attempt < MOST_ATTEMPTS:
            return "try_again"
        return await _answer(landing, comments, "asks", KEPT_CHANGING)
    if saved.kind in _REFUSED:
        return await _answer(landing, comments, "asks", NOT_TAKEN)
    return saved


async def save_answer(
    comments: ArtifactComments,
    comment: ArtifactComment,
    state: CommentState,
    words: str,
    by: ByRun,
    asker: Asker,
    outside: bool,
) -> Literal["over"] | Failure:
    """Save a line under a comment that changes nothing in the artifact."""
    line = NewCommentLine(comment.comment_id, comment.lines[-1].number, state, words)
    failed = await comments.add_line(line, by, asker, outside)
    if failed is None or (failed.detail or {}).get("check") in _MOVED_ON:
        return "over"
    return failed


async def _answer(
    landing: Landing, comments: ArtifactComments, state: CommentState, words: str
) -> Literal["over"] | Failure:
    outside = landing.end.outside
    by, asker = landing.by, landing.asker
    return await save_answer(
        comments, landing.comment, state, words, by, asker, outside
    )


def _word(landing: Landing) -> str | None:
    # None for a comment on everything, which has no one part to name.
    change, part_id = landing.change, landing.comment.part_id
    part = next((p for p in change.at.parts if p.part_id == part_id), None)
    return None if part is None else change.form.word(part)
