"""Builds the message a comment's helper gets: the artifact, the part and your words."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.comment_texts import (
    AGAIN_NEXT,
    COMMENT_NEXT,
    ON_ALL,
    REPLY_NEXT,
    on_part,
    on_words,
    shown_near,
    shown_whole,
)
from lamplighter.ports import (
    COMMENT_CHANNEL,
    ArtifactAt,
    ArtifactComment,
    ArtifactForm,
    CommentedText,
    Inbound,
    Sender,
    comment_session_id,
)

# How many characters of an artifact a helper is shown. Most are far shorter.
MOST_SHOWN = 24_000
_YOU = Sender(id="owner", verified=True)


@dataclass(frozen=True, slots=True)
class CommentWork:
    """One line of yours that has no answer yet, and the artifact as it is now.

    `scope` are the parts it may change. `attempt` starts at 1 and goes up
    each time a part changed before the answer was saved.
    """

    comment: ArtifactComment
    at: ArtifactAt
    scope: tuple[str, ...]
    attempt: int

    @property
    def line(self) -> int:
        """The number of your line."""
        return self.comment.lines[-1].number

    @property
    def message_id(self) -> str:
        """The id of the helper's message, the same each time it is made."""
        return comment_message_id(self.comment.comment_id, self.line, self.attempt)


def comment_message_id(comment_id: str, line: int, attempt: int) -> str:
    """Give the id of the message for one try at one line of a comment."""
    return f"{comment_id}:{line}:{attempt}"


def comment_message(
    work: CommentWork, form: ArtifactForm, private: bool, sent_at: str
) -> Inbound | None:
    """Give the helper's message, or None when what it would change is too long.

    A new text replaces all of the scope, so a scope that can't be shown
    whole is not worked on: the model would drop what it never saw.
    """
    shown = _shown(work, form)
    if shown is None:
        return None
    return Inbound(
        channel=COMMENT_CHANNEL,
        native_id=work.message_id,
        conversation=comment_session_id(work.comment.comment_id),
        sender=_YOU,
        kind="message",
        text=work.comment.lines[-1].text,
        sent_at=sent_at,
        received_at=sent_at,
        private=private,
        commented=CommentedText(work.at.version, shown, work.at.head.outside),
    )


def _shown(work: CommentWork, form: ArtifactForm) -> str | None:
    at, part_id = work.at, work.comment.part_id
    mine = form.written(at, work.scope)
    if len(mine) > MOST_SHOWN:
        return None
    pieces = [_around(at, form, work.scope)]
    if part_id is None:
        pieces.append(ON_ALL)
    else:
        there = any(part.part_id == part_id for part in at.parts)
        pieces.append(on_part(form.label(at, part_id) if there else "", mine))
    marked = work.comment.marked
    if marked is not None and marked.words:
        pieces.append(on_words(marked.words))
    pieces.append(_what_comes_next(work))
    return "\n\n".join(pieces)


def _what_comes_next(work: CommentWork) -> str:
    if work.attempt > 1:
        return AGAIN_NEXT
    return COMMENT_NEXT if work.line == 1 else REPLY_NEXT


def _around(at: ArtifactAt, form: ArtifactForm, scope: Sequence[str]) -> str:
    # The whole artifact, or as much on both sides of the scope as there is
    # room for, whole parts at a time.
    everything = form.written(at, form.scope(at, None))
    if len(everything) <= MOST_SHOWN:
        return shown_whole(form.type, at.head.title, everything)
    blocks = _top_blocks(at)
    mine = [n for n, block in enumerate(blocks) if not block.isdisjoint(scope)]
    first, last = min(mine), max(mine)
    size = sum(len(_block(at, form, blocks[n])) for n in range(first, last + 1))
    grew = True
    while grew:
        grew = False
        for beside in (first - 1, last + 1):
            if not 0 <= beside < len(blocks):
                continue
            more = len(_block(at, form, blocks[beside]))
            if size + more <= MOST_SHOWN:
                first, last = min(first, beside), max(last, beside)
                size, grew = size + more, True
    near = set[str]().union(*blocks[first : last + 1])
    ids = tuple(part.part_id for part in at.parts if part.part_id in near)
    return shown_near(form.type, at.head.title, form.written(at, ids))


def _block(at: ArtifactAt, form: ArtifactForm, block: frozenset[str]) -> str:
    ids = tuple(part.part_id for part in at.parts if part.part_id in block)
    return form.written(at, ids)


def _top_blocks(at: ArtifactAt) -> list[frozenset[str]]:
    # Each part at the top with all that is under it. A part comes before
    # those under it, so its own block is known by then.
    tops: dict[str, str] = {}
    blocks: dict[str, set[str]] = {}
    for part in at.parts:
        top = part.part_id if part.parent is None else tops[part.parent]
        tops[part.part_id] = top
        blocks.setdefault(top, set()).add(part.part_id)
    return [frozenset(block) for block in blocks.values()]
