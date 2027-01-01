"""What an open page asks of the service: rows, a save, and that it broke."""

import base64
import dataclasses
import json
from collections.abc import Iterator
from html import unescape
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeWordReader, FakeWorkbookReader
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sqlite import SqliteArtifactLibrary, SqliteEventLog
from lamplighter.app.link import OwnParts
from lamplighter.app.link.act_runner import Plan, Written
from lamplighter.app.link.artifact_change import ChangeParts
from lamplighter.app.link.artifact_files import FileMakers, artifact_file
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.handlers import ACTS, READS
from lamplighter.app.link.pages import page_behind, page_broke, page_rows, page_save
from lamplighter.app.link.sheets import SheetParts
from lamplighter.app.page_files import PageFiles
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import artifact_parts
from lamplighter.ports import (
    ByYou,
    Failure,
    PageFault,
    ShapePart,
    SheetCalculator,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ArtifactFileParams,
    ArtifactFileReturns,
    PageBehindParams,
    PageBehindReturns,
    PageBrokeParams,
    PageRowsParams,
    PageRowsReturns,
    PageSaveParams,
    PageSaveReturns,
)
from tests.artifact_kit import ARTIFACT, World, open_world, part_id
from tests.link.test_notices import context_of
from tests.page_kit import (
    LOG,
    PAGE_PART,
    SHEET_ID,
    SHEETS,
    TRAINING,
    make_page,
    make_sheet,
)
from tests.sheet_kit import NO_EXCEL, TODAY, FailingCalculator
from tests.sqlite.helpers import run
from tests.things_kit import things_with

CALCULATOR = IronCalcCalculator(())


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    """A training log, and the sheet its rows are in."""
    opened = open_world(tmp_path)
    make_sheet(opened.store)
    make_page(opened.store, opened.library)
    yield opened
    opened.connection.close()


@pytest.fixture
def empty(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def context(world: World, calculator: SheetCalculator = CALCULATOR) -> LinkContext:
    changes = artifact_parts.ArtifactParts(
        world.store,
        world.library,
        world.comments,
        {"sheet": SHEETS},
        FakeWorkbookReader(),
        FakeWordReader(),
        NO_EXCEL,
    )
    own = OwnParts(
        [
            things_with({"artifact": ArtifactReader(world.library)}),
            ArtifactParts(world.library),
            ChangeParts(changes),
            SheetParts(calculator),
            FileMakers(
                {("page", "web_page"): PageFiles(world.library, calculator).web_page}
            ),
        ]
    )
    log = SqliteEventLog(world.connection, {}, 200_000)
    return dataclasses.replace(context_of(log), own=own)


def asked(
    world: World,
    page: str = ARTIFACT,
    version: int | None = None,
    offset: int | None = None,
    page_version: int | None = None,
) -> object:
    params = PageRowsParams(
        page=page, version=version, offset=offset, page_version=page_version
    )
    return run(page_rows(context(world), params))


def rows(world: World) -> Any:
    found = asked(world)
    assert isinstance(found, PageRowsReturns), found
    assert found.next_offset is None
    return json.loads(found.tables)["Training"]


def done(plan: Plan) -> object:
    assert isinstance(plan.way, Written)
    return run(plan.way.write())  # type: ignore[arg-type]


def save(
    world: World,
    kind: Any,
    row: str | None = None,
    cells: object = None,
    version: int = 1,
    table: str = "Training",
    request: str = "request-1",
) -> object:
    """Give what one save of a page answers, made as the act runner makes it."""
    params = PageSaveParams(
        page=ARTIFACT,
        version=version,
        kind=kind,
        table=table,
        row=row,
        cells=None if cells is None else json.dumps(cells),
        request_id=request,
    )
    return done(run(page_save(context(world), params, "mac")))


def reason(found: object) -> str:
    assert isinstance(found, Refusal), found
    return found.reason


def squat(world: World) -> str:
    return rows(world)[0]["id"]


# --- rows


def test_a_page_gets_every_row_with_plain_values_and_its_id(world: World) -> None:
    first, second = rows(world)
    row_ids = [p.part_id for p in world.now(SHEET_ID).parts if p.kind == "row"]
    assert first == {
        "id": row_ids[0],
        "Day": "2026-01-10",
        "Exercise": "Squat",
        "Weight": 60,
        "Done": True,
        "Pounds": 120,
    }
    assert (second["id"], second["Weight"], second["Done"]) == (row_ids[1], None, None)


def test_a_formula_with_no_answer_is_null(empty: World) -> None:
    make_sheet(empty.store, text=TRAINING.replace("[Weight]*2", "1/([Weight]-60)"))
    make_page(empty.store, empty.library)
    assert rows(empty)[0]["Pounds"] is None


def test_long_rows_come_in_pieces_of_one_version(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = asked(world)
    assert isinstance(whole, PageRowsReturns)
    monkeypatch.setattr("lamplighter.app.link.pages.MOST_PIECE_CHARS", 50)
    save(world, "remove", squat_id := json.loads(whole.tables)["Training"][0]["id"])
    said, offset = "", 0
    while offset is not None:
        piece = asked(world, version=1, offset=offset)
        assert isinstance(piece, PageRowsReturns) and piece.version == 1
        said, offset = said + piece.tables, piece.next_offset
    assert said == whole.tables and squat_id in said
    assert reason(asked(world, offset=10**6)) == "bad_request"


def test_only_a_page_with_a_sheet_that_is_there_has_rows(world: World) -> None:
    assert reason(asked(world, page=SHEET_ID)) == "no_such"
    assert reason(asked(world, page="a-ffffffffffff")) == "no_such"
    assert not isinstance(
        run(world.store.delete(SHEET_ID, ByYou("mac"), "you")), Failure
    )
    gone = asked(world)
    assert reason(gone) == "no_such"
    assert save(world, "add", cells={"Weight": 1}) == gone


def test_an_earlier_version_of_a_page_has_the_rows_it_was_made_for(
    world: World,
) -> None:
    before = asked(world)
    world.saved(ShapePart(PAGE_PART, 1, "", {}))
    assert reason(asked(world)) == "no_such"
    assert asked(world, page_version=1) == before
    assert reason(asked(world, page_version=9)) == "no_such"


def test_a_page_that_names_no_sheet_has_no_rows(empty: World) -> None:
    make_sheet(empty.store)
    make_page(empty.store, empty.library, "<p>Hello</p>")
    assert reason(asked(empty)) == "no_such"


def test_an_open_page_gets_and_changes_no_private_rows(empty: World) -> None:
    make_page(empty.store, empty.library)
    never = asked(empty)
    make_sheet(empty.store, asker="private_run")
    assert asked(empty) == never
    assert save(empty, "add", cells={"Exercise": "Row"}) == never
    assert empty.now(SHEET_ID).version == 1


def test_a_page_whose_sheet_can_t_be_worked_out_is_told_why(world: World) -> None:
    # A Failure of a read ends the service, and the page would ask again.
    heavy = context(world, FailingCalculator())
    behind = PageBehindParams(page=ARTIFACT, table="Training", rows=(squat(world),))
    for found in (
        run(page_rows(heavy, PageRowsParams(page=ARTIFACT))),
        run(page_behind(heavy, behind)),
        run(
            artifact_file(heavy, ArtifactFileParams(artifact=ARTIFACT, as_="web_page"))
        ),
    ):
        assert reason(found) == "not_worked_out"
        assert isinstance(found, Refusal)
        assert found.message.text == "This sheet takes too long."


def test_a_store_that_fails_while_a_page_s_file_is_made_is_a_failure(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = Failure("unavailable", "none", "The store failed.", "made_up")
    library = SqliteArtifactLibrary(world.connection)

    async def get(artifact_id: str, version: int | None = None) -> Failure:
        return failed

    monkeypatch.setattr(library, "get", get)
    base = context(world)
    things = things_with({"artifact": ArtifactReader(world.library)})
    web_page = PageFiles(library, CALCULATOR).web_page
    makers = FileMakers({("page", "web_page"): web_page})
    own = OwnParts([things, ArtifactParts(world.library), makers])
    params = ArtifactFileParams(artifact=ARTIFACT, as_="web_page")
    parts = dataclasses.replace(base, own=own)
    assert run(artifact_file(parts, params)) == failed


# --- saves


def test_a_cell_is_written_and_the_rest_of_the_row_stays(world: World) -> None:
    row = squat(world)
    found = save(world, "write", row, {"Weight": "62.5"})
    assert found == PageSaveReturns(version=2, row=row, at_pos=0)
    assert rows(world)[0] == {
        "id": row,
        "Day": "2026-01-10",
        "Exercise": "Squat",
        "Weight": 62.5,
        "Done": True,
        "Pounds": 125,
    }
    version = run(world.library.versions(SHEET_ID))
    assert isinstance(version, tuple)
    assert next(v for v in version if v.version == 2).by == ByYou("mac")


def test_a_row_is_added_last_and_its_id_is_given(world: World) -> None:
    found = save(world, "add", cells={"Day": "2026-01-12", "Exercise": "Squat"})
    assert isinstance(found, PageSaveReturns)
    assert [row["id"] for row in rows(world)][2:] == [found.row]
    assert rows(world)[2]["Day"] == "2026-01-12"


def test_a_row_is_taken_out(world: World) -> None:
    row = squat(world)
    assert save(world, "remove", row) == PageSaveReturns(version=2, row=row, at_pos=0)
    assert [each["Exercise"] for each in rows(world)] == ["Row"]


def test_the_same_request_again_saves_once(world: World) -> None:
    cells = {"Day": "2026-01-12", "Exercise": "Squat"}
    first = save(world, "add", cells=cells)
    assert save(world, "add", cells=cells) == first
    assert len(rows(world)) == 3


def test_what_says_the_same_makes_no_version(world: World) -> None:
    row = squat(world)
    found = save(world, "write", row, {"Weight": 60})
    assert found == PageSaveReturns(version=1, row=row, at_pos=0)
    assert world.now(SHEET_ID).version == 1


def test_adding_a_row_that_is_there_writes_over_nothing(world: World) -> None:
    before = rows(world)
    found = save(
        world, "add", cells={"Day": "2026-01-10", "Exercise": "Squat", "Weight": 1}
    )
    assert reason(found) == "bad_change"
    assert rows(world) == before


def test_a_cell_changed_since_the_page_read_it_is_not_written_over(
    world: World,
) -> None:
    row = squat(world)
    save(world, "write", row, {"Weight": 70}, request="other")
    assert reason(save(world, "write", row, {"Weight": 80})) == "changed_since_shown"
    assert reason(save(world, "remove", row)) == "changed_since_shown"
    # Another cell of the same row is nobody's loss.
    assert isinstance(save(world, "write", row, {"Done": False}), PageSaveReturns)
    assert (rows(world)[0]["Weight"], rows(world)[0]["Done"]) == (70, False)


@pytest.mark.parametrize(
    ("kind", "row", "cells", "table", "why"),
    [
        ("write", "squat", {"Wieght": 1}, "Training", 'no column "Wieght"'),
        ("write", "squat", {"Pounds": 1}, "Training", "is worked out"),
        ("write", "squat", {"Weight": "heavy"}, "Training", "is no number"),
        ("write", "squat", {}, "Training", "nothing to save"),
        ("write", part_id(1), {"name": "Mine"}, "Training", "no such row"),
        ("write", part_id(4), {"formula": "=1"}, "Training", "no such row"),
        ("remove", part_id(1), None, "Training", "no such row"),
        ("add", None, {"_from": {"email": "x"}}, "Training", 'no column "_from"'),
        ("add", None, {"Weight": 1}, "training", 'The sheet has "Training"'),
    ],
)
def test_a_page_changes_rows_alone_and_is_told_why_not(
    world: World, kind: str, row: str | None, cells: object, table: str, why: str
) -> None:
    row = squat(world) if row == "squat" else row
    found = save(world, kind, row, cells, table=table)
    assert isinstance(found, Refusal) and found.reason == "bad_change"
    assert why in found.message.text
    assert world.now(SHEET_ID).version == 1


def test_a_save_that_is_no_row_or_no_object_is_a_bad_request(world: World) -> None:
    assert reason(save(world, "write", None, {"Weight": 1})) == "bad_request"
    assert reason(save(world, "add", cells=[1])) == "bad_request"
    assert reason(save(world, "add")) == "bad_request"


def test_a_private_page_s_words_make_the_sheet_private(empty: World) -> None:
    make_sheet(empty.store)
    make_page(empty.store, empty.library, asker="private_run", outside=True)
    save(empty, "add", cells={"Exercise": "Row"})
    head = empty.now(SHEET_ID).head
    assert head.private and head.outside


def test_an_open_page_leaves_the_sheet_s_marks_as_they_are(world: World) -> None:
    save(world, "add", cells={"Exercise": "Row"})
    head = world.now(SHEET_ID).head
    assert not head.private and not head.outside


# --- how it broke


def test_how_a_page_broke_is_kept_without_what_the_error_said(world: World) -> None:
    here = context(world)

    def broke(version: int, error: str, line: int = 14) -> object:
        params = PageBrokeParams(
            page=ARTIFACT,
            version=version,
            kind="stopped",
            line=line,
            error=error,
            request_id="request-1",
        )
        return done(run(page_broke(here, params, "mac")))

    assert not isinstance(broke(1, "Noor owes 40"), Refusal | Failure)
    kept = here.own.get(ChangeParts).artifacts.page_breaks
    assert kept.of(ARTIFACT, 1, None) == (PageFault("stopped", 14, "Error"),)
    broke(1, "TypeError", line=-1)
    assert kept.of(ARTIFACT, 1, None)[1] == PageFault("stopped", None, "TypeError")
    assert reason(broke(7, "TypeError")) == "no_such"
    assert kept.of(ARTIFACT, 7, None) == ()


# --- what is behind a number


def behind(world: World, table: str, *named: str) -> object:
    params = PageBehindParams(page=ARTIFACT, table=table, rows=named)
    return run(page_behind(context(world), params))


def test_the_rows_of_a_number_are_as_the_sheet_shows_them(world: World) -> None:
    first, second = (row["id"] for row in rows(world))
    found = behind(world, "Training", second, first, "p-00000000ffff", second)
    assert isinstance(found, PageBehindReturns), found
    assert (found.sheet, found.title, found.count) == (SHEET_ID, "Training", 2)
    assert found.columns == ("Day", "Exercise", "Weight", "Done", "Pounds")
    # In the table's order, and worked out, whatever the page said of them.
    assert [row.part for row in found.rows] == [first, second]
    assert found.rows[0].cells == ("January 10", "Squat", "60", "Yes", "120")
    only = behind(world, "Training", second)
    assert isinstance(only, PageBehindReturns), only
    assert ([row.part for row in only.rows], only.count) == ([second], 1)


def test_a_number_of_many_rows_gives_the_first_and_says_how_many(empty: World) -> None:
    days = ", ".join(
        f'{{"Day": "2026-01-10", "Exercise": "Lift {n}"}}' for n in range(60)
    )
    head, _ = TRAINING.split('"rows": [')
    make_sheet(empty.store, text=f'{head}"rows": [{days}]}}')
    make_page(empty.store, empty.library)
    named = [row["id"] for row in rows(empty)]
    found = behind(empty, "Training", *named)
    assert isinstance(found, PageBehindReturns), found
    assert (len(found.rows), found.count) == (50, 60)


def test_nothing_is_behind_a_number_of_another_sheet(empty: World) -> None:
    make_sheet(empty.store, asker="private_run")
    make_page(empty.store, empty.library)
    assert reason(behind(empty, "Training")) == "no_such"


def test_a_table_that_is_not_there_has_nothing_behind_it(world: World) -> None:
    assert reason(behind(world, "Running")) == "no_such"


# --- the web page


def web_page(world: World) -> str:
    params = ArtifactFileParams(artifact=ARTIFACT, as_="web_page")
    found = run(artifact_file(context(world), params))
    assert isinstance(found, ArtifactFileReturns), found
    assert found.name == "Training log.html"
    return base64.b64decode(found.base64).decode("utf-8")


def test_a_web_page_has_the_rows_in_it_and_runs_in_a_closed_frame(
    world: World,
) -> None:
    file = web_page(world)
    assert file.count("<iframe") == 1 and 'sandbox="allow-scripts"' in file
    assert "&quot;Exercise&quot;: &quot;Squat&quot;" in file
    # A page finds here all it finds in the app.
    for name in ("rows", "save", "add", "remove", "behind", "ask", "act", "onChange"):
        assert f"{name}: " in file
    assert "get today()" in file
    # The policy stands in front of everything the page wrote.
    assert file.count("default-src 'none'") == 1
    assert file.index("default-src &#x27;none&#x27;") < file.index("What I lifted")


def test_a_web_page_loses_direct_connections_before_the_page_runs(
    world: World,
) -> None:
    file = unescape(web_page(world))
    page = file.index("What I lifted")
    for closed in (
        "(webkit|moz)?RTC",
        "iframe, frame, object",
        "clonable: false",
        "/HTML|unsafe/i",
    ):
        assert file.index(closed) < page
    # Without this the browser never asks before a move to a script's address.
    assert file.index("require-trusted-types-for 'script'") < page
    # A browser that can't ask runs nothing of the page.
    assert file.index("script-src 'none'") < page


def test_a_web_page_has_no_part_that_can_t_be_looked_into(empty: World) -> None:
    text = '<p>Lifts</p><div><template ShadowRootMode="closed">x</template></div>'
    make_sheet(empty.store)
    make_page(empty.store, empty.library, text)
    file = unescape(web_page(empty))
    assert "shadowrootmode" not in file.lower() and 'data-closed="closed"' in file


def test_a_row_can_t_end_the_script_it_is_in(empty: World) -> None:
    make_sheet(empty.store, text=TRAINING.replace("Squat", "</script><b>"))
    make_page(empty.store, empty.library)
    file = web_page(empty)
    assert "\\u003c/script&gt;\\u003cb&gt;" in file


def test_a_title_is_words_and_no_part_of_the_file(empty: World) -> None:
    make_page(empty.store, empty.library, title="</title><script>")
    file = run(PageFiles(empty.library, CALCULATOR).web_page(empty.now(), TODAY))
    assert isinstance(file, bytes) and b"</title><script>" not in file


def test_a_web_page_of_an_open_page_holds_no_private_rows(empty: World) -> None:
    make_sheet(empty.store, asker="private_run")
    make_page(empty.store, empty.library, LOG)
    assert "Squat" not in web_page(empty)


def test_the_app_can_ask_for_all_of_it() -> None:
    assert {"page.rows", "page.behind"} <= READS.keys()
    assert {"page.save", "page.broke"} <= ACTS.keys()
