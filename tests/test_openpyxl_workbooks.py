"""What real Excel files hold, and what files made to do harm come to."""

import asyncio
import io
import re
import sys
import zipfile
from datetime import date, datetime, time
from pathlib import Path

import pytest
from openpyxl import Workbook
from openpyxl.drawing.image import Image as SheetImage
from openpyxl.worksheet.table import Table
from PIL import Image

from lamplighter.adapters.openpyxl_workbooks import OpenpyxlReader, reader
from lamplighter.ports import (
    CellNote,
    Failure,
    NamedTable,
    ReadTab,
    ReadWorkbook,
)
from tests.made_workbook import flat_costs, part_of, saved, tab, with_part, workbook

SHEET = "xl/worksheets/sheet1.xml"


def read(data: bytes) -> ReadWorkbook | Failure:
    return asyncio.run(OpenpyxlReader(()).read(data))


def only_tab(data: bytes) -> ReadTab:
    found = read(data)
    assert isinstance(found, ReadWorkbook), found
    (only,) = found.tabs
    return only


def problem(data: bytes) -> object:
    found = read(data)
    assert isinstance(found, Failure), found
    return (found.detail or {}).get("problem")


def test_days_and_times_are_texts_and_only_days_say_so() -> None:
    rows = ((date(2026, 1, 31), datetime(2026, 1, 31, 9, 30), time(9, 30)),)
    cells = only_tab(workbook(Days=rows)).cells
    assert [(cell.value, cell.is_day) for cell in cells] == [
        ("2026-01-31", True),
        ("2026-01-31 09:30", True),
        ("09:30:00", False),
    ]


def test_a_formula_has_the_answer_the_file_holds_and_an_error_is_none() -> None:
    data = workbook(Teas=((2, "=A1*2", "=1/0"),))
    # openpyxl writes an empty tag in two ways, by which XML library is there.
    sheet = re.sub(r"<v ?/>|<v></v>", "<v />", part_of(data, SHEET))
    sheet = sheet.replace("<f>A1*2</f><v />", "<f>A1*2</f><v>4</v>")
    sheet = sheet.replace("<f>1/0</f><v />", "<f>1/0</f><v>#DIV/0!</v>")
    sheet = sheet.replace('<c r="C1"', '<c r="C1" t="e"')
    cells = only_tab(with_part(data, SHEET, sheet.encode())).cells
    assert [(cell.value, cell.formula) for cell in cells] == [
        (2, None),
        (4, "=A1*2"),
        (None, "=1/0"),
    ]


def test_notes_and_number_formats_come_along() -> None:
    costs = only_tab(flat_costs())
    assert costs.notes == (CellNote(5, 2, "Goes up in May"),)
    formats = {(cell.row, cell.column): cell.format for cell in costs.cells}
    assert (formats[2, 2], formats[5, 2]) == ("0%", '"$"#,##0.00')


def test_a_table_excel_knows_has_the_rows_of_its_cells() -> None:
    book = Workbook()
    lamps = tab(book, "Lamps", (("Lamp", "Price"), ("Desk", 3), ("Floor", 4), ("", 7)))
    table = Table(displayName="Lampen", ref="A1:B4", totalsRowCount=1)
    lamps.add_table(table)
    book.remove(book.worksheets[0])
    assert only_tab(saved(book)).tables == (
        NamedTable("Lampen", 2, 3, 1, ("Lamp", "Price")),
    )


def test_what_is_no_cell_is_named_and_never_opened() -> None:
    picture = io.BytesIO()
    Image.new("RGB", (2, 2)).save(picture, "PNG")
    data = with_part(flat_costs(), "xl/media/image1.png", picture.getvalue())
    data = with_part(data, "xl/vbaProject.bin", b"made-up macro")
    found = read(data)
    assert isinstance(found, ReadWorkbook), found
    assert found.not_cells == ("pictures", "macros")


def test_a_drawing_is_never_opened() -> None:
    book = Workbook()
    page = book.active
    assert page is not None
    page["A1"] = "Tea"
    picture = io.BytesIO()
    Image.new("RGB", (2, 2)).save(picture, "PNG")
    page.add_image(SheetImage(picture))
    out = io.BytesIO()
    book.save(out)
    # openpyxl would give up on the file over what the drawing says.
    broken = with_part(out.getvalue(), "xl/drawings/drawing1.xml", b"<no drawing")
    assert [cell.value for cell in only_tab(broken).cells] == ["Tea"]


def test_a_cell_far_away_and_a_joined_area_as_large_as_a_tab_take_no_time() -> None:
    data = workbook(Teas=(("Tea",),))
    sheet = part_of(data, SHEET).replace(
        "</sheetData>",
        '<row r="1048576"><c r="XFD1048576"><v>1</v></c></row></sheetData>'
        '<mergeCells count="1"><mergeCell ref="A2:XFD1048575"/></mergeCells>',
    )
    cells = only_tab(with_part(data, SHEET, sheet.encode())).cells
    assert [(cell.row, cell.column) for cell in cells] == [(1, 1), (1_048_576, 16_384)]


def test_a_small_file_that_unpacks_to_too_much_is_not_opened() -> None:
    data = with_part(workbook(Teas=(("Tea",),)), "xl/junk.xml", b" " * 200_000_001)
    assert len(data) < 1_000_000
    assert problem(data) == "too_many_cells"


def lying(data: bytes, name: str, size: int, says: int) -> bytes:
    """Give the file with a part of `size` bytes that says it has `says`."""
    long = part_of(data, name).encode().ljust(size)
    honest = with_part(data, name, long)
    real, false = (number.to_bytes(4, "little") for number in (size, says))
    assert honest.count(real) == 2, "once in front of the part, once in the list"
    return honest.replace(real, false)


# Started in front of the program, it writes down the most memory that one held.
# The tests' own process is too large to ask: a program counts from the size of
# the one that starts it.
MEASURED = """
import resource, subprocess, sys
ended = subprocess.run(sys.argv[2:])
held = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
open(sys.argv[1], "w").write(str(held if sys.platform == "darwin" else held * 1024))
sys.exit(ended.returncode)
"""


@pytest.mark.parametrize("name", [SHEET, "xl/workbook.xml", "xl/styles.xml"])
def test_a_part_that_lies_about_its_size_never_fills_the_memory(
    name: str, tmp_path: Path
) -> None:
    data = lying(workbook(Teas=(("Tea",),)), name, 500_000_003, 900)
    assert len(data) < 1_000_000
    held = tmp_path / "held"
    measured = OpenpyxlReader((sys.executable, "-c", MEASURED, str(held)))
    found = asyncio.run(measured.read(data))
    assert isinstance(found, Failure), found
    assert (found.detail or {}).get("problem") == "damaged"
    assert int(held.read_text()) < 200_000_000


@pytest.mark.parametrize("way", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_way_of_packing_excel_never_uses_is_refused(way: int) -> None:
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(workbook(Teas=(("Tea",),)))) as parts,
        zipfile.ZipFile(out, "w", way) as packed,
    ):
        for name in parts.namelist():
            packed.writestr(name, parts.read(name))
    assert problem(out.getvalue()) == "damaged"


def test_words_that_grow_without_end_are_refused() -> None:
    lines = [f'<!ENTITY a{n} "{f"&a{n - 1};" * 10}">' for n in range(1, 12)]
    bomb = f'<!DOCTYPE x [<!ENTITY a0 "tea">{"".join(lines)}]><x>&a11;</x>'
    data = with_part(workbook(Teas=(("Tea",),)), SHEET, bomb.encode())
    assert problem(data) == "damaged"


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"\xd0\xcf\x11\xe0 an old book", "old"),
        (b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le"), "locked"),
        (b"PK\x03\x04 junk", "damaged"),
        (with_part(workbook(A=((1,),)), SHEET, b"<worksheet"), "damaged"),
    ],
)
def test_a_file_that_cannot_be_read_says_why(data: bytes, why: str) -> None:
    assert problem(data) == why


def test_a_word_file_is_no_excel_file() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as parts:
        parts.writestr("word/document.xml", "<w/>")
    assert problem(out.getvalue()) == "no_workbook"


def test_more_cells_than_a_sheet_may_come_with_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(reader, "MOST_WORKBOOK_CELLS", 3)
    assert problem(workbook(Teas=((1, 2), (3, 4)))) == "too_many_cells"


def test_a_program_that_takes_too_long_is_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slow = "import signal; signal.raise_signal(signal.SIGALRM)"
    slow_reader = OpenpyxlReader(())
    monkeypatch.setattr(slow_reader, "_argv", [sys.executable, "-c", slow])
    found = asyncio.run(slow_reader.read(b"any"))
    assert isinstance(found, Failure)
    assert (found.detail or {}).get("problem") == "too_slow"


@pytest.mark.parametrize(
    "said",
    [
        "junk",
        "[]",
        '{"tabs": [[]], "not_cells": []}',
        '{"tabs": [], "not_cells": ["a virus"]}',
        '{"tabs": [{"name": "A", "cells": [[0, 1, 2, null, "", false]],'
        ' "notes": [], "tables": []}], "not_cells": []}',
        '{"problem": "none I know"}',
    ],
)
def test_what_the_program_says_is_not_taken_on_trust(
    monkeypatch: pytest.MonkeyPatch, said: str
) -> None:
    told = OpenpyxlReader(())
    monkeypatch.setattr(told, "_argv", ["printf", "%s", said])
    found = asyncio.run(told.read(b"any"))
    assert isinstance(found, Failure) and found.kind == "unavailable"
