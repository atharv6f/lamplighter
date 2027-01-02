"""What a sheet made from a file holds, and what it says did not come along."""

import json
from typing import Any, cast

import pytest

from lamplighter.core.artifact_tabs import MOST_TABS
from lamplighter.core.csv_tab import csv_tab
from lamplighter.core.sheet_from_file import (
    NO_TABLE,
    TOO_LARGE,
    SheetText,
    sheet_from_workbook,
)
from lamplighter.ports import (
    CellNote,
    ReadCell,
    ReadTab,
    ReadWorkbook,
    Unreadable,
)
from tests.sheet_kit import NO_SHEETS

type Rows = tuple[tuple[object, ...], ...]

HEAD = ("Cost", "Each time", "Times", "First year")


def cells(rows: Rows, first: int = 1) -> tuple[ReadCell, ...]:
    """Give the cells of rows. A formula is a pair with the answer it showed."""
    found: list[ReadCell] = []
    for row, values in enumerate(rows, first):
        for column, value in enumerate(values, 1):
            match value:
                case None:
                    continue
                case tuple():
                    formula, answer = cast(tuple[str, Any], value)
                    found.append(ReadCell(row, column, answer, formula, "General"))
                case _:
                    plain: Any = value
                    found.append(ReadCell(row, column, plain, None, "General"))
    return tuple(found)


def made(*tabs: ReadTab, name: str = "Flat costs") -> SheetText:
    found = sheet_from_workbook(ReadWorkbook(tabs), name)
    assert isinstance(found, SheetText), found
    # Whatever a file holds, the form of a sheet takes what is made of it.
    ids = iter(range(100_000))
    parts = NO_SHEETS.read(found.text, lambda: f"p-{next(ids):012x}")
    assert not isinstance(parts, Unreadable), parts.problems[:-1]
    return found


def tables(*tabs: ReadTab) -> list[Any]:
    return json.loads(made(*tabs).text)["tables"]


def one(rows: Rows) -> tuple[Any, tuple[str, ...]]:
    """Give the only table of a tab with these rows, and what was left out."""
    found = made(ReadTab("Costs", cells(rows)))
    (table,) = json.loads(found.text)["tables"]
    return table, found.left_out


def formulas(table: Any) -> dict[str, str]:
    return {
        column["name"]: column["formula"]
        for column in table["columns"]
        if "formula" in column
    }


def numbers(table: Any) -> dict[str, str]:
    return {number["name"]: number["formula"] for number in table["numbers"]}


def totals(table: Any) -> dict[str, str]:
    return {
        column["name"]: column["total"]
        for column in table["columns"]
        if "total" in column
    }


FLAT: Rows = (
    HEAD,
    ("Rent", 2440, 12, ("=B2*C2", 29_280)),
    ("Movers", 780, 1, ("=B3*C3", 780)),
    ("Total", None, None, ("=SUM(D2:D3)", 30_060)),
)


def test_rows_formulas_and_the_total_come_along() -> None:
    table, left_out = one(FLAT)
    assert table["name"] == "Costs"
    assert table["rows"] == [
        {"Cost": "Rent", "Each time": 2440, "Times": 12},
        {"Cost": "Movers", "Each time": 780, "Times": 1},
    ]
    assert formulas(table) == {"First year": "=[Each time]*[Times]"}
    assert totals(table) == {"First year": "=SUM([First year])"}
    assert left_out == ()


def test_what_stands_under_the_total_becomes_numbers_that_use_it() -> None:
    more: Rows = (
        ("Tax", None, None, ("=D4*0.2", 6012)),
        ("Movers' tip", None, None, 40),
        ("With all", None, None, ("=D4+D5+D6", 36_112)),
    )
    table, left_out = one((*FLAT, *more))
    assert len(table["rows"]) == 2
    assert numbers(table) == {
        "Tax": "=SUM([First year])*0.2",
        "Movers' tip": "=40",
        "With all": "=SUM([First year])+(SUM([First year])*0.2)+40",
    }
    assert left_out == (
        "D6: the numbers there are written into the formulas that used them.",
    )


def test_a_title_and_a_rate_above_are_kept_in_the_note() -> None:
    rows: Rows = (
        ("Flat costs",),
        ("Rate", 0.2),
        (),
        ("Cost", "Amount", "Tax"),
        ("Rent", 100, ("=B5*$B$2", 20)),
        ("Heating", 50, ("=B6*$B$2", 10)),
    )
    table, left_out = one(rows)
    assert table["note"] == "Flat costs. Rate 0.2"
    assert formulas(table) == {"Tax": "=[Amount]*0.2"}
    assert left_out[0].startswith("B2: the numbers there are written into")


def test_long_words_above_a_table_go_with_the_notes() -> None:
    long = "Costs of the flat. " * 10
    found = made(ReadTab("Costs", cells(((long,), (), *FLAT[:3]))))
    costs, notes = json.loads(found.text)["tables"]
    assert costs["note"] == ""
    assert notes["rows"] == [{"Where": "above the table", "Note": long.strip()}]


def test_a_formula_that_differs_from_row_to_row_comes_as_its_values() -> None:
    rows: Rows = (
        ("Day", "In", "Balance"),
        ("Mon", 5, ("=B2", 5)),
        ("Tue", 7, ("=C2+B3", 12)),
    )
    table, left_out = one(rows)
    assert formulas(table) == {}
    assert [row["Balance"] for row in table["rows"]] == [5, 12]
    assert left_out == (
        "the column Balance: the formulas there came along as the values they had,"
        " because column names can't say them.",
    )


def test_one_formula_among_typed_numbers_is_a_value_and_is_named() -> None:
    rows: Rows = (("Tea", "Cups"), ("Oolong", 3), ("Black", ("=B2*2", 6)))
    table, left_out = one(rows)
    assert table["rows"][1] == {"Tea": "Black", "Cups": 6}
    assert left_out[0].startswith("B3: the formulas there")


def test_subtotals_between_the_rows_stay_rows_and_nothing_is_summed_twice() -> None:
    rows: Rows = (
        ("Cost", "Amount"),
        ("Rent", 10),
        ("Food", 5),
        ("Subtotal", ("=SUM(B2:B3)", 15)),
        ("Gas", 3),
        ("Subtotal", ("=SUM(B5:B5)", 3)),
        ("Total", ("=B4+B6", 18)),
    )
    table, left_out = one(rows)
    assert [row["Amount"] for row in table["rows"]] == [10, 5, 15, 3, 3, 18]
    assert numbers(table) == totals(table) == {}
    assert left_out[0].startswith("B4, B6, B7:")


@pytest.mark.parametrize(
    ("formula", "total"),
    [
        ("=SUBTOTAL(109,D2:D3)", "=SUM([First year])"),
        ("=subtotal( 9 ,D2:D3)", "=SUM([First year])"),
        ("=SUBTOTAL(1,D2:D3)", "=AVERAGE([First year])"),
        ("=SUBTOTAL(111,D2:D3)", "=VAR.P([First year])"),
    ],
)
def test_a_total_of_what_shows_comes_along_as_the_plain_one(
    formula: str, total: str
) -> None:
    table, left_out = one((*FLAT[:-1], ("Total", None, None, (formula, 30_060))))
    assert totals(table) == {"First year": total}
    assert left_out == ()


def test_a_total_that_leaves_out_subtotals_never_counts_them() -> None:
    rows: Rows = (
        ("Cost", "Amount"),
        ("Rent", 10),
        ("Food", 5),
        ("Subtotal", ("=SUBTOTAL(9,B2:B3)", 15)),
        *((f"Gas {at}", 1) for at in range(30)),
        ("Total", ("=SUBTOTAL(9,B2:B34)", 45)),
    )
    table, _ = one(rows)
    # As a plain sum it would be 60.
    assert numbers(table) == totals(table) == {}
    assert table["rows"][-1] == {"Cost": "Total", "Amount": 45}


def test_an_error_is_an_empty_cell_and_is_told() -> None:
    rows: Rows = (("Tea", "Cups"), ("Oolong", 3), ("Black", ("=1/0", None)))
    table, left_out = one(rows)
    assert table["rows"][1] == {"Tea": "Black"}
    assert any(line.startswith("B3: these cells are empty") for line in left_out)


def test_a_sum_over_texts_is_not_brought_as_a_formula() -> None:
    rows: Rows = (("Tea", "Cups"), ("Oolong", "3"), ("All", ("=SUM(B2:B2)", 0)))
    table, left_out = one(rows)
    assert totals(table) == numbers(table) == {}
    assert [row["Cups"] for row in table["rows"]] == ["3", "0"]
    assert left_out[0].startswith("B3: the formulas there")


def test_columns_get_the_type_all_their_cells_have() -> None:
    said = (
        ReadCell(2, 1, 0.5, None, "0.0%"),
        ReadCell(2, 2, 3.5, None, "[$€-407]#,##0.00"),
        ReadCell(2, 3, "2026-01-31", None, "yyyy", True),
        ReadCell(2, 4, True),
        ReadCell(2, 5, 2e15),
        ReadCell(2, 6, "2026-01-31 09:30", None, "yyyy", True),
        ReadCell(2, 7, "=boo"),
    )
    names = tuple(ReadCell(1, at, f"c{at}") for at in range(1, 8))
    (table,) = tables(ReadTab("Types", (*names, *said)))
    assert [column["type"] for column in table["columns"]] == [
        "percent",
        "money",
        "date",
        "tick",
        "text",
        "text",
        "text",
    ]
    assert (table["columns"][0]["decimals"], table["columns"][1]["currency"]) == (
        1,
        "€",
    )
    assert table["rows"][0]["c7"] == " =boo"


def test_two_columns_never_share_a_name_and_brackets_go() -> None:
    table, _ = one((("Tea", "tea", None, "[x]"), (1, 2, 3, 4)))
    names = [column["name"] for column in table["columns"]]
    assert names == ["Tea", "tea 2", "Column C", "(x)"]


def test_years_can_be_names_and_a_table_without_names_gets_letters() -> None:
    years, _ = one((("Cost", 2025, 2026), ("Rent", 1, 2)))
    assert [column["name"] for column in years["columns"]] == ["Cost", "2025", "2026"]
    bare, _ = one((("Rent", 1), ("Food", 2)))
    assert [column["name"] for column in bare["columns"]] == ["Column A", "Column B"]
    assert len(bare["rows"]) == 2


def test_tables_beside_and_under_each_other_are_tables_of_their_own() -> None:
    rows: Rows = (
        ("Tea", "Cups", None, "Lamp", "Price"),
        ("Oolong", 3, None, "Desk", 40),
        (),
        ("Black", 4, None, None, None),
        (),
        ("Milk", "Fat", None, None, None),
        ("Oat", 2, None, None, None),
    )
    found = tables(ReadTab("Kitchen", cells(rows)))
    assert [(table["name"], len(table["rows"])) for table in found] == [
        ("Kitchen", 2),
        ("Kitchen 2", 1),
        ("Kitchen 3", 1),
    ]


def test_a_summary_beside_a_table_becomes_its_numbers() -> None:
    beside = (
        ReadCell(1, 6, "Dearest"),
        ReadCell(1, 7, 29_280, "=MAX(D2:D3)", "General"),
        ReadCell(3, 7, "Cheapest"),
        ReadCell(4, 7, 780, "=MIN(D2:D3)", "General"),
    )
    (table,) = tables(ReadTab("Costs", (*cells(FLAT), *beside)))
    assert numbers(table) == {
        "Dearest": "=MAX([First year])",
        "Cheapest": "=MIN([First year])",
    }


def test_notes_have_a_table_and_what_is_no_cell_is_named() -> None:
    first = ReadTab("Notes", cells(FLAT), (CellNote(2, 2, "Goes up in May"),))
    second = ReadTab("Teas", cells((("Tea",), ("Oolong",))))
    book = ReadWorkbook((first, second), ("charts", "macros"))
    found = sheet_from_workbook(book, "Flat costs")
    assert isinstance(found, SheetText), found
    *_, notes = json.loads(found.text)["tables"]
    assert notes["name"] == "Notes 2"
    assert notes["rows"] == [{"Where": "Notes B2", "Note": "Goes up in May"}]
    assert found.left_out[-2:] == (
        "The notes on cells, and texts round a table, are in a table of their own.",
        "Not brought along: charts, macros.",
    )


def test_a_tab_called_sheet1_takes_the_file_s_name() -> None:
    assert tables(ReadTab("Sheet1", cells(FLAT)))[0]["name"] == "Flat costs"


def test_a_file_with_nothing_in_it_makes_no_sheet() -> None:
    empty = ReadWorkbook((ReadTab("Sheet1", ()),))
    assert sheet_from_workbook(empty, "x") == NO_TABLE


def test_more_than_a_sheet_holds_is_refused_at_once() -> None:
    wide = tuple(ReadCell(row, at, "x") for row in (1, 2) for at in range(1, 102))
    many = tuple(ReadCell(1, at, "x") for at in range(1, 103, 2))
    for cells in (wide, many):
        assert sheet_from_workbook(ReadWorkbook((ReadTab("T", cells),)), "x") == (
            TOO_LARGE
        )


def test_nothing_above_or_under_a_table_is_lost() -> None:
    rows: Rows = (
        ("Made", ("=NOW()", "2026-01-31"), "Rate", 0.2),
        ("In all", ("=SUM(B4:B5)", 7)),
        ("Tea", "Cups", "Kind", "Shop", "Box"),
        ("Oolong", 3, "a", "Alma", "tin"),
        ("Black", 4, "b", "Fern", "bag"),
        ("Total", ("=SUM(B4:B5)", 7)),
        ("Counted by hand",),
    )
    found = made(ReadTab("Teas", cells(rows)))
    teas, notes = json.loads(found.text)["tables"]
    assert teas["note"] == "Made 2026-01-31 Rate 0.2"
    assert numbers(teas) == {"In all": "=SUM([Cups])"}
    assert notes["rows"] == [{"Where": "under the table", "Note": "Counted by hand"}]


def test_a_line_as_wide_as_the_names_leaves_every_line_a_row() -> None:
    # Code can't tell which of the two is the names, so it guesses neither.
    table, _ = one(
        (
            ("Made", "in May", "Rate", 0.2),
            ("Tea", "Cups", "Kind", "Shop"),
            ("Oolong", 3, "a", "Alma"),
        )
    )
    assert [list(row.values()) for row in table["rows"]] == [
        ["Made", "in May", "Rate", "0.2"],
        ["Tea", "Cups", "Kind", "Shop"],
        ["Oolong", "3", "a", "Alma"],
    ]


def test_a_title_over_a_summary_goes_with_the_notes() -> None:
    beside = (
        ReadCell(1, 6, "In short"),
        ReadCell(2, 6, "Dearest"),
        ReadCell(2, 7, 29_280, "=MAX(D2:D3)", "General"),
    )
    costs, notes = tables(ReadTab("Costs", (*cells(FLAT), *beside)))
    assert numbers(costs) == {"Dearest": "=MAX([First year])"}
    assert notes["rows"] == [{"Where": "beside the table", "Note": "In short"}]


def test_a_text_worked_out_under_a_table_becomes_a_number_too() -> None:
    more: Rows = (("Fine", None, None, ('=IF(D4>9,"yes","no")', "yes")),)
    table, _ = one((*FLAT, *more))
    assert numbers(table) == {"Fine": '=IF(SUM([First year])>9,"yes","no")'}


def test_a_csv_file_makes_a_sheet_the_same_way() -> None:
    tab = csv_tab("Trips", "Day,Km\n2026-01-31,12.5\n2026-02-01,3\n")
    assert tab is not None
    (table,) = tables(tab)
    assert [column["type"] for column in table["columns"]] == ["date", "number"]
    assert table["rows"][0] == {"Day": "2026-01-31", "Km": 12.5}


def test_a_long_table_takes_no_longer_than_its_length() -> None:
    rows: Rows = tuple(
        (f"t{at}", at, 2, (f"=B{at}*C{at}", at * 2)) for at in range(2, 5_002)
    )
    table, _ = one((HEAD, *rows))
    assert len(table["rows"]) == 5_000
    assert formulas(table) == {"First year": "=[Each time]*[Times]"}


def test_a_place_in_quotes_is_a_text_and_no_place() -> None:
    table, left_out = one(
        (
            ("Tea", "Cups", "Code"),
            ("a", 1, ('="A2 "&B2', "A2 1")),
            ("b", 2, ('="A3 "&B3', "A3 2")),
        )
    )
    # In names both would say "A2 ", so what the file showed is kept.
    assert [row["Code"] for row in table["rows"]] == ["A2 1", "A3 2"]
    assert "the column Code" in left_out[0]


def test_a_long_text_near_a_table_is_kept_whole() -> None:
    long = "counted by hand " * 20
    rows: Rows = (*FLAT, ("Total", None, None, ("=SUM(D2:D3)", 1)), (long,))
    beside = (ReadCell(1, 6, long), ReadCell(2, 6, 1, "=MAX(D2:D3)", "General"))
    more = (ReadCell(3, 6, long), ReadCell(4, 6, 1, "=MIN(D2:D3)", "General"))
    found = made(ReadTab("Costs", (*cells(rows), *beside, *more)))
    notes = json.loads(found.text)["tables"][-1]["rows"]
    assert {"Where": "under the table", "Note": long.strip()} in notes


def test_a_long_name_of_a_column_is_kept_whole_with_the_notes() -> None:
    long = "cups in the first week " * 10
    table, notes = tables(ReadTab("Costs", cells((("Tea", long), ("Oolong", 3)))))
    assert len(table["columns"][1]["name"]) <= 120
    assert notes["rows"] == [{"Where": "B1", "Note": long.strip()}]


@pytest.mark.parametrize(("ways", "said"), [(20, {"Sum": "=SUM([Cups])"}), (21, {})])
def test_a_column_written_in_too_many_ways_comes_as_its_values(
    ways: int, said: dict[str, str]
) -> None:
    # Each way is looked at on its own, so a file made to do harm could
    # otherwise hold as many as it has rows.
    rows = [(1, (f"=SUM(A$2:A${ways + 1 + at})", ways)) for at in range(ways)]
    table, _ = one((("Cups", "Sum"), *rows))
    assert formulas(table) == said


def test_only_a_few_formulas_above_a_table_become_numbers() -> None:
    above: Rows = tuple(((f"=1+{at}", 1 + at),) for at in range(60))
    table, *_ = tables(ReadTab("Costs", cells((*above, *FLAT))))
    assert len(table["numbers"]) == 50


def test_a_tab_s_name_and_a_note_that_start_like_a_formula_stay_texts() -> None:
    first = ReadTab("=1+1", cells(FLAT), (CellNote(2, 2, "=2+2"),))
    *_, notes = tables(first, ReadTab("Teas", cells((("Tea",), ("Oolong",)))))
    assert notes["rows"] == [{"Where": " =1+1 B2", "Note": " =2+2"}]


def test_a_file_and_a_tab_with_no_name_still_make_a_table() -> None:
    found = made(ReadTab(" ", cells(FLAT)), name="\u2028")
    assert json.loads(found.text)["tables"][0]["name"] == "Table"


def test_an_empty_row_in_a_table_of_texts_starts_no_new_one() -> None:
    rows: Rows = (("Tea", "From"), ("Oolong", "Fujian"), (), ("Assam", "India"))
    table, _ = one((*rows, ("Sencha", "Japan")))
    assert [row["Tea"] for row in table["rows"]] == ["Oolong", "Assam", "Sencha"]


PAID: Rows = (
    ("Where", "Kind", "Price"),
    ("Alma", "Meals", 40),
    ("Taxi", "Travel", 22),
    ("Nord", "Meals", 20),
    ("Total", None, ("=SUM(C2:C4)", 82)),
)


def budget(spent: str = "=SUMIFS(Paid!$C$2:$C$4,Paid!$B$2:$B$4,A{row})") -> Rows:
    """Give a plan for two kinds, with what was spent worked out in another tab."""
    return (
        ("Kind", "Planned", "Spent"),
        ("Meals", 100, (spent.format(row=2), 60)),
        ("Travel", 50, (spent.format(row=3), 22)),
    )


def test_each_tab_of_a_file_is_a_tab_with_its_tables() -> None:
    two = (("Tea", "Cups", None, "Lamp", "Price"), ("Oolong", 3, None, "Desk", 40))
    note = CellNote(1, 1, "Ask Ann")
    found = made(ReadTab("Paid", cells(two)), ReadTab("Costs", cells(FLAT), (note,)))
    assert found.tabs == (("Paid", 2), ("Costs", 1), ("Notes", 1))
    names = [table["name"] for table in json.loads(found.text)["tables"]]
    assert names == ["Paid", "Paid 2", "Costs", "Notes"]


def test_a_file_with_one_tab_or_too_many_has_none() -> None:
    assert made(ReadTab("Paid", cells(PAID))).tabs == ()
    many = [ReadTab(f"Tab {at}", cells(PAID)) for at in range(MOST_TABS + 1)]
    assert made(*many).tabs == ()


def test_a_formula_goes_on_using_the_other_tab() -> None:
    # The one that is used may come first or last.
    for order in (("Paid", "Plan"), ("Plan", "Paid")):
        rows = {"Paid": PAID, "Plan": budget()}
        found = made(*(ReadTab(name, cells(rows[name])) for name in order))
        plan = next(t for t in json.loads(found.text)["tables"] if t["name"] == "Plan")
        assert formulas(plan) == {
            "Spent": "=SUMIFS([Paid!Price],[Paid!Kind],[Kind])",
        }
        assert found.left_out == ()


def test_a_total_of_another_tab_is_its_sum() -> None:
    rows = (*budget("=B{row}"), (), ("Left", None, ("=SUM(B2:B3)-Paid!C5", 68)))
    plan = tables(ReadTab("Paid", cells(PAID)), ReadTab("Plan", cells(rows)))[1]
    assert "=SUM([Planned])-SUM([Paid!Price])" in str(plan)


@pytest.mark.parametrize(
    "spent",
    [
        # One cell of a row, part of a column, a tab that isn't there, another file,
        # and a column of texts.
        "=Paid!C{row}",
        "=SUM(Paid!$C$2:$C$3)",
        "=SUM(Bills!$C$2:$C$4)",
        "=SUM([Book.xlsx]Paid!$C$2:$C$4)",
        "=SUM(Paid!$A$2:$A$4)",
    ],
)
def test_what_names_cannot_say_of_another_tab_comes_as_its_values(spent: str) -> None:
    found = made(ReadTab("Paid", cells(PAID)), ReadTab("Plan", cells(budget(spent))))
    plan = json.loads(found.text)["tables"][1]
    assert formulas(plan) == {}
    assert [row["Spent"] for row in plan["rows"]] == [60, 22]
    assert "Plan the column Spent" in found.left_out[0]


def test_a_number_typed_in_another_tab_is_not_copied_into_a_formula() -> None:
    paid = (("Rate", 2), (), *PAID)
    plan = budget("=B{row}*Paid!$B$1")
    found = made(ReadTab("Paid", cells(paid)), ReadTab("Plan", cells(plan)))
    assert formulas(json.loads(found.text)["tables"][1]) == {}
    # It would no longer follow the rate, so its values come and that is told.
    assert "Plan the column Spent" in found.left_out[0]


def test_of_two_tabs_that_use_each_other_one_keeps_its_values() -> None:
    rule = "=SUMIFS({tab}!$B$2:$B$3,{tab}!$A$2:$A$3,A{{row}})"
    found = made(
        ReadTab("Plan", cells(budget(rule.format(tab="Paid")))),
        ReadTab("Paid", cells(budget(rule.format(tab="Plan")))),
    )
    first, second = json.loads(found.text)["tables"]
    assert formulas(first) == {"Spent": "=SUMIFS([Paid!Planned],[Paid!Kind],[Kind])"}
    assert formulas(second) == {}
    assert "Paid the column Spent" in found.left_out[0]
