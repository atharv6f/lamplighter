"""A made-up deck, and short ways to save it and change it in a test."""

import asyncio
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field, replace
from itertools import count
from typing import Any

from lamplighter.adapters.slides import SlidesForm
from lamplighter.core.artifact_edits import with_edits
from lamplighter.ports import (
    ArtifactAt,
    ArtifactEdit,
    ArtifactHead,
    Failure,
    LaidOutSlides,
    Unreadable,
)
from tests.artifact_kit import ARTIFACT, PLAIN, part_id

STYLE = """:root { --on-accent: #ffffff; }
h1 { font-family: var(--heading-font); }
p { font-family: var(--text-font); }"""
DECK = f"""<style>
{STYLE}
</style>
<section class="split">
  <div><h1>Bread sells out by noon</h1><p>On 9 of 10 <b>Saturdays</b></p></div>
  <div class="big"><p>9/10</p></div>
  <aside>Ask who came too late.</aside>
</section>
<section>
  <h2>What it costs</h2>
  <table><tr><th>Item</th><th>EUR</th></tr><tr><td>Oven</td><td>900</td></tr></table>
  <x-chart type="line" data="Aug,12;Sep,19"></x-chart>
</section>"""


@dataclass
class MadeUpLayout:
    """A layout that gives what a test tells it, and notes what it was asked."""

    gives: LaidOutSlides | Failure = field(default_factory=lambda: LaidOutSlides(()))
    asked: list[tuple[str, int, str | None]] = field(
        default_factory=list[tuple[str, int, str | None]]
    )

    async def lay_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> LaidOutSlides | Failure:
        """Give what the test said."""
        self.asked.append((artifact_id, version, tab))
        return self.gives


def run[T](call: Coroutine[Any, Any, T]) -> T:
    """Run one call to its end."""
    return asyncio.run(call)


def ids_from(first: int) -> Callable[[], str]:
    """Give a source of part ids that starts at a number."""
    numbers = count(first)
    return lambda: part_id(next(numbers))


def empty() -> ArtifactAt:
    """Give an artifact of slides with no part yet."""
    head = ArtifactHead(
        artifact_id=ARTIFACT,
        type="slides",
        title="Bakery",
        version=1,
        made_at="2026-12-27T08:00:00.000Z",
        changed_at="2026-12-27T08:00:00.000Z",
        deleted_at=None,
        kept_here=False,
        outside=False,
    )
    return ArtifactAt(head=head, version=1, look=PLAIN, parts=())


def saved(text: str = DECK) -> ArtifactAt:
    """Give a deck as it is once saved. Its parts are numbered from 1."""
    edits = SlidesForm(MadeUpLayout()).read(text, ids_from(1))
    assert not isinstance(edits, Unreadable), edits
    return with_edits(empty(), edits)


def rewritten(
    at: ArtifactAt, part: str | None, text: str
) -> tuple[Sequence[ArtifactEdit], ArtifactAt]:
    """Give the edits that make one part say `text`, and the deck after them."""
    form = SlidesForm(MadeUpLayout())
    edits = run(form.rewrite(at, form.scope(at, part), text, ids_from(100)))
    assert isinstance(edits, tuple), edits
    return edits, with_edits(at, edits)


def named(at: ArtifactAt, label: str) -> str:
    """Give the id of the one part with this label."""
    form = SlidesForm(MadeUpLayout())
    (found,) = (p.part_id for p in at.parts if form.label(at, p.part_id) == label)
    return found


def text_of(at: ArtifactAt, part: str | None = None) -> str:
    """Give the deck, or one part of it, as a model writes it."""
    form = SlidesForm(MadeUpLayout())
    return form.written(at, form.scope(at, part))


def with_body(at: ArtifactAt, part: str, html: str) -> ArtifactAt:
    """Give the deck with a box saved as this text, whoever saved it."""
    return replace(
        at,
        parts=tuple(
            replace(each, body={"html": html}) if each.part_id == part else each
            for each in at.parts
        ),
    )
