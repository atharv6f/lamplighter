"""Finds the comments that your next message in a chat has to tell the model of.

Helpers of their own answer the comments, so the chat's model knows nothing
of them. Your next message carries them, saved with it, so every later
request of the chat reads the same.
"""

from collections.abc import Mapping, Sequence

from lamplighter.core.answered_comment import AnsweredComment, answered_in
from lamplighter.core.artifact_known import (
    ArtifactReader,
    helper_words_known,
    may_know_artifact,
)
from lamplighter.core.artifact_parts import ArtifactParts
from lamplighter.core.comment_label import comment_label
from lamplighter.core.live_path import live_path, path_without
from lamplighter.core.run_deps import Deps
from lamplighter.core.sent_out_things import sent_out_things
from lamplighter.core.worker_queue import CHAT_CHANNELS
from lamplighter.ports import (
    USER_MESSAGE,
    ArtifactAt,
    ArtifactComment,
    CommentLine,
    Event,
    EventLog,
    Failure,
    InboxEntry,
    comment_session_id,
)

# The rest goes with the message after, so one message never grows without end.
MOST_TOLD = 20
_MOST_CHARS = 500


async def comments_to_tell(
    session_id: str, rows: Sequence[InboxEntry], kept_here: bool, deps: Deps
) -> Mapping[int, tuple[AnsweredComment, ...]] | Failure:
    """Give the comments to tell of, under the inbox id of the message that does.

    It is the first message you typed among `rows`, and nothing is given
    when there is none, or no answer the chat has not been told of. An
    answer that went with a message you have since changed is told again.
    `kept_here` says whether the message's run is kept on this Mac. Another one
    is told only of the artifacts it may know of.
    """
    carrier = next((r for r in rows if r.inbound.channel in CHAT_CHANNELS), None)
    if carrier is None or deps.artifacts is None:
        return {}
    comments = await deps.artifacts.comments.in_chat(session_id)
    if isinstance(comments, Failure):
        return comments
    ended = [(comment, _newest_end(comment)) for comment in comments]
    if all(line is None for _, line in ended):
        return {}
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    told = _told(path_without(events, carrier.inbound.replaces))
    fresh = [
        (comment, line)
        for comment, line in ended
        if line is not None and line.number > told.get(comment.comment_id, 0)
    ]
    reader = ArtifactReader(session_id, kept_here, sent_out_things(live_path(events)))
    found = await _worded(fresh, reader, deps.artifacts, deps.log)
    if isinstance(found, Failure):
        return found
    return {carrier.inbox_id: found} if found else {}


def _newest_end(comment: ArtifactComment) -> CommentLine | None:
    # A Keep says nothing new: the change is there either way.
    ends = (line for line in comment.lines if line.state in ("done", "asks", "undone"))
    return max(ends, key=lambda line: line.number, default=None)


def _told(path: Sequence[Event]) -> Mapping[str, int]:
    return {
        each.comment: each.line
        for event in path
        if event.type == USER_MESSAGE
        for each in answered_in(event.payload)
    }


async def _worded(
    fresh: Sequence[tuple[ArtifactComment, CommentLine]],
    reader: ArtifactReader,
    artifacts: ArtifactParts,
    log: EventLog,
) -> tuple[AnsweredComment, ...] | Failure:
    known: dict[str, ArtifactAt | None] = {}
    found: list[AnsweredComment] = []
    for comment, line in fresh:
        if len(found) == MOST_TOLD:
            break
        if comment.artifact_id not in known:
            read = await artifacts.library.get(comment.artifact_id)
            if isinstance(read, Failure):
                return read
            known[comment.artifact_id] = read
        at = known[comment.artifact_id]
        if at is None:
            continue
        known_to = await may_know_artifact(artifacts, at.head, reader, log)
        if known_to is True:
            # An answer that changed nothing made no version, so it is asked of
            # by itself.
            helper = comment_session_id(comment.comment_id)
            known_to = await helper_words_known(log, reader, helper, line.at)
        if isinstance(known_to, Failure):
            return known_to
        if not known_to:
            continue
        label = await comment_label(artifacts, comment, at)
        if isinstance(label, Failure):
            return label
        found.append(_answered(comment, line, at, label))
    return tuple(found)


def _answered(
    comment: ArtifactComment, end: CommentLine, at: ArtifactAt, label: str | None
) -> AnsweredComment:
    # What an Undo takes back is the answer before it.
    before = [line for line in comment.lines if line.number <= end.number]
    answer = next(line for line in reversed(before) if line.state in ("done", "asks"))
    asked = next(
        line
        for line in reversed(before)
        if line.state == "waiting" and line.number < answer.number
    )
    return AnsweredComment(
        comment=comment.comment_id,
        line=end.number,
        title=at.head.title,
        part=label,
        words=_cut(asked.text),
        answer=_cut(answer.text),
        undone=end.state == "undone",
        outside=at.head.outside,
    )


def _cut(text: str) -> str:
    return text if len(text) <= _MOST_CHARS else f"{text[: _MOST_CHARS - 1]}…"
