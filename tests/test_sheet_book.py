"""A sheet as an Excel file and as CSV."""

import asyncio
import io
from dataclasses import replace
from datetime import datetime
from typing import Any

import openpyxl
import pytest

from lamplighter.adapters import XlsxWorkbooks
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.core.sheet import (
    CellForm,
    SheetColumn,
    SheetFilter,
    SheetMark,
    SheetTable,
    day_number,
)
from lamplighter.core.sheet_book import sheet_book, table_csv
from lamplighter.core.sheet_filter import showing
from lamplighter.core.sheet_shown import cell_shown, number_format, shown, worked_shown
from lamplighter.ports import CellError, CellValue, Formula, WorkedOut
from tests.artifact_kit import PLAIN, part_id
from tests.sheet_kit import KIND, MONEY, TODAY, WHERE, receipts, saved, worked_out

MADE_AT = "2026-01-12T09:00:00.000000Z"
SHARE = SheetColumn(
    part_id(6),
    "Share",
    CellForm("percent", decimals=0),
    saved("=[Amount]/SUM([Amount])", in_row=True),
)


def file_of(table: SheetTable) -> bytes:
    values = worked_out(table)
    seen = asyncio.run(showing(IronCalcCalculator(()), table, values, TODAY)).totals
    book = sheet_book("Receipts", PLAIN, [(table, values, seen)], MADE_AT, TODAY)
    data = asyncio.run(XlsxWorkbooks().write(book))
    assert isinstance(data, bytes)
    return data


def as_given(value: object, kind: str) -> CellValue | Formula:
    """Give a cell of the file as the calculator takes it."""
    if isinstance(value, datetime):
        return day_number(value.date().isoformat())
    assert value is None or isinstance(value, bool | int | float | str)
    return Formula(str(value)) if kind == "f" else value


def test_the_file_has_the_numbers_the_rows_and_the_totals() -> None:
    table = receipts(
        ("Meals", '=SUMIF([What for],"Meals",[Amount])'),
        extra=SHARE,
        total="=SUM([Amount])",
    )
    data = file_of(table)
    formulas = openpyxl.load_workbook(io.BytesIO(data))["Receipts"]
    values = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Receipts"]
    assert [formulas[place].value for place in ("A1", "A2", "A4")] == [
        "Receipts",
        "January",
        "Meals",
    ]
    assert formulas["A5"].value == '=SUMIF($C$8:$C$14,"Meals",$D$8:$D$14)'
    assert values["A5"].value == pytest.approx(101.3)
    assert [cell.value for cell in formulas[7]] == [
        "Date",
        "Where",
        "What for",
        "Amount",
        "Share",
    ]
    assert values["A8"].value == datetime(2026, 1, 11)
    assert formulas["E8"].value == "=D8/SUM($D$8:$D$14)"
    assert values["E8"].value == pytest.approx(46.5 / 214.9)
    assert formulas["D15"].value == "=SUM($D$8:$D$14)"
    assert values["D15"].value == pytest.approx(214.9)
    assert formulas.auto_filter.ref == "A7:E14"


def test_the_values_in_the_file_are_what_its_formulas_give() -> None:
    table = receipts(
        ("Meals", '=SUMIF([What for],"Meals",[Amount])'),
        ("Late", '=COUNTIF([Date],">"&DATE(2026,1,8))'),
        extra=SHARE,
        total="=SUM([Amount])",
    )
    data = file_of(table)
    formulas = openpyxl.load_workbook(io.BytesIO(data)).worksheets[0]
    values = openpyxl.load_workbook(io.BytesIO(data), data_only=True).worksheets[0]
    grid = tuple(
        tuple(as_given(cell.value, cell.data_type) for cell in row) for row in formulas
    )
    found = asyncio.run(IronCalcCalculator(()).work_out(grid))
    assert isinstance(found, tuple)
    checked = 0
    for row, answers in zip(formulas, found, strict=True):
        for cell, answer in zip(row, answers, strict=True):
            if cell.data_type == "f":
                assert values[cell.coordinate].value == pytest.approx(answer)
                checked += 1
    assert checked == 7 + 1 + 2


@pytest.mark.parametrize(
    ("total", "written", "value"),
    [
        ("=SUM([Amount])", "=SUBTOTAL(109,$D$5:$D$11)", 101.3),
        ("=MAX([Amount])", "=SUBTOTAL(104,$D$5:$D$11)", 46.5),
        (
            "=ROUND(SUM([Amount])/COUNT([Date]),1)",
            "=ROUND(SUBTOTAL(109,$D$5:$D$11)/SUBTOTAL(102,$A$5:$A$11),1)",
            33.8,
        ),
        # Excel has nothing that works these out from the rows that show.
        ("=MEDIAN([Amount])", "=MEDIAN($D$5:$D$11)", 23.8),
        (
            '=SUM([Amount])/SUMIF([What for],"Meals",[Amount])',
            '=SUM($D$5:$D$11)/SUMIF($C$5:$C$11,"Meals",$D$5:$D$11)',
            214.9 / 101.3,
        ),
    ],
)
def test_a_total_follows_the_filter_where_excel_can_work_that_out(
    total: str, written: str, value: float
) -> None:
    meals = SheetFilter(KIND, ("Meals",))
    data = file_of(replace(receipts(total=total), filters=(meals,)))
    formulas = openpyxl.load_workbook(io.BytesIO(data))["Receipts"]
    values = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Receipts"]
    assert formulas["D12"].value == written
    assert values["D12"].value == pytest.approx(value)


def test_csv_is_plain_and_no_text_in_it_runs() -> None:
    table = receipts(extra=SHARE)
    texts = ["=1+1", "@SUM(A1)", "+1+cmd", "-", "+47 123 45", "a,b"]
    rows = tuple(
        replace(row, cells={**row.cells, WHERE: words})
        for row, words in zip(table.rows, texts, strict=False)
    )
    changed = replace(table, rows=rows)
    data = table_csv(changed, worked_out(changed))
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0] == "Date,Where,What for,Amount,Share"
    assert lines[1].startswith("2026-01-11,'=1+1,Meals,46.5,0.24")
    where = [line.split(",")[1] for line in lines[2:6]]
    assert where == ["'@SUM(A1)", "'+1+cmd", "-", "+47 123 45"]
    assert '"a,b"' in lines[6]


def test_csv_runs_nothing_where_a_semicolon_starts_a_new_cell() -> None:
    table = receipts()
    row = replace(table.rows[0], cells={WHERE: "tea;=1+1;-;@SUM(A1)"})
    changed = replace(table, rows=(row,))
    text = table_csv(changed, worked_out(changed)).decode("utf-8-sig")
    assert text.splitlines()[1].startswith(",tea;'=1+1;-;'@SUM(A1),")


@pytest.mark.parametrize(
    ("value", "form", "words"),
    [
        (1234.5, MONEY, "$1,234.50"),
        (-3, MONEY, "-$3.00"),
        (2.665, MONEY, "$2.67"),
        (99, CellForm("money", currency="kr"), "99.00 kr"),
        (0.1 + 0.2, CellForm("number"), "0.3"),
        (1200, CellForm("number"), "1,200"),
        (0.125, CellForm("percent"), "12.5%"),
        (-0.001, CellForm("number", decimals=1), "0.0"),
        (1e15, CellForm("percent", decimals=10), "100,000,000,000,000,000.0000000000%"),
        (1.5e300, MONEY, "1.5E+300"),
        (True, CellForm("tick"), "Yes"),
        ("2025-12-31", CellForm("date"), "December 31, 2025"),
        ("soon", CellForm("date"), "soon"),
        (None, MONEY, ""),
        (CellError("#DIV/0!"), MONEY, "Divides by zero"),
    ],
)
def test_a_value_is_written_the_way_you_read_it(
    value: WorkedOut, form: CellForm, words: str
) -> None:
    assert shown(value, form, 2026) == words


@pytest.mark.parametrize(
    ("value", "form", "words"),
    [
        (52 / 7, CellForm("number"), "7.43"),
        (-52 / 7, CellForm("number"), "-7.43"),
        (7.0, CellForm("number"), "7"),
        (0.0, CellForm("number"), "0"),
        (0.000976085, CellForm("number"), "0.00098"),
        (1 / 3, CellForm("percent"), "33.33%"),
        (52 / 7, CellForm("number", decimals=4), "7.4286"),
        (52 / 7, MONEY, "$7.43"),
        (1e-300, CellForm("number"), "0." + "0" * 299 + "1"),
        (1.5e300, CellForm("number"), "1.5E+300"),
        (CellError("#DIV/0!"), CellForm("number"), "Divides by zero"),
    ],
)
def test_a_worked_out_value_has_no_tail_of_digits(
    value: WorkedOut, form: CellForm, words: str
) -> None:
    assert worked_shown(value, form, 2026) == words


def test_a_typed_value_keeps_every_digit_and_a_worked_out_one_does_not() -> None:
    typed = SheetColumn("p-1", "Pace", CellForm("number"))
    worked = replace(typed, formula="=[p-2]/7")
    assert cell_shown(3.14159, typed, 2026) == "3.14159"
    assert cell_shown(3.14159, worked, 2026) == "3.14"


def test_excels_formats_follow_the_same_rules() -> None:
    assert number_format(MONEY, True, False) == '"$"#,##0.00;-"$"#,##0.00'
    assert number_format(MONEY, False, False) == "#,##0.00"
    assert number_format(CellForm("date"), False, True) == "mmmm d, yyyy"
    assert number_format(CellForm("percent", decimals=0), True, True) == "#,##0%"


def test_a_marked_row_has_its_color_in_the_file_and_the_file_says_what_it_means() -> (
    None
):
    large = SheetMark(
        part_id(30), "Large", "yellow", saved("=[Amount]>50", in_row=True)
    )
    table = replace(receipts(total="=SUM([Amount])"), marks=(large,))
    first, *rest = table.rows
    table = replace(table, rows=(replace(first, mark="green"), *rest))
    sheet = openpyxl.load_workbook(io.BytesIO(file_of(table)))["Receipts"]

    def fills(line: int) -> set[str | None]:
        cells: list[Any] = [sheet.cell(line, column) for column in range(1, 5)]
        return {c.fill.fgColor.rgb if c.fill.fill_type else None for c in cells}

    assert (sheet["A3"].value, fills(3)) == ("Large", {"FFFFEE99", None})
    assert sheet["A5"].value == "Date"
    assert [fills(line) for line in range(6, 14)] == [
        {"FFCDEFD7"},
        *[{None}] * 4,
        {"FFFFEE99"},
        *[{None}] * 2,
    ]
    # The formulas and the filter still name the right rows.
    assert sheet["D13"].value == "=SUM($D$6:$D$12)"
    assert sheet.auto_filter.ref == "A5:D12"
