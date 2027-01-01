"""What a page is made of, and what a model is told of one."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import get_args

import pytest

from lamplighter.adapters.page_form.form import MOST_PAGE_CHARS
from lamplighter.adapters.page_form.how_to import told
from lamplighter.adapters.page_form.page_text import read_page
from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.core.page_rows import sheet_named
from lamplighter.ports import (
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    ByYou,
    Failure,
    PageFault,
    PageFaultKind,
    ShapePart,
    Unreadable,
    WritePart,
)
from tests.artifact_forms import made
from tests.artifact_kit import ARTIFACT, World, open_world
from tests.page_kit import (
    LOG,
    PAGE_PART,
    SHEET_ID,
    TRAINING,
    MadeUpTrial,
    make_page,
    make_sheet,
    page_form,
)
from tests.sqlite.helpers import run

CLOSED = Failure(kind="unavailable", effect="none", message="No app.", source="test")


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def the_part(world: World, html: str = LOG) -> ArtifactPart:
    return made(page_form(world.library), html).parts[0]


def problems(world: World, html: str) -> str:
    found = page_form(world.library).read(html, lambda: PAGE_PART)
    assert isinstance(found, Unreadable), found
    return "\n".join(found.problems)


def faults(world: World, trial: MadeUpTrial | None = None) -> str | Failure:
    """Give what is wrong with the page as saved, as one text."""
    found = run(page_form(world.library, trial).faults(world.now()))
    return found if isinstance(found, Failure) else "\n".join(found)


def test_a_page_is_one_part_that_holds_its_file_as_it_was_written(world: World) -> None:
    part = the_part(world)
    assert (part.kind, part.body) == ("page", {"html": LOG})
    assert sheet_named([part]) == SHEET_ID
    assert sheet_named([the_part(world, "<p>Hello</p>")]) is None


def test_a_file_between_marks_for_code_loses_them(world: World) -> None:
    assert the_part(world, "```html\n<p>Hello</p>\n```\n").body == {
        "html": "<p>Hello</p>"
    }


def test_a_search_finds_what_the_page_says_and_not_its_script() -> None:
    page = read_page(LOG + "<template><p>A row</p></template>")
    assert page.words == "What I lifted"
    assert page.title == "Training log"


@pytest.mark.parametrize(
    ("html", "why"),
    [
        ("Just some words.", "That is no HTML."),
        ("<p>" + "x" * MOST_PAGE_CHARS, "45,000 is the most"),
        # Its length is told first, so nobody looked through it.
        ("x" * (MOST_PAGE_CHARS + 1), "45,000 is the most"),
        ('<meta name="rows" content="Training">', 'says "Training"'),
        ('<meta name="rows" content="">', 'says ""'),
        (
            f'<meta name="rows" content="{SHEET_ID}">'
            '<meta name="rows" content="a-00000000000c">',
            "names one sheet",
        ),
    ],
)
def test_a_text_that_can_t_be_a_page_is_refused_with_the_reason(
    world: World, html: str, why: str
) -> None:
    assert why in problems(world, html)


def test_another_sheet_is_saved_with_the_new_text(world: World) -> None:
    form, other = page_form(world.library), LOG.replace(SHEET_ID, "a-00000000000c")
    at = made(form, LOG, version=4)
    edits = asyncio.run(form.rewrite(at, form.scope(at, None), other, lambda: ""))
    assert isinstance(edits, tuple)
    write, shape = edits
    assert isinstance(write, WritePart) and write.body == {"html": other}
    assert isinstance(shape, ShapePart)
    assert shape.settings == {"rows_in": "a-00000000000c"}
    assert write.read_at == shape.read_at == 4


@pytest.mark.parametrize(
    "piece",
    [
        "<h1>What we lifted</h1>",
        "```html\n<h1>What we lifted</h1>\n```",
        "<body></body>",
    ],
)
def test_a_piece_never_takes_the_place_of_a_whole_file(
    world: World, piece: str
) -> None:
    refused = rewritten(world, LOG, piece)
    assert isinstance(refused, Unreadable)
    assert "only a piece of the page" in refused.problems[0]


@pytest.mark.parametrize(
    ("now", "text"),
    [
        # A page may be made small, if what is sent is a file.
        (LOG, "<HTML><h1>Nothing yet</h1></HTML>"),
        (LOG, "<!DOCTYPE html><h1>Nothing yet</h1>"),
        ("<p>Hello</p>", "<p>Bye</p>"),
    ],
)
def test_a_page_written_anew_is_taken(world: World, now: str, text: str) -> None:
    edits = rewritten(world, now, text)
    assert isinstance(edits, tuple)
    assert isinstance(edits[0], WritePart) and edits[0].body == {"html": text}


def rewritten(
    world: World, now: str, text: str
) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
    """Give what the form answers when a page that reads `now` is to say `text`."""
    form = page_form(world.library)
    at = made(form, now)
    return asyncio.run(form.rewrite(at, form.scope(at, None), text, lambda: ""))


# --- what is wrong with it


def test_a_page_whose_sheet_is_there_has_no_faults_and_was_tried(world: World) -> None:
    make_sheet(world.store)
    make_page(world.store, world.library)
    trial = MadeUpTrial()
    assert faults(world, trial) == ""
    assert trial.tried == [("a-00000000000a", 1, None)]


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ('<script src="https://cdn.example/chart.js"></script>', "from an address"),
        ('<img src="//pics.example/a.png">', "from an address"),
        ('<svg><image xlink:href="https://pics.example/a"/></svg>', "from an address"),
        ("<style>@import 'https://fonts.example/a.css'</style>", "from an address"),
        ('<p style="background: url(https://pics.example/a)">', "from an address"),
        ('<a href="https://shop.example">Shop</a>', "a pressed link opens nothing"),
        ("<script>fetch('/rows')</script>", "fetch() reaches nothing"),
        ("<script>const s = new WebSocket(a)</script>", "WebSocket reaches nothing"),
        ("<script>localStorage.setItem('a', 1)</script>", "localStorage keeps nothing"),
        ('<button onclick="if (confirm(1)) go()">Go</button>', "confirm() asks"),
        ("<script>a = new Date().toISOString()</script>", "Use lamplighter.today"),
        (
            "<script>const now = new Date(); go(now.toISOString())</script>",
            "Use lamplighter.today",
        ),
        (
            '<script>go(new Date("2026-12-27").toDateString())</script>',
            "the day before",
        ),
        (
            r'<script>go(miles.toString().replace(/\.?0+$/, ""))</script>',
            "makes 1 of 10",
        ),
        ('<script>go(String(miles).replace(/0+$/, ""))</script>', "makes 1 of 10"),
        ("<script>new Date(row.Day).toLocaleDateString()</script>", "the day before"),
        (
            "<script>const d = new Date(lamplighter.today); go(d.getDay())</script>",
            "the day before",
        ),
        (
            "<script>const d = new Date(row['Date']);"
            " d.toLocaleDateString('en-US', {weekday: 'short'})</script>",
            "the day before",
        ),
    ],
)
def test_what_can_t_work_is_told_with_its_line(
    world: World, line: str, why: str
) -> None:
    make_page(world.store, world.library, f"<h1>Shop</h1>\n<p>One</p>\n{line}")
    said = faults(world)
    assert isinstance(said, str)
    assert why in said and said.startswith("Line 3: ")


def test_what_works_is_not_taken_for_a_fault(world: World) -> None:
    fine = r"""\
<a href="#top">Up</a>
<a href="javascript:void(0)" onclick="go()">Go</a>
<img src="data:image/png;base64,AAAA">
<svg><use href="#dot"/></svg>
<style>p { background: url(data:image/png;base64,AAAA) }</style>
<script>
// fetch() can't be used here
function confirm(what) { ask(what) }
const list = { fetch() {} }
list.fetch(); prefetch(1)
const day = new Date(lamplighter.today)
go(day.toISOString(), new Date(row.Day).toISOString())
go(day.getUTCDay(), day.toLocaleDateString("en-US", {timeZone: "UTC"}))
go(new Date(row.Day).toLocaleDateString("en-US", inUtc), new Date().toDateString())
go(new Date(row.Day + "T12:00").getDay(), new Date(2026, 0, 12).toDateString())
let some = new Date(row.Day); some = new Date(2026, 0, 12); go(some.getDate())
go(miles.toFixed(2).replace(/\.?0+$/, ""), String(miles).replace(/\.0+$/, ""))
let one = new Date(); one = new Date(row.Day); go(one.toISOString())
</script>
<p>See https://shop.example, and don't call fetch() here.</p>"""
    make_page(world.store, world.library, fine)
    assert faults(world) == ""


def test_a_table_the_sheet_doesn_t_have_is_told_with_those_it_has(world: World) -> None:
    make_sheet(world.store)
    make_page(world.store, world.library, LOG.replace('rows("Tr', 'rows("tr'))
    assert faults(world) == (
        'Line 13: the sheet has no table "training". It has "Training".'
    )


@pytest.mark.parametrize("element", ["list", 'document.getElementById("list")'])
def test_a_table_named_behind_a_number_is_looked_at_too(
    world: World, element: str
) -> None:
    make_sheet(world.store)
    call = f'<script>\nlamplighter.behind({element}, "Runs", [])\n</script>'
    make_page(world.store, world.library, LOG.replace("<ul", f"{call}<ul"))
    said = faults(world)
    assert isinstance(said, str) and said.startswith("Line 11: ")
    assert 'has no table "Runs"' in said


@pytest.mark.parametrize(
    ("call", "why"),
    [
        (
            'add("Training", {Day: day(1, {a: 2}), "Exercise": `a, b: c`, Note: x})',
            'There is no column "Note". The columns are "Day", "Done", "Exercise",'
            ' "Weight".',
        ),
        ('save("Training", at(rows, "{"), {\n Pounds: 3 })', '"Pounds" is worked out'),
        ("add('Training', {Weight})", None),
        ("add('Training', {Weight: most({a: 1, Note: 2})})", None),
        ("save('Training', of({Note: 1}), {Weight: 2})", None),
        ("add('Training', {[name]: 1, ...more, 'Done': true})", None),
        ("add('Training', {Weight: 'it\\'s, Note: 1'})", None),
        ("add('Training', cells); go({Note: 1})", None),
        ("remove('Training', {Note: 1})", None),
        ("add('Training', {Weight", None),
        ("add('Training', {Weight: '", None),
    ],
)
def test_a_column_that_can_t_be_saved_is_told_with_its_line(
    world: World, call: str, why: str | None
) -> None:
    make_sheet(world.store)
    script = f"<p>One</p>\n<script>\n// {{\nlamplighter.{call}\n</script>"
    make_page(world.store, world.library, LOG.replace("<ul", f"{script}<ul"))
    said = faults(world)
    assert isinstance(said, str)
    if why is None:
        assert said == ""
    else:
        assert said.startswith("Line 13: this can't be saved. ") and why in said


def test_names_from_outside_are_not_said_to_a_chat_that_has_none(world: World) -> None:
    make_sheet(world.store, outside=True)
    asking = LOG.replace('rows("Tr', 'rows("tr')
    make_page(world.store, world.library, asking)
    assert faults(world) == (
        'Line 13: the sheet has no table "training". Read the sheet for its names.'
    )


def test_a_column_from_outside_is_not_said_either(world: World) -> None:
    make_sheet(world.store, outside=True)
    saves = "lamplighter.add('Training', {Note: 1})\ndraw()"
    make_page(world.store, world.library, LOG.replace("\ndraw()", f"\n{saves}"))
    said = faults(world)
    assert isinstance(said, str)
    assert "Read the sheet for its names." in said and "Exercise" not in said


def test_a_page_that_asks_for_rows_must_name_a_sheet(world: World) -> None:
    make_page(world.store, world.library, LOG.replace('name="rows"', 'name="row"'))
    said = faults(world)
    assert isinstance(said, str) and "names no sheet" in said


def test_a_column_named_as_the_row_s_own_id_is_told(world: World) -> None:
    make_sheet(world.store, text=TRAINING.replace("Weight", "id"))
    make_page(world.store, world.library)
    said = faults(world)
    assert isinstance(said, str) and "has a column named id" in said


def test_a_private_sheet_looks_to_an_open_page_as_if_it_was_never_made(
    world: World,
) -> None:
    make_page(world.store, world.library)
    never = faults(world)
    assert isinstance(never, str) and f"No sheet has the id {SHEET_ID}" in never
    make_sheet(world.store, asker="private_run")
    assert faults(world) == never


def test_a_deleted_sheet_holds_no_rows(world: World) -> None:
    make_sheet(world.store)
    make_page(world.store, world.library)
    run(world.store.delete(SHEET_ID, ByYou("mac"), "you"))
    deleted = faults(world)
    assert isinstance(deleted, str) and "No sheet has the id" in deleted


def test_a_page_can_t_name_what_is_no_sheet(world: World) -> None:
    make_page(world.store, world.library, LOG.replace(SHEET_ID, ARTIFACT))
    said = faults(world)
    assert isinstance(said, str) and f"No sheet has the id {ARTIFACT}" in said


def test_a_private_page_may_have_its_rows_in_a_private_sheet(world: World) -> None:
    make_sheet(world.store, asker="private_run")
    make_page(world.store, world.library, asker="private_run")
    assert faults(world) == ""


def test_with_no_app_to_try_it_a_page_is_not_checked_but_its_text_still_is(
    world: World,
) -> None:
    make_page(world.store, world.library, "<p>One</p>")
    assert faults(world, MadeUpTrial(CLOSED)) == CLOSED
    form = page_form(world.library, MadeUpTrial(CLOSED))
    at = made(form, "<script>alert(1)</script>")
    assert asyncio.run(form.faults(at)) == (
        "Line 1: alert() shows nothing here. Write it on the page.",
    )


@pytest.mark.parametrize(
    ("fault", "said"),
    [
        (
            PageFault("stopped", 9, "TypeError"),
            "Line 9: the script stopped when it opens (TypeError)."
            " The line is: <h1>What I lifted</h1>",
        ),
        (PageFault("stopped", 900), "The script stopped when it opens (Error)."),
        (
            PageFault("rows_not_asked"),
            "The page asked for no rows when it opens, so it shows none. onChange"
            " doesn't call its function then: call it once yourself.",
        ),
        (
            PageFault("saved_by_itself"),
            "The page tried to save a row when it opens, and nothing was saved. Put the"
            " rows it starts with in the sheet, and save only what the user presses or"
            " types.",
        ),
        (PageFault("empty"), "The page shows nothing when it opens."),
    ],
)
def test_what_goes_wrong_as_it_opens_is_told_with_the_line_s_own_text(
    world: World, fault: PageFault, said: str
) -> None:
    make_sheet(world.store)
    make_page(world.store, world.library)
    assert faults(world, MadeUpTrial((fault,))) == said


def test_what_broke_while_it_was_used_is_read_with_the_page(world: World) -> None:
    make_page(world.store, world.library, "<p>One</p>\n<script>\ngo()\n</script>")
    at: ArtifactAt = world.now()
    fine = run(page_form(world.library).shown(at, None))
    assert fine == f"{PAGE_PART}\n<p>One</p>\n<script>\ngo()\n</script>"
    broken = [PageFault("stopped", 3, "ReferenceError")]
    said = run(page_form(world.library, broken=broken).shown(at, None))
    assert isinstance(said, str) and isinstance(fine, str) and said.startswith(fine)
    assert "Line 3: the script stopped when it was used (ReferenceError)." in said


class _BrokenLibrary(SqliteArtifactLibrary):
    async def get(self, artifact_id: str) -> Failure:
        del artifact_id
        return CLOSED


def test_what_the_library_can_t_read_is_a_failure(world: World) -> None:
    make_page(world.store, world.library)
    broken = page_form(_BrokenLibrary(world.connection))
    assert run(broken.faults(world.now())) == CLOSED


def test_every_fault_of_a_page_has_its_words() -> None:
    kinds: tuple[PageFaultKind, ...] = get_args(PageFaultKind.__value__)
    said = {told(PageFault(kind), "", "it opens") for kind in kinds}
    assert len(said) == len(kinds)
