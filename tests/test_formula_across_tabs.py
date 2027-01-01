"""A formula uses a column of another table, in the same tab or in another one."""

import asyncio
import io
import json
from dataclasses import replace
from typing import cast

import openpyxl
import pytest

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.adapters.xlsx_workbooks import XlsxWorkbooks
from lamplighter.app.sheet_files import SheetFiles
from lamplighter.core.artifact_changes import Edited, Refused, edits_for, since
from lamplighter.core.artifact_edits import with_edits
from lamplighter.core.artifact_tabs import tab_view, tabs_of
from lamplighter.core.sheet import SheetTable
from lamplighter.core.sheet_behind import Behind, behind
from lamplighter.core.sheet_beside import tables_of
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.core.sheet_values import TableValues, work_out
from lamplighter.ports import (
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    JsonObject,
    JsonValue,
)
from tests.artifact_forms import ids_from, made
from tests.sheet_kit import TODAY

CALCULATOR = IronCalcCalculator(())
DOCUMENTS = MarkdownDocuments()
SHEETS = SheetForm(CALCULATOR, lambda: TODAY)
FORMS: dict[ArtifactType, ArtifactForm] = {
    "document": DOCUMENTS,
    "sheet": SHEETS,
}
RECEIPTS: JsonObject = {
    "name": "Money out",
    "columns": [
        {"name": "Where", "key": True},
        {"name": "Kind"},
        {"name": "Price", "type": "money", "currency": "$"},
        {"name": "Tip", "type": "number"},
        {"name": "All", "type": "number", "formula": "=[Price]+[Tip]"},
    ],
    "rows": [
        {"Where": "Alma", "Kind": "Meals", "Price": 40, "Tip": 4},
        {"Where": "Taxi", "Kind": "Travel", "Price": 22, "Tip": 0},
        {"Where": "Nord", "Kind": "Meals", "Price": 20, "Tip": 1},
    ],
}
SPENT = "=SUMIFS([Receipts!All],[Receipts!Kind],[Kind])"


def budget(spent: str = SPENT, **more: JsonValue) -> JsonObject:
    return {
        "name": "Budget",
        "columns": [
            {"name": "Kind", "key": True},
            {"name": "Planned", "type": "number"},
            {"name": "Spent", "type": "number", "formula": spent},
            {"name": "Left", "type": "number", "formula": "=[Planned]-[Spent]"},
        ],
        "rows": [
            {"Kind": "Meals", "Planned": 100},
            {"Kind": "Travel", "Planned": 50},
        ],
        **more,
    }


def asked(at: ArtifactAt, *changes: JsonObject) -> Edited | Refused:
    ids = ids_from(500 + 100 * len(at.parts))
    done = asyncio.run(edits_for(FORMS, at, since(at, at), changes, ids))
    assert isinstance(done, Edited | Refused), done
    return done


def changed(at: ArtifactAt, *changes: JsonObject) -> ArtifactAt:
    done = asked(at, *changes)
    assert isinstance(done, Edited), done
    return with_edits(at, done.edits)


def add(name: str, table: JsonObject) -> JsonObject:
    return {"do": "add_tab", "type": "sheet", "name": name, "text": json.dumps(table)}


def money(spent: str = SPENT) -> ArtifactAt:
    """Give an artifact with receipts in one tab, and a budget in another."""
    at = changed(made(DOCUMENTS, "Our trip."), add("Receipts", RECEIPTS))
    return changed(at, add("Budget", budget(spent)))


def held(at: ArtifactAt, name: str) -> ArtifactAt:
    return tab_view(at, next(tab for tab in tabs_of(at) if tab.name == name))


def only(at: ArtifactAt, name: str) -> SheetTable:
    (table,) = tables_of(held(at, name))
    return table


def values(table: SheetTable) -> TableValues:
    found = asyncio.run(work_out(CALCULATOR, table, TODAY))
    assert isinstance(found, TableValues), found
    return found


def rows(at: ArtifactAt, name: str) -> list[list[object]]:
    return [list(row) for row in values(only(at, name)).rows]


def part(at: ArtifactAt, tab: str, name: str) -> str:
    return next(p.part_id for p in held(at, tab).parts if p.name == name)


def refusal(at: ArtifactAt, *changes: JsonObject) -> str:
    done = asked(at, *changes)
    assert isinstance(done, Refused), done
    return done.why


def test_a_cell_adds_up_rows_of_another_tab() -> None:
    at = money()
    # What is worked out over there comes along: 44 is 40 and a tip of 4.
    assert rows(at, "Budget") == [["Meals", 100, 65, 35], ["Travel", 50, 22, 28]]
    # And it follows the other tab.
    row = held(at, "Receipts").parts[-1].part_id
    at = changed(at, {"do": "write", "part": row, "text": '{"Price": 30}'})
    assert rows(at, "Budget")[0] == ["Meals", 100, 75, 25]


def test_it_is_written_with_the_names_as_they_are_now() -> None:
    at = money()
    at = changed(
        at,
        {"do": "name_tab", "part": part_of_tab(at, "Receipts"), "name": "Paid"},
        {
            "do": "write",
            "part": part(at, "Receipts", "All"),
            "text": '{"name": "Whole"}',
        },
    )
    budget_now = held(at, "Budget")
    said = SHEETS.written(budget_now, SHEETS.scope(budget_now, None))
    assert "=SUMIFS([Paid!Whole],[Paid!Kind],[Kind])" in said
    # What was written can be written again.
    text = said.replace('"Meals"', '"Food"')
    again = changed(
        at, {"do": "write", "part": part_of_tab(at, "Budget"), "text": text}
    )
    assert rows(again, "Budget")[1] == ["Travel", 50, 22, 28]


def part_of_tab(at: ArtifactAt, name: str) -> str:
    return next(tab.part_id for tab in tabs_of(at) if tab.name == name)


@pytest.mark.parametrize("name", ["Money out", "'Money out'", "receipts"])
def test_the_other_table_is_found_by_its_own_name_too(name: str) -> None:
    at = money(f"=SUMIF([{name}!Kind],[Kind],[{name}!Price])")
    assert [row[2] for row in rows(at, "Budget")] == [60, 22]


@pytest.mark.parametrize(
    ("formula", "why"),
    [
        ("=[Receipts!Price]*2", "[Receipts!Price] is a column of another table"),
        ("=SUMIFS([Receipts!All],[Kind],[Kind])", "SUMIFS have to be of one table"),
        ("=SUM([Receipts!Kind])", "adds up Kind"),
        ("=SUM([Bills!Price])", "[Left], [Receipts!Where], [Receipts!Kind]"),
    ],
)
def test_a_formula_that_would_be_wrong_is_refused(formula: str, why: str) -> None:
    at = changed(made(DOCUMENTS, "Our trip."), add("Receipts", RECEIPTS))
    assert why in refusal(at, add("Budget", budget(formula)))


def test_a_sum_above_the_table_uses_columns_of_two_tables() -> None:
    number: JsonValue = [
        {"name": "Left over", "formula": "=SUM([Planned])-SUM([Receipts!All])"}
    ]
    at = changed(made(DOCUMENTS, "Our trip."), add("Receipts", RECEIPTS))
    at = changed(at, add("Budget", budget(numbers=number)))
    assert list(values(only(at, "Budget")).numbers.values()) == [150 - 87]


def test_a_text_with_two_tables_may_have_the_one_that_is_used_last() -> None:
    receipts = {**RECEIPTS, "name": "Receipts"}
    text = json.dumps({"tables": [budget(), receipts]})
    first, second = tables_of(made(SHEETS, text))
    assert (first.name, second.name) == ("Budget", "Receipts")
    assert [row[2] for row in values(first).rows] == [65, 22]


def test_a_column_another_tab_adds_up_keeps_its_type() -> None:
    at = money("=SUMIFS([Receipts!Price],[Receipts!Kind],[Kind])")
    price = part(at, "Receipts", "Price")
    change: JsonObject = {"do": "write", "part": price, "text": '{"type": "text"}'}
    assert "A formula of Spent adds up Price" in refusal(at, change)


def test_a_column_that_is_gone_leaves_no_answer() -> None:
    at = money()
    at = changed(at, {"do": "remove", "part": part_of_tab(at, "Receipts")})
    faults = asyncio.run(SHEETS.faults(held(at, "Budget")))
    assert isinstance(faults, tuple)
    assert "the formula of Spent has no answer in 2 rows" in faults[0]


def test_what_is_behind_it_are_the_rows_of_the_other_tab() -> None:
    at = money()
    table = only(at, "Budget")
    spent = next(c.part_id for c in table.columns if c.name == "Spent")
    cell = f"{table.rows[0].part_id}.{spent}"
    found = asyncio.run(behind(CALCULATOR, table, cell, TODAY))
    assert isinstance(found, Behind)
    kind, total = found.parts
    assert (found.value, kind.words, kind.value) == ("65", "Kind", "Meals")
    assert total.words == "Total of All in Receipts, Kind is Meals"
    assert [row.cells for row in total.rows] == [
        ("Alma", "40.00", "44"),
        ("Nord", "20.00", "21"),
    ]
    there = only(at, "Receipts").rows
    assert [row.part_id for row in total.rows] == [there[0].part_id, there[2].part_id]


def excel(at: ArtifactAt) -> openpyxl.Workbook:
    files = SheetFiles(ExcelMaker(CALCULATOR, XlsxWorkbooks()))
    made_file = asyncio.run(files.excel(at, TODAY))
    assert isinstance(made_file, bytes)
    return openpyxl.load_workbook(io.BytesIO(made_file))


def formulas(book: openpyxl.Workbook, tab: str) -> list[str]:
    cells = [cell for row in book[tab].iter_rows() for cell in row]
    return [cast(str, cell.value) for cell in cells if str(cell.value).startswith("=")]


def test_in_excel_the_formula_names_the_other_tab() -> None:
    at = money()
    at = changed(
        at,
        {"do": "name_tab", "part": part_of_tab(at, "Receipts"), "name": "Ann's: paid"},
    )
    book = excel(at)
    assert book.sheetnames == ["Ann's  paid", "Budget"]
    assert formulas(book, "Budget")[0] == (
        "=SUMIFS('Ann''s  paid'!$E$4:$E$6,'Ann''s  paid'!$B$4:$B$6,A4)"
    )


def test_a_file_of_one_tab_has_the_number_where_the_other_would_be_missing() -> None:
    at = money()
    whole = held(at, "Budget")
    named = replace(whole, head=replace(whole.head, title="Budget"))
    book = excel(named)
    assert formulas(book, "Budget") == ["=B4-C4", "=B5-C5"]
    assert [row[2].value for row in book["Budget"].iter_rows(min_row=4)] == [65, 22]
