"""The reads of a sheet over the owner link, and the files made from one."""

import base64
import csv
import dataclasses
import io
import json
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pytest

from lamplighter.adapters import XlsxWorkbooks
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.link import OwnParts
from lamplighter.app.link.artifact_files import (
    MOST_PIECE_BYTES,
    FileMakers,
    artifact_file,
    file_name,
)
from lamplighter.app.link.artifacts import MOST_PIECE_CHARS, ArtifactParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.sheets import (
    SheetParts,
    owner_day,
    sheet_behind,
    sheet_choices,
    sheet_values,
)
from lamplighter.app.link.wire_artifact_files import wire_artifact_files
from lamplighter.app.link.wire_sheets import wire_sheets
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.owner import Owner
from lamplighter.app.readers import ArtifactReader
from lamplighter.app.sheet_files import SheetFiles
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.core.sheet_view import MOST_ROWS_IN_VIEW
from lamplighter.ports import (
    Failure,
    NewPartId,
    SheetCalculator,
    Unreadable,
)
from lamplighter.ports.owner_link import FRAME_BYTES, Refusal
from lamplighter.ports.owner_records import (
    ArtifactFile,
    ArtifactFileParams,
    ArtifactFileReturns,
    SheetBehindParams,
    SheetBehindReturns,
    SheetChoicesParams,
    SheetChoicesReturns,
    SheetValuesParams,
    SheetValuesReturns,
)
from tests.artifact_kit import ARTIFACT, World, change, new, open_world, part_id, text
from tests.fake_clock import FakeClock
from tests.link.settings_kit import settings_parts
from tests.link.test_notices import context_of
from tests.sheet_kit import TODAY, FailingCalculator
from tests.sqlite.helpers import run
from tests.things_kit import things_with

CALCULATOR = IronCalcCalculator(())
FORM = SheetForm(CALCULATOR, lambda: TODAY)
RECEIPTS = {
    "name": "Receipts",
    "note": "January",
    "columns": [
        {"name": "Where", "key": True},
        {"name": "Day", "type": "date"},
        {
            "name": "Amount",
            "type": "money",
            "currency": "$",
            "total": "=SUM([Amount])",
        },
        {"name": "Each", "type": "number", "formula": "=1/([Amount]-22)"},
    ],
    "numbers": [
        {
            "name": "Large",
            "type": "money",
            "currency": "$",
            "formula": '=SUMIF([Amount],">20",[Amount])',
        }
    ],
    "rows": [
        {"Where": "Alma", "Day": "2025-12-30", "Amount": 1046.5, "_from": {"web": "A"}},
        {"Where": "Taxi", "Amount": 22, "_from": {"email": "Your ride"}},
        {"Where": "Post", "Amount": 9.2},
    ],
}


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def ids() -> NewPartId:
    numbers = iter(range(1, 100_000))
    return lambda: part_id(next(numbers))


def make(world: World, sheet: object, title: str = "Receipts") -> None:
    parts = FORM.read(json.dumps(sheet), ids())
    assert not isinstance(parts, Unreadable), parts
    made = dataclasses.replace(new(*parts), type="sheet", title=title)
    assert not isinstance(run(world.store.make(made)), Failure)


def context(world: World, calculator: SheetCalculator = CALCULATOR) -> LinkContext:
    files = SheetFiles(ExcelMaker(calculator, XlsxWorkbooks()))
    makers = FileMakers({("sheet", "excel"): files.excel, ("sheet", "csv"): files.csv})
    things = things_with({"artifact": ArtifactReader(world.library)})
    return dataclasses.replace(
        context_of(SqliteEventLog(world.connection, {}, 200_000)),
        own=OwnParts(
            [things, ArtifactParts(world.library), SheetParts(calculator), makers]
        ),
    )


def values(world: World, version: int | None = None) -> Any:
    """Give the tables as the app joins them from their pieces."""
    said, offset = "", None
    while True:
        params = SheetValuesParams(artifact=ARTIFACT, version=version, offset=offset)
        found = run(sheet_values(context(world), params))
        assert isinstance(found, SheetValuesReturns), found
        said, offset = said + found.tables, found.next_offset
        if offset is None:
            return json.loads(said)


def behind(world: World, part: str) -> SheetBehindReturns | Refusal | Failure:
    params = SheetBehindParams(artifact=ARTIFACT, part=part)
    return run(sheet_behind(context(world), params))


def file_piece(
    world: World, kind: ArtifactFile, offset: int | None = None
) -> ArtifactFileReturns | Refusal | Failure:
    params = ArtifactFileParams(artifact=ARTIFACT, as_=kind, offset=offset)
    return run(artifact_file(context(world), params))


def refused(found: object) -> str | None:
    assert isinstance(found, Refusal), found
    return found.reason


def the(world: World, name: str) -> str:
    return next(part.part_id for part in world.now().parts if part.name == name)


def test_a_sheet_comes_with_every_value_as_it_is_read(world: World) -> None:
    make(world, RECEIPTS)
    (table,) = values(world)
    assert (table["name"], table["note"], table["rows_left"]) == (
        "Receipts",
        "January",
        0,
    )
    columns = table["columns"]
    assert columns[2] == {
        "id": the(world, "Amount"),
        "name": "Amount",
        "type": "money",
        "choices": [],
        "right": True,
        "worked": False,
        "total": {"text": "$1,077.70"},
        "filter": None,
    }
    assert table["numbers"] == [
        {"id": the(world, "Large"), "name": "Large", "value": {"text": "$1,068.50"}}
    ]
    rows = table["rows"]
    first = rows[0]["cells"]
    assert first[0] == {"text": "Alma"}
    assert first[1] == {"text": "December 30, 2025", "day": "2025-12-30"}
    assert rows[1]["cells"][2:] == [
        {"text": "22.00"},
        {"text": "Divides by zero", "wrong": True},
    ]


def test_a_sheet_comes_with_what_its_colors_mean_and_the_color_of_each_row(
    world: World,
) -> None:
    large = {"name": "Over 20", "color": "red", "formula": "=[Amount]>20"}
    sheet: dict[str, Any] = json.loads(json.dumps(RECEIPTS))
    sheet["marks"] = [large]
    sheet["rows"][1]["_mark"] = "none"
    sheet["rows"][2]["_mark"] = "blue"
    make(world, sheet)
    (table,) = values(world)
    assert table["marks"] == [
        {"id": the(world, "Over 20"), "name": "Over 20", "color": "red"}
    ]
    assert [(row["mark"], row["own_mark"]) for row in table["rows"]] == [
        ("red", False),
        (None, True),
        ("blue", True),
    ]


def test_a_large_sheet_comes_in_pieces_and_says_what_is_left(world: World) -> None:
    rows = [{"N": f"Row {n}"} for n in range(MOST_ROWS_IN_VIEW + 3)]
    make(world, {"name": "Long", "columns": ["N"], "rows": rows})
    params = SheetValuesParams(artifact=ARTIFACT)
    first = run(sheet_values(context(world), params))
    assert isinstance(first, SheetValuesReturns)
    assert len(first.tables) == MOST_PIECE_CHARS and first.next_offset is not None
    (table,) = values(world)
    shown = table["rows"]
    assert (len(shown), table["rows_left"]) == (MOST_ROWS_IN_VIEW, 3)
    outside = dataclasses.replace(params, offset=10**9)
    assert refused(run(sheet_values(context(world), outside))) == "bad_request"


def test_a_number_says_which_rows_it_counts_and_where_they_came_from(
    world: World,
) -> None:
    make(world, RECEIPTS)
    found = behind(world, the(world, "Large"))
    assert isinstance(found, SheetBehindReturns)
    assert (found.name, found.shown) == ("Large", "$1,068.50")
    (part,) = found.parts
    assert part.count == 2 and [row.cells[-1] for row in part.rows] == [
        "1,046.50",
        "22.00",
    ]
    assert {(each.kind, each.count, each.titles) for each in found.came_from} == {
        ("web", 1, ("A",)),
        ("email", 1, ("Your ride",)),
    }
    total = behind(world, the(world, "Amount"))
    assert isinstance(total, SheetBehindReturns) and total.parts[0].count == 3
    assert refused(behind(world, "p-ffffffffffff")) == "no_such"


def test_a_filtered_sheet_has_the_rows_that_show_and_the_total_of_both(
    world: World,
) -> None:
    make(
        world,
        {
            **RECEIPTS,
            "filter": [{"column": "Amount", "from": 20}],
            "sort": {"column": "Where", "down": True},
        },
    )
    (table,) = values(world)
    assert [row["cells"][0]["text"] for row in table["rows"]] == ["Taxi", "Alma"]
    assert (table["rows_left"], table["rows_hidden"]) == (0, 1)
    amount = table["columns"][2]
    assert amount["total"] == {"text": "$1,068.50", "of": "$1,077.70"}
    assert amount["filter"] == {
        "is": None,
        "from": {"value": 20.0, "text": "$20.00"},
        "to": None,
        "during": None,
    }
    assert table["sort"] == {"column": the(world, "Where"), "down": True}
    # The total stands under the rows that show, and is about those alone.
    about = behind(world, the(world, "Amount"))
    assert isinstance(about, SheetBehindReturns)
    assert (about.shown, about.parts[0].count) == ("$1,068.50", 2)


def test_a_column_says_what_its_cells_say_to_choose_from(world: World) -> None:
    make(world, {**RECEIPTS, "filter": [{"column": "Amount", "from": 20}]})

    def choices(name: str) -> object:
        params = SheetChoicesParams(artifact=ARTIFACT, column=the(world, name))
        return run(sheet_choices(context(world), params))

    found = choices("Where")
    assert isinstance(found, SheetChoicesReturns)
    said = [(each.words, each.count, each.on) for each in found.choices]
    assert said == [("Alma", 1, True), ("Post", 0, True), ("Taxi", 1, True)]
    # Amounts are chosen by from and to.
    amounts = choices("Amount")
    assert isinstance(amounts, SheetChoicesReturns)
    assert amounts.choices == ()
    assert refused(choices("Large")) == "no_such"


def test_an_earlier_version_is_shown_as_it_was(world: World) -> None:
    make(world, RECEIPTS)
    at = world.now()
    scope = FORM.scope(at, the(world, "Amount"))
    edits = run(FORM.rewrite(at, scope, '{"set": "=1"}', ids()))
    assert isinstance(edits, tuple)
    assert not isinstance(run(world.store.save(change(*edits))), Failure)
    totals = [
        [column["total"] for column in table["columns"]]
        for version in (None, 1)
        for table in values(world, version)
    ]
    assert [each[2]["text"] for each in totals] == ["$3.00", "$1,077.70"]


def test_the_excel_file_holds_the_formulas_and_their_values(world: World) -> None:
    make(world, RECEIPTS, title="Taxi / food: January?")
    found = file_piece(world, "excel")
    assert isinstance(found, ArtifactFileReturns)
    assert found.name == "Taxi food January.xlsx"
    data = base64.b64decode(found.base64)
    assert len(data) == found.size and found.next_offset is None
    book = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    seen = [cell.value for row in book.worksheets[0] for cell in row]
    assert 1068.5 in seen and 1077.7 in seen
    again = file_piece(world, "excel")
    assert again == found


def test_more_tables_as_csv_are_a_zip_with_a_file_for_each(world: World) -> None:
    # Both names are one name once what can't stand in a file's is out.
    notes = [
        {"name": name, "columns": ["Note"], "rows": [{"Note": "Pay"}]}
        for name in ("../Stalls", "stalls:")
    ]
    make(world, {"tables": [RECEIPTS, *notes]})
    found = file_piece(world, "csv")
    assert isinstance(found, ArtifactFileReturns)
    assert found.name == "Receipts.zip"
    data = base64.b64decode(found.base64)
    with zipfile.ZipFile(io.BytesIO(data)) as files:
        assert files.namelist() == ["Receipts.csv", "Stalls.csv", "stalls 2.csv"]
        first, second = (
            list(csv.reader(io.StringIO(files.read(name).decode("utf-8-sig"))))
            for name in files.namelist()[:2]
        )
    assert first[:2] == [
        ["Where", "Day", "Amount", "Each"],
        ["Alma", "2025-12-30", "1046.5", "0.000976085895558809"],
    ]
    assert second == [["Note"], ["Pay"]]
    assert file_piece(world, "csv") == found


def test_a_file_comes_in_pieces(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    make(world, RECEIPTS)
    whole = file_piece(world, "csv")
    assert isinstance(whole, ArtifactFileReturns)
    monkeypatch.setattr("lamplighter.app.link.artifact_files.MOST_PIECE_BYTES", 40)
    data, offset = b"", 0
    while offset is not None:
        piece = file_piece(world, "csv", offset)
        assert isinstance(piece, ArtifactFileReturns)
        data, offset = data + base64.b64decode(piece.base64), piece.next_offset
    assert data == base64.b64decode(whole.base64)
    assert refused(file_piece(world, "csv", 10**6)) == "bad_request"


def test_a_piece_of_a_file_fits_one_line() -> None:
    assert len(base64.b64encode(bytes(MOST_PIECE_BYTES))) + 1_000 < FRAME_BYTES


def test_what_is_no_sheet_has_no_values_and_no_excel_file(world: World) -> None:
    world.make(text(1, "Bring a rug."))
    params = SheetValuesParams(artifact=ARTIFACT)
    assert refused(run(sheet_values(context(world), params))) == "no_such"
    assert refused(behind(world, part_id(1))) == "no_such"
    assert refused(file_piece(world, "excel")) == "no_such"
    none = dataclasses.replace(params, artifact="a-ffffffffffff")
    assert refused(run(sheet_values(context(world), none))) == "no_such"


def test_a_sheet_that_can_t_be_worked_out_opens_with_what_was_typed(
    world: World,
) -> None:
    # Two tables, and the second isn't tried: each could take as long to fail.
    make(world, {"tables": [RECEIPTS, {**RECEIPTS, "name": "More"}]})
    calculator = FailingCalculator()
    heavy = context(world, calculator)
    found = run(sheet_values(heavy, SheetValuesParams(artifact=ARTIFACT)))
    assert isinstance(found, SheetValuesReturns), found
    first, second = json.loads(found.tables)
    assert calculator.asked == 1
    for shown in (first, second):
        assert shown["why_not"] == "This sheet takes too long."
        cells = shown["rows"][0]["cells"]
        assert [cell["text"] for cell in cells[:3]] == [
            "Alma",
            "December 30, 2025",
            "1,046.50",
        ]
        missing = {"text": "Not worked out", "wrong": True}
        assert cells[3] == missing
        assert shown["columns"][2]["total"] == missing
        assert shown["numbers"][0]["value"] == missing
    assert values(world)[0]["why_not"] is None


def test_a_long_sheet_is_worked_out_once_for_all_its_pieces(world: World) -> None:
    rows = [{"Where": f"{n} " + "x" * 90, "Amount": n} for n in range(3_000)]
    make(world, {**RECEIPTS, "rows": rows})
    calculator = FailingCalculator()
    heavy = context(world, calculator)
    for times in (1, 2):
        text, offset = "", 0
        while offset is not None:
            params = SheetValuesParams(artifact=ARTIFACT, offset=offset)
            found = run(sheet_values(heavy, params))
            assert isinstance(found, SheetValuesReturns), found
            text, offset = text + found.tables, found.next_offset
        assert len(text) > 2 * MOST_PIECE_CHARS and json.loads(text)
        # Read anew, it is worked out anew: the program may run by then.
        assert calculator.asked == times


def test_a_number_or_file_that_can_t_be_worked_out_is_no_failure(
    world: World,
) -> None:
    # A Failure of a read ends the service, and the app would ask again.
    make(world, RECEIPTS)
    heavy = context(world, FailingCalculator())
    part = the(world, "Large")
    for found in (
        run(sheet_behind(heavy, SheetBehindParams(artifact=ARTIFACT, part=part))),
        run(artifact_file(heavy, ArtifactFileParams(artifact=ARTIFACT, as_="csv"))),
        run(artifact_file(heavy, ArtifactFileParams(artifact=ARTIFACT, as_="excel"))),
    ):
        assert refused(found) == "not_worked_out"
        assert isinstance(found, Refusal)
        assert found.message.text == "This sheet takes too long."


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Receipts", "Receipts.csv"),
        ("../../etc/passwd", "etc passwd.csv"),
        (".hidden", "hidden.csv"),
        ("a\u202egnp", "a gnp.csv"),
        ("...", "Untitled.csv"),
        ("x" * 300, "x" * 100 + ".csv"),
    ],
)
def test_a_file_s_name_names_no_folder(title: str, name: str) -> None:
    assert file_name(title, ".csv") == name


def test_the_app_wires_both() -> None:
    assert wire_sheets in WIRES and wire_artifact_files in WIRES


def test_today_in_a_sheet_is_the_day_in_your_own_zone(world: World) -> None:
    clock = FakeClock()
    clock.wall = datetime(2026, 1, 12, 23, 30, tzinfo=UTC)
    for zone, day in (("Asia/Tokyo", 13), ("America/Los_Angeles", 12)):
        there = dataclasses.replace(
            context(world),
            clock=clock,
            settings=settings_parts(owner=Owner(zone=zone)),
        )
        assert owner_day(there) == date(2026, 1, day)
