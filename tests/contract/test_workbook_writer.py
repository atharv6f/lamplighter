"""The promises of the port that makes Excel files, read back with openpyxl."""

import asyncio
import io
import zipfile
from dataclasses import replace

import openpyxl
import pytest

from lamplighter.adapters import XlsxWorkbooks
from lamplighter.ports import (
    BookCell,
    BookColumn,
    BookFilter,
    BookStyle,
    BookTab,
    CellError,
    Failure,
    Workbook,
    WorkbookWriter,
)

STYLE = BookStyle("Georgia", 12, "#111111")
MONEY = replace(STYLE, number='"$"#,##0.00', right=True)
ROWS = (
    (BookCell("Item", STYLE), BookCell("Cost", STYLE)),
    (BookCell("=1+1", STYLE), BookCell(14.5, MONEY)),
    (BookCell("http://made-up.example", STYLE), BookCell(True, STYLE)),
    (None, BookCell(29, MONEY, "=B2*2")),
    (None, BookCell(CellError("#DIV/0!"), MONEY, "=B2/0")),
)
TAB = BookTab("Costs", (BookColumn(20, ("rope", "charts")), BookColumn(12)), ROWS, 0, 2)
BOOK = Workbook("Boat trip", (TAB,), "2026-01-11T09:00:00.000000Z")


@pytest.fixture
def writer() -> WorkbookWriter:
    return XlsxWorkbooks()


def made(writer: WorkbookWriter, book: Workbook) -> bytes:
    data = asyncio.run(writer.write(book))
    assert isinstance(data, bytes), data
    return data


def test_a_formula_is_there_with_its_value(writer: WorkbookWriter) -> None:
    data = made(writer, BOOK)
    formulas = openpyxl.load_workbook(io.BytesIO(data))["Costs"]
    values = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Costs"]
    assert (formulas["B4"].value, values["B4"].value) == ("=B2*2", 29)
    assert (formulas["B5"].value, values["B5"].value) == ("=B2/0", "#DIV/0!")


def test_a_text_is_no_formula_and_no_link(writer: WorkbookWriter) -> None:
    tab = openpyxl.load_workbook(io.BytesIO(made(writer, BOOK)))["Costs"]
    assert (tab["A2"].value, tab["A2"].data_type) == ("=1+1", "s")
    assert tab["A3"].value == "http://made-up.example"
    assert tab["A3"].hyperlink is None
    assert tab["B3"].value is True


def test_the_filter_and_the_choices_are_for_the_listed_rows(
    writer: WorkbookWriter,
) -> None:
    tab = openpyxl.load_workbook(io.BytesIO(made(writer, BOOK)))["Costs"]
    assert tab.auto_filter.ref == "A1:B3"
    assert tab.freeze_panes == "A2"
    (rule,) = tab.data_validations.dataValidation
    assert (str(rule.sqref), rule.formula1) == ("A2:A3", '"rope,charts"')


def test_a_filter_is_on_and_what_it_hides_is_hidden(writer: WorkbookWriter) -> None:
    filters = (BookFilter(0, ("rope", None)), BookFilter(1, None, 10, 20.5))
    tab = replace(TAB, filters=filters, hidden=frozenset({2}))
    data = made(writer, replace(BOOK, tabs=(tab,)))
    read = openpyxl.load_workbook(io.BytesIO(data))["Costs"]
    words, amounts = read.auto_filter.filterColumn
    assert words.filters is not None and amounts.customFilters is not None
    assert (words.filters.filter, words.filters.blank) == (["rope"], True)
    ends = [(each.operator, each.val) for each in amounts.customFilters.customFilter]
    assert ends == [("greaterThanOrEqual", "10"), ("lessThanOrEqual", "20.5")]
    # A row must be within both ends, and not one of them.
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        assert b'<customFilters and="1">' in packed.read("xl/worksheets/sheet1.xml")
    assert [row for row in range(1, 6) if read.row_dimensions[row].hidden] == [3]
    assert read["A3"].value == "http://made-up.example"


@pytest.mark.parametrize("choice", ['a"&WEBSERVICE("http://made-up.example")&"', "a,b"])
def test_a_choice_never_becomes_a_formula(writer: WorkbookWriter, choice: str) -> None:
    tab = replace(TAB, columns=(BookColumn(20, (choice, "rope")), BookColumn(12)))
    data = made(writer, replace(BOOK, tabs=(tab,)))
    read = openpyxl.load_workbook(io.BytesIO(data))["Costs"]
    assert not read.data_validations.dataValidation


def test_a_sign_a_file_cannot_hold_does_not_break_it(writer: WorkbookWriter) -> None:
    odd = "tea\x0b\uffff"
    row = (BookCell(odd, STYLE), BookCell(odd, STYLE, f'=A2&"{odd}"'))
    tab = replace(TAB, columns=(BookColumn(20, (odd,)), BookColumn(12)))
    tab = replace(tab, rows=(ROWS[0], row, ROWS[2]))
    data = made(writer, replace(BOOK, title=odd, tabs=(tab,)))
    read = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Costs"]
    assert read["B2"].value == "tea"


def test_each_tab_gets_a_name_excel_takes(writer: WorkbookWriter) -> None:
    names = ["Costs", "costs", "a/b:c", "", "History", "n" * 40, "n" * 40, "'x'"]
    book = replace(BOOK, tabs=tuple(replace(TAB, name=name) for name in names))
    found = openpyxl.load_workbook(io.BytesIO(made(writer, book))).sheetnames
    assert found[:5] == ["Costs", "costs 2", "a b c", "Sheet", "History 2"]
    assert found[5:] == ["n" * 31, "n" * 29 + " 2", "x"]


def test_the_same_workbook_gives_the_same_bytes(writer: WorkbookWriter) -> None:
    data = made(writer, BOOK)
    assert data == made(writer, BOOK)
    assert b"2026-01-11" in zipfile.ZipFile(io.BytesIO(data)).read("docProps/core.xml")


def test_more_than_excel_holds_is_too_large(writer: WorkbookWriter) -> None:
    wide = replace(TAB, columns=(BookColumn(9),) * 16_385)
    found = asyncio.run(writer.write(replace(BOOK, tabs=(wide,))))
    assert isinstance(found, Failure) and found.kind == "too_large"
