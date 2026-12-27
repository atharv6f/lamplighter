"""The promises of the workbook reader's port, checked on the fake and the adapter."""

import asyncio
from collections.abc import Callable

import pytest

from lamplighter.adapters import FakeWorkbookReader, fake_workbook
from lamplighter.adapters.openpyxl_workbooks import OpenpyxlReader
from lamplighter.ports import (
    MOST_WORKBOOK_BYTES,
    Failure,
    ReadCell,
    ReadWorkbook,
    WorkbookReader,
)
from tests.made_workbook import workbook

type Rows = list[list[object]]
type Made = tuple[WorkbookReader, Callable[[str, Rows], bytes]]


def _real(name: str, rows: Rows) -> bytes:
    return workbook(**{name: rows})


def _made_up(name: str, rows: Rows) -> bytes:
    return fake_workbook((name, rows))


@pytest.fixture(params=["fake", "openpyxl"])
def made(request: pytest.FixtureRequest) -> Made:
    if request.param == "fake":
        return FakeWorkbookReader(), _made_up
    return OpenpyxlReader(()), _real


def book_of(reader: WorkbookReader, data: bytes) -> ReadWorkbook:
    found = asyncio.run(reader.read(data))
    assert isinstance(found, ReadWorkbook), found
    return found


def test_every_cell_that_holds_something_is_given(made: Made) -> None:
    reader, write = made
    rows: Rows = [["Tea", "Cups"], ["Oolong", 3], [None, 2.5], ["Black", True]]
    (tab,) = book_of(reader, write("Teas", rows)).tabs
    assert tab.name == "Teas"
    assert [(cell.row, cell.column, cell.value) for cell in tab.cells] == [
        (1, 1, "Tea"),
        (1, 2, "Cups"),
        (2, 1, "Oolong"),
        (2, 2, 3),
        (3, 2, 2.5),
        (4, 1, "Black"),
        (4, 2, True),
    ]


def test_a_formula_comes_as_it_was_written_and_is_not_worked_out(made: Made) -> None:
    reader, write = made
    (tab,) = book_of(reader, write("Teas", [[2, "=A1*2"]])).tabs
    assert tab.cells[1] == ReadCell(1, 2, None, "=A1*2", "General")


def test_the_same_bytes_give_the_same_cells(made: Made) -> None:
    reader, write = made
    data = write("Teas", [["Tea"], ["Oolong"]])
    assert book_of(reader, data) == book_of(reader, data)


def test_bytes_that_are_no_workbook_are_refused(made: Made) -> None:
    reader, _ = made
    found = asyncio.run(reader.read(b"PK\x03\x04 junk"))
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_a_file_too_large_is_refused(made: Made) -> None:
    reader, _ = made
    found = asyncio.run(reader.read(b" " * (MOST_WORKBOOK_BYTES + 1)))
    assert isinstance(found, Failure) and found.kind == "too_large"
