"""A made-up page and its sheet, and a trial that says what it is told to."""

import asyncio
import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass, field

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.page_form import PageForm
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.core.artifact_changes import part_ids
from lamplighter.core.artifact_tabs import Tab, tab_part, with_first_tab
from lamplighter.ports import (
    LAST,
    ArtifactLibrary,
    ArtifactStore,
    ArtifactType,
    Asker,
    ChangedBy,
    Failure,
    NewArtifact,
    PageFault,
)
from tests.artifact_kit import ARTIFACT, YOU, World, change, done, new, part_id
from tests.sheet_kit import TODAY
from tests.sqlite.helpers import run

SHEET_ID = "a-00000000000b"
PAGE_PART, TABLE_PART = part_id(500), part_id(1)
TRAINING = """{"name": "Training", "columns": [
  {"name": "Day", "type": "date", "key": true},
  {"name": "Exercise", "type": "text", "key": true},
  {"name": "Weight", "type": "number"},
  {"name": "Done", "type": "tick"},
  {"name": "Pounds", "type": "number", "formula": "=[Weight]*2"}],
 "rows": [
  {"Day": "2026-01-10", "Exercise": "Squat", "Weight": 60, "Done": true},
  {"Day": "2026-01-10", "Exercise": "Row"}]}"""
LOG = f"""\
<!doctype html>
<html>
<head>
<title>Training log</title>
<meta name="rows" content="{SHEET_ID}">
<style>h1 {{ color: teal }}</style>
</head>
<body>
<h1>What I lifted</h1>
<ul id="list"></ul>
<script>
async function draw() {{
  const rows = await lamplighter.rows("Training")
  list.replaceChildren(...rows.map(row => {{
    const item = document.createElement("li")
    item.textContent = row.Exercise
    return item
  }}))
}}
lamplighter.onChange(draw)
draw()
</script>
</body>
</html>"""
SHEETS = SheetForm(IronCalcCalculator(()), lambda: TODAY)


@dataclass
class MadeUpTrial:
    """A trial that gives the same answer for every page, and keeps what it tried."""

    answer: tuple[PageFault, ...] | Failure = ()
    tried: list[tuple[str, int, str | None]] = field(
        default_factory=list[tuple[str, int, str | None]]
    )

    async def try_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> tuple[PageFault, ...] | Failure:
        """Give the answer."""
        self.tried.append((artifact_id, version, tab))
        return self.answer


def page_form(
    library: ArtifactLibrary,
    trial: MadeUpTrial | None = None,
    broken: Sequence[PageFault] = (),
) -> PageForm:
    """Give the form of pages, with nothing wrong unless the test says so."""
    return PageForm(
        library, trial or MadeUpTrial(), lambda artifact_id, version, tab: tuple(broken)
    )


def make_sheet(
    store: ArtifactStore,
    asker: Asker = "you",
    text: str = TRAINING,
    outside: bool = False,
    by: ChangedBy = YOU,
) -> None:
    """Make the sheet the page names."""
    parts = SHEETS.read(text, part_ids(part_id))
    assert isinstance(parts, tuple), parts
    made = new(*parts, artifact_id=SHEET_ID)
    _saved(
        store,
        dataclasses.replace(
            made, type="sheet", title="Training", asker=asker, outside=outside, by=by
        ),
    )


def make_page(
    store: ArtifactStore,
    library: ArtifactLibrary,
    html: str = LOG,
    asker: Asker = "you",
    outside: bool = False,
    title: str = "Training log",
    artifact_id: str = ARTIFACT,
    by: ChangedBy = YOU,
) -> None:
    """Make a page with this text."""
    parts = page_form(library).read(html, lambda: PAGE_PART)
    assert isinstance(parts, tuple), parts
    made = new(*parts, artifact_id=artifact_id)
    _saved(
        store,
        dataclasses.replace(
            made, type="page", title=title, asker=asker, outside=outside, by=by
        ),
    )


def _saved(store: ArtifactStore, made: NewArtifact) -> None:
    assert not isinstance(asyncio.run(store.make(made)), Failure)


def add_a_tab(
    world: World, artifact_id: str = SHEET_ID, kind: ArtifactType = "document"
) -> None:
    """Add a tab with nothing in it, as you do in the app. What was there gets one."""
    at, ids = world.now(artifact_id), part_ids(lambda count: part_id(900 + count))
    edits = with_first_tab(at, ids)
    world.changes += 1
    made = change(
        *edits,
        tab_part(Tab(ids(), "Notes", kind), LAST),
        change_id=f"tab-{world.changes}",
    )
    done(run(world.store.save(dataclasses.replace(made, artifact_id=artifact_id))))
