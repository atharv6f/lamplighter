"""The comments on artifacts: read, write, reply, keep, undo and delete them."""

import dataclasses
import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Written
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.core import ArtifactParts, Deleted, Things
from lamplighter.core.artifact_history import built_on
from lamplighter.core.artifact_tabs import tabs_of, view_on
from lamplighter.core.comment_label import comment_label
from lamplighter.core.comment_tab import commented_tab
from lamplighter.core.comment_undo import left_to_take_back, undo_edits
from lamplighter.core.link import marked_up_to_limit
from lamplighter.core.page_rows import sheet_named
from lamplighter.core.session_privacy import private_now
from lamplighter.ports import (
    ArtifactAt,
    ArtifactChange,
    ArtifactComment,
    ArtifactHead,
    Asker,
    ByYou,
    CommentState,
    Failure,
    MarkedWords,
    NewComment,
    NewCommentLine,
    thing_name,
    to_plain,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import FRAME_BYTES, Refusal, refusal
from lamplighter.ports.owner_records import (
    ArtifactCommentDeleteParams,
    ArtifactCommentDeleteReturns,
    ArtifactCommentKeepParams,
    ArtifactCommentKeepReturns,
    ArtifactCommentParams,
    ArtifactCommentReplyParams,
    ArtifactCommentReplyReturns,
    ArtifactCommentReturns,
    ArtifactCommentsParams,
    ArtifactCommentsReturns,
    ArtifactCommentUndoParams,
    ArtifactCommentUndoReturns,
    CollectionName,
    Rev,
    SessionCommentsParams,
    SessionCommentsReturns,
)

_NO_ARTIFACT = "No artifact has that id."
_NO_COMMENT = "No comment has that id."
_NO_CHAT = "No chat has that id."
_CHAT_GONE = "That chat was deleted."
_MOVED = "The comment has a newer line than the one you were shown."
_STILL_WAITS = "It has no answer yet."
_NOTHING_TO_UNDO = "It changed nothing that is still there."
_SAY_SOMETHING = "text: must say something."
_NO_FORM = "Lamplighter can't work on comments on this kind of artifact yet."
_TOO_MUCH_MARKED = "marked: at most 4000 characters."
_NOT_TAKEN = "The comment does not fit the artifact."
_TAKEN_ID = "comment: another comment has that id."

_NO_SELECTOR = "marked.at: must be a plain selector of at most 400 characters."

# The page may be one a model wrote, and this goes to a model as the app's own
# words. So it holds places and short names only: a page chooses its names, and
# a long one could say something.
_SELECTOR = re.compile(
    r"(?=.{1,400}$)[a-z][a-z0-9-]{0,19}(#[\w-]{1,24})?(:nth-of-type\(\d{1,5}\))?"
    r"( > [a-z][a-z0-9-]{0,19}(:nth-of-type\(\d{1,5}\))?)*",
    re.ASCII,
)
# The most marked words a comment may be about, with the few beside them. A
# comment on more is one on the whole part.
_MOST_MARKED = 4_000
# The most one answer holds of the comments, as text. A frame also has to
# hold what stands around them.
_MOST_BYTES = FRAME_BYTES // 2


@dataclass(frozen=True)
class CommentsLink:
    """What the reads and the acts use.

    `changed` tells the clients and the comments' desk that a comment or an
    artifact moved.
    """

    artifacts: ArtifactParts
    changed: Callable[[], None]


async def artifact_comments(
    context: LinkContext, params: ArtifactCommentsParams
) -> ArtifactCommentsReturns | Refusal | Failure:
    """Give every comment on an artifact."""
    head = await _artifact(context, params.artifact)
    if not isinstance(head, ArtifactHead):
        return head
    comments = context.own.get(CommentsLink).artifacts.comments
    found = await _with_rev(context, lambda: comments.on(params.artifact))
    if isinstance(found, Failure):
        return found
    return ArtifactCommentsReturns(
        comments=found.comments, rev=found.rev, at_pos=found.at_pos
    )


async def session_comments(
    context: LinkContext, params: SessionCommentsParams
) -> SessionCommentsReturns | Refusal | Failure:
    """Give the comments shown in a chat."""
    if thing_name("chat", params.session) is None:
        return refusal("no_such", _NO_CHAT)
    comments = context.own.get(CommentsLink).artifacts.comments
    found = await _with_rev(context, lambda: comments.in_chat(params.session))
    if isinstance(found, Failure):
        return found
    return SessionCommentsReturns(
        comments=found.comments, rev=found.rev, at_pos=found.at_pos
    )


@dataclass(frozen=True)
class _Found:
    comments: tuple[records.Comment, ...]
    rev: Rev
    at_pos: int


async def _with_rev(
    context: LinkContext,
    read: Callable[[], Awaitable[tuple[ArtifactComment, ...] | Failure]],
) -> _Found | Failure:
    # The mark is read first, so one that moves meanwhile makes the client
    # read again, and never leaves it with an old list under a new mark.
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rev = await _comments_rev(context)
    if isinstance(rev, Failure):
        return rev
    found = await read()
    if isinstance(found, Failure):
        return found
    shown = await _shown_all(context, found)
    if isinstance(shown, Failure):
        return shown
    return _Found(_that_fit(shown), rev, at_pos)


def _that_fit(comments: tuple[records.Comment, ...]) -> tuple[records.Comment, ...]:
    # Those with something left to press come first, and the newest of them,
    # so an old artifact never hides one you still have to look at.
    def need(place: int) -> tuple[bool, int]:
        return comments[place].lines[-1].state in ("kept", "undone"), -place

    taken: set[int] = set()
    size = 0
    for place in sorted(range(len(comments)), key=need):
        size += len(json.dumps(to_plain(comments[place])))
        if taken and size > _MOST_BYTES:
            break
        taken.add(place)
    return tuple(each for place, each in enumerate(comments) if place in taken)


async def artifact_comment(
    context: LinkContext, params: ArtifactCommentParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a new comment, saved before the act returns."""
    head = await _artifact(context, params.artifact)
    if not isinstance(head, ArtifactHead):
        return head
    if thing_name("comment", params.comment) is None:
        return refusal("bad_request", "comment: must be c- and 12 hex digits.")
    if wrong := _wrong_in(params):
        return refusal("bad_request", wrong)
    if head.type not in context.own.get(CommentsLink).artifacts.forms:
        return refusal("not_offered", _NO_FORM)
    asker = await _asker_beside(context, params.session)
    if isinstance(asker, Refusal | Failure):
        return asker
    outside = await _may_hold_outside_words(context, head, params)
    if isinstance(outside, Failure):
        return outside
    marked = params.marked
    new = NewComment(
        comment_id=params.comment,
        artifact_id=params.artifact,
        part_id=params.part,
        at_version=params.version,
        marked=(
            None
            if marked is None
            else MarkedWords(marked.before, marked.words, marked.after, marked.at)
        ),
        session_id=params.session,
        written_in_chat=params.written_in_chat,
        text=params.text,
        by=ByYou(client),
        asker=asker,
        outside=outside,
    )

    async def write() -> ArtifactCommentReturns | Refusal | Failure:
        saved = await context.own.get(CommentsLink).artifacts.comments.add(new)
        if isinstance(saved, Failure):
            return _refused(saved)
        comment = await _shown_after(context, params.comment)
        if isinstance(comment, Refusal | Failure):
            return comment
        return ArtifactCommentReturns(comment=comment, at_pos=0)

    return Plan(Written(write), state="", session_id=params.session)


async def _may_hold_outside_words(
    context: LinkContext, head: ArtifactHead, params: ArtifactCommentParams
) -> bool | Failure:
    """Say whether what you marked can be text from outside that a page only shows.

    A page shows the rows of its sheet and doesn't hold them. So a page that is
    all yours can show a row that came from a mail.
    """
    if params.marked is None:
        return False
    library = context.own.get(CommentsLink).artifacts.library
    at = await library.get_at(head.artifact_id, params.version)
    if at is None or isinstance(at, Failure):
        # A version that never was is refused when the comment is saved.
        return False if at is None else at
    page, _ = view_on(at, params.part)
    if page.head.type != "page":
        return False
    named = sheet_named(page.parts)
    sheet = None if named is None else await library.head(named)
    if isinstance(sheet, Failure):
        return sheet
    return sheet is not None and sheet.outside


def _wrong_in(params: ArtifactCommentParams) -> str | None:
    if not params.text.strip():
        return _SAY_SOMETHING
    marked = params.marked
    if marked is None:
        return None
    if marked.at is not None and not _SELECTOR.fullmatch(marked.at):
        return _NO_SELECTOR
    size = len(marked.before) + len(marked.words) + len(marked.after)
    return _TOO_MUCH_MARKED if size > _MOST_MARKED else None


async def comment_reply(
    context: LinkContext, params: ArtifactCommentReplyParams, client: str
) -> Plan | Refusal | Failure:
    """Plan your next line under a comment, which its helper then answers."""
    if not params.text.strip():
        return refusal("bad_request", _SAY_SOMETHING)
    comment = await _answered(context, params.comment, params.after)
    if not isinstance(comment, ArtifactComment):
        return comment
    line = _Line(comment, params.after, "waiting", params.text, client)

    async def write() -> ArtifactCommentReplyReturns | Refusal | Failure:
        shown = await _add_line(context, line)
        if isinstance(shown, Refusal | Failure):
            return shown
        return ArtifactCommentReplyReturns(comment=shown, at_pos=0)

    return Plan(Written(write), state="", session_id=comment.session_id)


async def comment_keep(
    context: LinkContext, params: ArtifactCommentKeepParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a Keep, which changes nothing in the artifact."""
    comment = await _answered(context, params.comment, params.after)
    if not isinstance(comment, ArtifactComment):
        return comment
    line = _Line(comment, params.after, "kept", "", client)

    async def write() -> ArtifactCommentKeepReturns | Refusal | Failure:
        shown = await _add_line(context, line)
        if isinstance(shown, Refusal | Failure):
            return shown
        return ArtifactCommentKeepReturns(comment=shown, at_pos=0)

    return Plan(Written(write), state="", session_id=comment.session_id)


async def comment_undo(
    context: LinkContext, params: ArtifactCommentUndoParams, client: str
) -> Plan | Refusal | Failure:
    """Plan an Undo: all the comment changed goes, and its line says so."""
    comment = await _answered(context, params.comment, params.after)
    if not isinstance(comment, ArtifactComment):
        return comment
    seen = tuple(line for line in comment.lines if line.number <= params.after)
    # Of the lines up to the one you saw, so that a repeat after a kill, when
    # the Undo is saved already, asks the store for the same change again.
    versions = left_to_take_back(dataclasses.replace(comment, lines=seen))
    if not versions:
        return refusal("bad_request", _NOTHING_TO_UNDO)

    async def write() -> ArtifactCommentUndoReturns | Refusal | Failure:
        return await _undo(context, comment, versions, params, client)

    return Plan(Written(write), state="", session_id=comment.session_id)


async def _undo(
    context: LinkContext,
    comment: ArtifactComment,
    versions: tuple[int, ...],
    params: ArtifactCommentUndoParams,
    client: str,
) -> ArtifactCommentUndoReturns | Refusal | Failure:
    artifacts = context.own.get(CommentsLink).artifacts
    asker = await _asker_beside(context, comment.session_id)
    if isinstance(asker, Failure):
        return asker
    # Read before the save, so what is typed after it is never in the version
    # you are asked about.
    head = await artifacts.library.head(comment.artifact_id)
    if isinstance(head, Failure):
        return head
    if head is None:
        return refusal("no_such", _NO_ARTIFACT)
    saved = await artifacts.store.save(
        ArtifactChange(
            artifact_id=comment.artifact_id,
            change_id=f"undo:{comment.comment_id}:{params.after}:{params.up_to or 0}",
            edits=undo_edits(versions, params.up_to),
            by=ByYou(client),
            # A chat that was deleted can't say if it was private. The
            # artifact keeps its own mark, and an Undo brings in no words.
            asker="you" if isinstance(asker, Refusal) else asker,
            outside=False,
            comment_line=NewCommentLine(comment.comment_id, params.after, "undone", ""),
        )
    )
    changed_up_to = None
    if isinstance(saved, Failure):
        if _check_of(saved) != "part_changed":
            return _refused(saved)
        changed_up_to = head.version
    shown = await _shown_after(context, comment.comment_id)
    if isinstance(shown, Refusal | Failure):
        return shown
    return ArtifactCommentUndoReturns(
        comment=shown, changed_up_to=changed_up_to, at_pos=0
    )


async def comment_delete(
    context: LinkContext, params: ArtifactCommentDeleteParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a comment's delete, answered or not. What it changed stays."""
    comment = await _comment(context, params.comment)
    if not isinstance(comment, ArtifactComment):
        return comment
    head = await _artifact(context, comment.artifact_id)
    if not isinstance(head, ArtifactHead):
        return head

    async def write() -> Saved | Failure:
        at = utc_text(context.clock.now())
        deleting = context.own.get(KeptThings).comments
        change = await deleting.change(comment, head.private, ByYou(client), at)
        if isinstance(change, Failure):
            return change
        return Saved(change, ArtifactCommentDeleteReturns(at_pos=0))

    return Plan(Written(write), state="")


@dataclass(frozen=True)
class _Line:
    # A line of yours to put under `comment`, after line `after`.
    comment: ArtifactComment
    after: int
    state: CommentState
    text: str
    client: str


async def _add_line(
    context: LinkContext, line: _Line
) -> records.Comment | Refusal | Failure:
    asker = await _asker_beside(context, line.comment.session_id)
    if isinstance(asker, Failure):
        return asker
    comments = context.own.get(CommentsLink).artifacts.comments
    saved = await comments.add_line(
        NewCommentLine(line.comment.comment_id, line.after, line.state, line.text),
        ByYou(line.client),
        "you" if isinstance(asker, Refusal) else asker,
        False,
    )
    if isinstance(saved, Failure):
        return _refused(saved)
    return await _shown_after(context, line.comment.comment_id)


async def _answered(
    context: LinkContext, comment_id: str, after: int
) -> ArtifactComment | Refusal | Failure:
    # The comment, when line `after` is an answer or a press and not one of
    # yours that waits. A newer line is for the store to refuse: it knows a
    # repeat of the same press from another one.
    found = await _comment(context, comment_id)
    if not isinstance(found, ArtifactComment):
        return found
    head = await _artifact(context, found.artifact_id)
    if not isinstance(head, ArtifactHead):
        return head
    line = next((each for each in found.lines if each.number == after), None)
    if line is None:
        return refusal("bad_request", "after: the comment has no such line.")
    if line.state == "waiting":
        return refusal("changed_since_shown", _STILL_WAITS)
    return found


async def _comment(
    context: LinkContext, comment_id: str
) -> ArtifactComment | Refusal | Failure:
    if thing_name("comment", comment_id) is None:
        return refusal("no_such", _NO_COMMENT)
    found = await context.own.get(CommentsLink).artifacts.comments.get(comment_id)
    return refusal("no_such", _NO_COMMENT) if found is None else found


async def _artifact(
    context: LinkContext, artifact_id: str
) -> ArtifactHead | Refusal | Failure:
    name = thing_name("artifact", artifact_id)
    if name is None:
        return refusal("no_such", _NO_ARTIFACT)
    thing = await context.own.get(Things).look(name, "you")
    if isinstance(thing, Failure):
        return thing
    if thing is None or isinstance(thing, Deleted):
        return refusal("no_such", _NO_ARTIFACT)
    head = await context.own.get(CommentsLink).artifacts.library.head(artifact_id)
    return refusal("no_such", _NO_ARTIFACT) if head is None else head


async def _asker_beside(
    context: LinkContext, session_id: str | None
) -> Asker | Refusal | Failure:
    # What you write beside a chat kept on this Mac is kept here too.
    if session_id is None:
        return "you"
    name = thing_name("chat", session_id)
    if name is None:
        return refusal("no_such", _NO_CHAT)
    chat = await context.own.get(Things).look(name, "you")
    if isinstance(chat, Failure):
        return chat
    if chat is None:
        return refusal("no_such", _NO_CHAT)
    if isinstance(chat, Deleted):
        return refusal("session_gone", _CHAT_GONE)
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    kept = await private_now(session_id, events, context.log)
    if isinstance(kept, Failure):
        return kept
    return "private_run" if kept else "you"


def _refused(failed: Failure) -> Refusal | Failure:
    # What the store expects of a client that is late or wrong. Anything
    # else is the store failing.
    match _check_of(failed):
        case "comment_moved":
            return refusal("changed_since_shown", _MOVED)
        case "same_comment":
            return refusal("bad_request", _TAKEN_ID)
        case "deleted":
            return refusal("no_such", _NO_ARTIFACT)
        case _:
            pass
    if failed.kind == "too_large":
        return refusal("too_large", failed.message)
    if failed.kind in ("invalid_input", "conflict"):
        return refusal("bad_request", _NOT_TAKEN)
    return failed


def _check_of(failed: Failure) -> object:
    return (failed.detail or {}).get("check")


async def _shown_after(
    context: LinkContext, comment_id: str
) -> records.Comment | Refusal | Failure:
    # As it is once a write of it is saved, which every act tells of.
    link = context.own.get(CommentsLink)
    link.changed()
    found = await link.artifacts.comments.get(comment_id)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", _NO_COMMENT)
    shown = await _shown_all(context, (found,))
    return shown if isinstance(shown, Failure) else shown[0]


async def _shown_all(
    context: LinkContext, comments: Sequence[ArtifactComment]
) -> tuple[records.Comment, ...] | Failure:
    artifacts = context.own.get(CommentsLink).artifacts
    now: dict[str, ArtifactAt | None] = {}
    still_in = await _built_on(artifacts, comments)
    if isinstance(still_in, Failure):
        return still_in
    shown: list[records.Comment] = []
    for comment in comments:
        if comment.artifact_id not in now:
            at = await artifacts.library.get(comment.artifact_id)
            if isinstance(at, Failure):
                return at
            now[comment.artifact_id] = at
        label = await comment_label(artifacts, comment, now[comment.artifact_id])
        if isinstance(label, Failure):
            return label
        tab = await _tab_of(artifacts, comment, now[comment.artifact_id])
        if isinstance(tab, Failure):
            return tab
        left = left_to_take_back(comment)
        if comment.artifact_id in still_in:
            left = tuple(v for v in left if v in still_in[comment.artifact_id])
        place = _Place(label, tab)
        shown.append(_shown(comment, place, now[comment.artifact_id], left))
    return tuple(shown)


async def _tab_of(
    artifacts: ArtifactParts, comment: ArtifactComment, now: ArtifactAt | None
) -> str | None | Failure:
    # The tab its helper works on is the one its card stands beside.
    if now is None or not tabs_of(now):
        return None
    found = await commented_tab(comment, now, artifacts.library)
    return found if isinstance(found, Failure) else found.at.tab


async def _built_on(
    artifacts: ArtifactParts, comments: Sequence[ArtifactComment]
) -> dict[str, frozenset[int]] | Failure:
    # Going back to an earlier version takes out what a comment changed after
    # it. The versions are read only for comments with an Undo to press, since
    # the comments are read again at each change and the closed ones add up.
    found: dict[str, frozenset[int]] = {}
    for comment in comments:
        is_closed = comment.lines[-1].state in ("kept", "undone")
        if is_closed or comment.artifact_id in found or not left_to_take_back(comment):
            continue
        versions = await artifacts.library.versions(comment.artifact_id)
        if isinstance(versions, Failure):
            return versions
        found[comment.artifact_id] = built_on(versions)
    return found


@dataclass(frozen=True)
class _Place:
    # What a comment is on: a few words for its part, and the tab it is in.
    label: str | None
    tab: str | None


def _shown(
    comment: ArtifactComment,
    place: _Place,
    now: ArtifactAt | None,
    versions: tuple[int, ...],
) -> records.Comment:
    marked = comment.marked
    parts = () if now is None else now.parts
    return records.Comment(
        id=comment.comment_id,
        artifact=comment.artifact_id,
        part=comment.part_id,
        label=place.label,
        tab=place.tab,
        marked=(
            None
            if marked is None
            else records.MarkedWords(
                before=marked.before,
                words=marked.words,
                after=marked.after,
                at=marked.at,
            )
        ),
        session=comment.session_id,
        written_in_chat=comment.written_in_chat,
        changed=bool(versions),
        parts=tuple(part.part_id for part in parts if part.contents_since in versions),
        lines=tuple(
            records.CommentLine(
                number=line.number,
                at=line.at,
                by="you" if isinstance(line.by, ByYou) else "lamplighter",
                state=line.state,
                text=marked_up_to_limit(
                    line.text, "you" if isinstance(line.by, ByYou) else "model", None
                ),
                landed_in=line.landed_in,
            )
            for line in comment.lines
        ),
    )


async def _comments_rev(context: LinkContext) -> Rev | Failure:
    # A link with no artifacts, such as a test's, has no comments.
    # A comment is shown with its part's name and what is left of its change,
    # so it moves with the artifacts too.
    artifacts = await _artifacts_rev(context)
    link = context.own.find(CommentsLink)
    if link is None or isinstance(artifacts, Failure):
        return artifacts
    comments = await link.artifacts.comments.mark()
    return comments if isinstance(comments, Failure) else f"{comments}/{artifacts}"


async def _artifacts_rev(context: LinkContext) -> Rev | Failure:
    link = context.own.find(CommentsLink)
    return "" if link is None else await link.artifacts.library.mark()


READS: Mapping[str, ReadHandler] = {
    "artifact.comments": artifact_comments,
    "session.comments": session_comments,
}

ACTS: Mapping[str, ActRow] = {
    "artifact.comment": ActRow(handler=artifact_comment),
    "artifact.comment_reply": ActRow(handler=comment_reply),
    "artifact.comment_keep": ActRow(handler=comment_keep),
    "artifact.comment_undo": ActRow(handler=comment_undo),
    "artifact.comment_delete": ActRow(handler=comment_delete),
}

MARKS: Mapping[CollectionName, MarkOf] = {
    "artifacts": _artifacts_rev,
    "comments": _comments_rev,
}
