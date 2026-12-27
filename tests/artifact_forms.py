"""A made-up artifact for each form, which the contract tests run on."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.slides import SlidesForm
from lamplighter.core.artifact_changes import part_ids
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_looks import PLAIN
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    ArtifactForm,
    ArtifactHead,
    NewPartId,
)
from tests.slides.kit import DECK, MadeUpLayout

DOCUMENT = """\
# Lunch club

We eat together on **Fridays**, at [the park](https://park.example/lunch).

## Who brings what

- Bread
    - Rye, if they have it
- [ ] Soup

| Who | What |
| --- | --: |
| Noor | 3 |
| Ivo | 5 |

## How many came

```chart
type: line
title: People at lunch
Week, People
1, 4
2, 7
```

> [!NOTE]
> Bring a cup."""


@dataclass(frozen=True)
class FormCase:
    """A form, a text that makes one of everything it has, and a small change.

    `old` is in the text once, and `new` in its place changes one part alone.
    `more` is text that can stand beside a part.
    """

    form: ArtifactForm
    text: str
    old: str
    new: str
    more: str


CASES: dict[str, Callable[[], FormCase]] = {
    "document": lambda: FormCase(
        MarkdownDocuments(), DOCUMENT, "Rye, if they have it", "Rye or oat", "More."
    ),
    "slides": lambda: FormCase(
        SlidesForm(MadeUpLayout()),
        DECK,
        "On 9 of 10",
        "On 8 of 10",
        "<section><h1>Bake more</h1></section>",
    ),
}


def ids_from(start: int) -> NewPartId:
    """Give made-up part ids, one after another."""
    return part_ids(lambda count: f"p-{start + count:012x}")


def made(form: ArtifactForm, text: str, version: int = 1) -> ArtifactAt:
    """Give an artifact that says the text, as the store would give it."""
    head = ArtifactHead(
        artifact_id="a-00000000000a",
        type=form.type,
        title="Lunch club",
        private=False,
        outside=False,
        version=version,
        made_at="2026-12-01T10:00:00.000Z",
        changed_at="2026-12-01T10:00:00.000Z",
        deleted_at=None,
    )
    parts = form.read(text, ids_from(0))
    assert isinstance(parts, tuple), parts
    return with_edits(ArtifactAt(head, version, PLAIN, ()), parts)


def bare(at: ArtifactAt) -> list[AddPart]:
    """Give what the parts hold, without their ids and versions."""
    place = {part.part_id: number for number, part in enumerate(at.parts)}
    return [
        AddPart(
            "",
            part.kind,
            None if part.parent is None else str(place[part.parent]),
            "",
            part.body,
            "",
            part.name,
            part.settings,
        )
        for part in at.parts
    ]


def at_version(at: ArtifactAt, version: int) -> ArtifactAt:
    """Give the same artifact as a later version."""
    return replace(at, version=version)
