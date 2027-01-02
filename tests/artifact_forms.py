"""A made-up artifact for each form, which the contract tests run on."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from typing import cast

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.slides import SlidesForm
from lamplighter.adapters.whiteboards import WhiteboardForm
from lamplighter.core.artifact_changes import part_ids
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_looks import PLAIN
from lamplighter.ports import (
    AddPart,
    ArtifactAt,
    ArtifactForm,
    ArtifactHead,
    ArtifactLibrary,
    NewPartId,
)
from tests.page_kit import page_form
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

WHITEBOARD = """\
{"way": "right", "boxes": [
  {"id": "b1", "text": "Order comes in", "group": "Shop"},
  {"id": "b2", "text": "In stock?", "shape": "question", "group": "Shop"},
  {"id": "b3", "text": "Pack it"},
  {"id": "b4", "text": "Order more"},
  {"id": "b5", "text": "No parcels on Sunday", "shape": "note"}],
"arrows": [
  {"from": "b1", "to": "b2"},
  {"from": "b2", "to": "b3", "text": "yes"},
  {"from": "b2", "to": "b4", "text": "no"}]}"""


SHEET = """\
{"name": "Lunch club", "note": "January",
 "columns": [
  {"name": "Day", "type": "date"},
  {"name": "Where", "type": "text", "key": true},
  {"name": "Kind", "type": "choice", "choices": ["Food", "Ride"]},
  {"name": "Paid", "type": "tick"},
  {"name": "Amount", "type": "money", "currency": "$", "total": "=SUM([Amount])"},
  {"name": "Share", "type": "percent", "decimals": 0,
   "formula": "=[Amount]/SUM([Amount])"}],
 "numbers": [{"name": "Food in all", "type": "money", "currency": "$",
              "formula": "=SUMIF([Kind],\\"Food\\",[Amount])"}],
 "rows": [
  {"Day": "2026-01-11", "Where": "Alma", "Kind": "Food", "Paid": true,
   "Amount": 30, "_from": {"email": "Bill"}},
  {"Day": "2026-01-09", "Where": "City Taxi", "Kind": "Ride", "Amount": 22.5}]}"""


# It keeps no rows, so its form looks for no sheet.
CALCULATOR = """\
<title>Split the bill</title>
<label>Bill <input id="bill" type="number" value="60"></label>
<p id="each"></p>
<script>
const show = () => { each.textContent = `Each pays ${bill.value / 4}` }
bill.oninput = show
show()
</script>"""


@dataclass(frozen=True)
class FormCase:
    """A form, a text that makes one of everything it has, and a small change.

    `old` is in the text once, and `new` in its place changes one part alone.
    `more` is text that can stand beside a part, or None when none can.
    """

    form: ArtifactForm
    text: str
    old: str
    new: str
    more: str | None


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
    "whiteboard": lambda: FormCase(
        WhiteboardForm(),
        WHITEBOARD,
        "Pack it",
        "Pack it well",
        '{"boxes": [{"id": "b6", "text": "Post it", "shape": "note"}]}',
    ),
    "sheet": lambda: FormCase(
        SheetForm(IronCalcCalculator(()), lambda: date(2026, 1, 12)),
        SHEET,
        "22.5",
        "24.5",
        '{"name": "Plan", "columns": ["Shop"], "rows": [["Alma"]]}',
    ),
    "page": lambda: FormCase(
        page_form(cast(ArtifactLibrary, None)),
        CALCULATOR,
        "Each pays",
        "Each owes",
        None,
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
        kept_here=False,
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
