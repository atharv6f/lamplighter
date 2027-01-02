"""Builds the message a comment's helper gets: the artifact, the part and your words."""

from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from lamplighter.core.comment_texts import (
    AGAIN_NEXT,
    COMMENT_NEXT,
    ON_ALL,
    REPLY_NEXT,
    on_part,
    on_thing,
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
    work: CommentWork, form: ArtifactForm, kept_here: bool, sent_at: str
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
        kept_here=kept_here,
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
    if marked is not None and marked.at is not None:
        pieces.append(on_thing(marked.at, marked.words))
    elif marked is not None and marked.words:
        pieces.append(on_words(marked.words))
    pieces.append(_what_comes_next(work))
    return "\n\n".join(pieces)


def _what_comes_next(work: CommentWork) -> str:
    if work.attempt > 1:
        return AGAIN_NEXT
    return COMMENT_NEXT if work.line == 1 else REPLY_NEXT


def _around(at: ArtifactAt, form: ArtifactForm, scope: Sequence[str]) -> str:
    everything = form.written(at, form.scope(at, None))
    if len(everything) <= MOST_SHOWN:
        return shown_whole(form.type, at.head.title, everything)
    return shown_near(
        form.type, at.head.title, form.written(at, _near(at, form, scope))
    )


def _near(at: ArtifactAt, form: ArtifactForm, scope: Sequence[str]) -> tuple[str, ...]:
    # As much on both sides of the scope as there is room for, whole parts at
    # a time.
    blocks = _blocks(at, None)
    over: frozenset[str] = frozenset()
    top = next(block for block in blocks if not block.isdisjoint(scope))
    if len(form.written(at, _in_order(at, top))) > MOST_SHOWN:
        # One row of a very long table: what is near it is in the same table.
        # The scope is shorter than that, so the table itself isn't in it.
        over = frozenset(_in_order(at, top)[:1])
        blocks = _blocks(at, *over)
    mine = [n for n, block in enumerate(blocks) if not block.isdisjoint(scope)]
    first, last = min(mine), max(mine)

    def around(before: int, after: int) -> tuple[str, ...]:
        beside = blocks[max(first - before, 0) : last + 1 + after]
        return _in_order(at, over.union(*beside))

    def fits(before: int, after: int) -> bool:
        return len(form.written(at, around(before, after))) <= MOST_SHOWN

    most = len(blocks)
    both = _most_that(lambda more: fits(more, more), 0, most)
    before = _most_that(lambda more: fits(more, both), both, most)
    after = _most_that(lambda more: fits(before, more), both, most)
    return around(before, after)


def _most_that(fits: Callable[[int], bool], fit: int, most: int) -> int:
    # The largest number from `fit` to `most` that fits, found by doubling and then by
    # halving, since a table can have thousands of rows and few of them fit.
    # What fits still fits with less.
    step = 1
    while fit + step <= most and fits(fit + step):
        fit, step = fit + step, step * 2
    over = min(fit + step, most + 1)
    while over - fit > 1:
        middle = (fit + over) // 2
        if fits(middle):
            fit = middle
        else:
            over = middle
    return fit


def _in_order(at: ArtifactAt, ids: AbstractSet[str]) -> tuple[str, ...]:
    return tuple(part.part_id for part in at.parts if part.part_id in ids)


def _blocks(at: ArtifactAt, parent: str | None) -> list[frozenset[str]]:
    # Each part right under `parent` with all that is under it. A part comes
    # before those under it, so its own block is known by then.
    tops: dict[str, str] = {}
    blocks: dict[str, set[str]] = {}
    for part in at.parts:
        top = part.part_id if part.parent == parent else tops.get(part.parent or "")
        if top is not None:
            tops[part.part_id] = top
            blocks.setdefault(top, set()).add(part.part_id)
    return [frozenset(block) for block in blocks.values()]
