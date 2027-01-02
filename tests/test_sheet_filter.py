"""Which rows of a sheet show, in what order, and what that comes to."""

import asyncio
import io
import json
from dataclasses import replace
from datetime import date

import openpyxl
import pytest

from lamplighter.adapters import XlsxWorkbooks
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.core.sheet import (
    CellForm,
    Period,
    SheetColumn,
    SheetFilter,
    SheetSort,
    SheetTable,
)
from lamplighter.core.sheet_book import sheet_book, table_csv
from lamplighter.core.sheet_filter import (
    MOST_CHOICES,
    Showing,
    choices_of,
    ends_of,
    rows_showing,
    showing,
)
from lamplighter.core.sheet_formula import BadFormula, read_formula, saved_formula
from lamplighter.core.sheet_values import TableValues, work_out_or_typed
from lamplighter.ports import CellError, ShapePart, Unreadable
from tests.artifact_kit import PLAIN, part_id
from tests.sheet_kit import (
    AMOUNT,
    DAY,
    KIND,
    TODAY,
    WHERE,
    FailingCalculator,
    receipts,
    saved,
    worked_out,
)
from tests.sheet_texts import FORM, RECEIPTS, ids_from, made, rewritten, tables
from tests.sheet_texts import after as saved_with
from tests.sqlite.helpers import run

TOTAL = receipts(total="=SUM([Amount])")
MEALS = SheetFilter(KIND, ("Meals",))


def rows(table: SheetTable) -> tuple[int, ...]:
    return rows_showing(table, worked_out(table), TODAY)


def seen(table: SheetTable) -> Showing:
    return run(showing(IronCalcCalculator(()), table, worked_out(table), TODAY))


@pytest.mark.parametrize(
    ("kept", "there"),
    [
        (MEALS, (0, 3, 6)),
        (SheetFilter(KIND, ("meals", "TRAVEL")), (0, 2, 3, 5, 6)),
        (SheetFilter(AMOUNT, low=31.0), (0, 3, 5)),
        (SheetFilter(AMOUNT, low=20.0, high=31.0), (2, 3, 6)),
        (SheetFilter(DAY, low="2026-01-09"), (0, 1, 2)),
        (SheetFilter(DAY, high="2026-01-05"), (5, 6)),
        # Today is a Monday, so all of them are from before this week.
        (SheetFilter(DAY, during="this week"), ()),
        (SheetFilter(DAY, during="before this week"), (0, 1, 2, 3, 4, 5, 6)),
    ],
)
def test_a_filter_shows_the_rows_it_is_for(
    kept: SheetFilter, there: tuple[int, ...]
) -> None:
    assert rows(replace(receipts(), filters=(kept,))) == there


def test_a_row_shows_when_every_filter_lets_it_through() -> None:
    both = (MEALS, SheetFilter(AMOUNT, low=30.0))
    assert rows(replace(receipts(), filters=both)) == (0, 3)


@pytest.mark.parametrize(
    ("period", "ends"),
    [
        ("today", ("2026-01-14", "2026-01-14")),
        ("this week", ("2026-01-12", "2026-01-18")),
        ("before this week", (None, "2026-01-11")),
        ("this month", ("2026-01-01", "2026-01-31")),
        ("this year", ("2026-01-01", "2026-12-31")),
    ],
)
def test_a_period_moves_with_the_day(
    period: Period, ends: tuple[str | None, str | None]
) -> None:
    assert ends_of(SheetFilter(DAY, during=period), date(2026, 1, 14)) == ends


def test_empty_cells_and_errors_come_last_both_ways() -> None:
    table = receipts()
    given = worked_out(table)
    amounts = (3, None, 1, CellError("#N/A"), 2, "soon", 1)
    cells = tuple(
        (*row[:3], amount) for row, amount in zip(given.rows, amounts, strict=True)
    )
    values = TableValues(cells, {}, {})

    def ordered(down: bool) -> tuple[int, ...]:
        sort = SheetSort(AMOUNT, down)
        return rows_showing(replace(table, sort=sort), values, TODAY)

    # Two that are the same stay in the order they were in.
    assert ordered(down=False) == (2, 6, 4, 0, 5, 1, 3)
    assert ordered(down=True) == (5, 0, 4, 2, 6, 1, 3)


def test_the_total_of_what_shows_uses_what_each_row_showed_before() -> None:
    share = SheetColumn(
        part_id(6),
        "Share",
        CellForm("percent"),
        saved("=[Amount]/SUM([Amount])", in_row=True),
        saved("=SUM([Amount])"),
    )
    table = receipts(extra=share, total="=SUM([Amount])")
    table = replace(table, filters=(MEALS,))
    found = seen(table)
    assert found.rows == (0, 3, 6)
    assert found.totals[AMOUNT] == pytest.approx(101.3)
    assert found.totals[share.part_id] == pytest.approx(101.3)
    # No row is hidden, so the table's own totals are right.
    assert seen(replace(table, filters=())).totals == {}


def test_a_share_of_the_whole_stays_one_when_rows_are_hidden() -> None:
    of_shares = SheetColumn(
        part_id(6),
        "Share",
        CellForm("percent"),
        saved("=[Amount]/SUM([Amount])", in_row=True),
        "=1",
    )
    table = receipts(extra=of_shares)

    tree = read_formula("=SUM([Share])", table.ids(), in_row=False)
    assert not isinstance(tree, BadFormula)
    whole = replace(of_shares, total=saved_formula(tree))
    table = replace(table, columns=(*table.columns[:-1], whole), filters=(MEALS,))
    assert seen(table).totals[whole.part_id] == pytest.approx(101.3 / 214.9)


def test_every_row_shows_while_the_formulas_can_t_be_worked_out() -> None:
    table = replace(TOTAL, filters=(MEALS,))
    (typed,) = run(work_out_or_typed(FailingCalculator(), [table], TODAY))
    assert len(rows_showing(table, typed, TODAY)) == 7


def test_a_total_that_fails_for_what_shows_says_so_and_not_the_whole() -> None:
    table = replace(TOTAL, filters=(MEALS,))
    found = run(showing(FailingCalculator(), table, worked_out(table), TODAY))
    assert isinstance(found.totals[AMOUNT], CellError)


def test_each_choice_is_counted_among_the_rows_the_other_filters_show() -> None:
    filters = (MEALS, SheetFilter(AMOUNT, low=20.0))
    table = replace(receipts(), filters=filters)
    choices, more = choices_of(table, worked_out(table), KIND, TODAY)
    assert [(each.words, each.count, each.on) for each in choices] == [
        ("Meals", 3, True),
        ("Supplies", 0, False),
        ("Travel", 2, False),
    ]
    # What was asked for is there to take off, also when its last row is gone.
    gone = replace(table, filters=(SheetFilter(KIND, ("Rent",)),))
    choices, _ = choices_of(gone, worked_out(gone), KIND, TODAY)
    assert [each.words for each in choices if each.on] == ["Rent"]
    assert more == 0


def test_what_is_asked_for_is_never_left_out_of_a_long_list() -> None:
    column = SheetColumn(WHERE, "Where", CellForm("text"))
    one = receipts().rows[0]
    shops = [f"Shop {at:04}" for at in range(MOST_CHOICES + 5)]
    many = tuple(replace(one, part_id=shop, cells={WHERE: shop}) for shop in shops)
    last = SheetFilter(WHERE, ("Shop 1004",))
    table = replace(receipts(), columns=(column,), rows=many, filters=(last,))
    values = TableValues(tuple((shop,) for shop in shops), {}, {})
    choices, more = choices_of(table, values, WHERE, TODAY)
    assert (len(choices), more) == (MOST_CHOICES, 5)
    assert [each.words for each in choices if each.on] == ["Shop 1004"]
    assert choices[-1].on


def test_the_excel_file_has_every_row_in_order_with_the_filter_on() -> None:
    table = replace(TOTAL, filters=(MEALS,), sort=SheetSort(AMOUNT))
    values = worked_out(table)
    book = sheet_book(
        "Receipts",
        PLAIN,
        [(table, values, seen(table).totals)],
        "2026-01-12T09:00:00.000000Z",
        TODAY,
    )
    data = asyncio.run(XlsxWorkbooks().write(book))
    assert isinstance(data, bytes)
    tab = openpyxl.load_workbook(io.BytesIO(data))["Receipts"]
    listed = range(5, 12)
    assert [tab[f"D{at}"].value for at in listed] == [9.2, 18.4, 22, 23.8, 31, 46.5, 64]
    hidden = [at for at in listed if tab.row_dimensions[at].hidden]
    assert [tab[f"C{at}"].value for at in hidden] == [
        "Supplies",
        "Supplies",
        "Travel",
        "Travel",
    ]
    # A CSV file has the rows as they are kept.
    assert table_csv(table, values) == table_csv(TOTAL, values)


def with_text(**said: object) -> str:
    return json.dumps({**json.loads(RECEIPTS), **said})


def refused(**said: object) -> str:
    found = FORM.read(with_text(**said), ids_from(1))
    assert isinstance(found, Unreadable)
    return "\n".join(found.problems[:-1])


def test_a_model_filters_a_table_and_every_row_stays() -> None:
    at = made(RECEIPTS)
    table = tables(at)[0]
    text = {"filter": {"column": "Where", "is": "alma"}, "sort": {"column": "Amount"}}
    edits = rewritten(at, table.part_id, text)
    assert isinstance(edits, tuple)
    # Only the table's own settings change.
    assert [type(each) for each in edits] == [ShapePart]
    after = saved_with(at, edits)
    now = tables(after)[0]
    assert now.filters == (SheetFilter(table.ids()["Where"], ("alma",)),)
    assert now.sort == SheetSort(table.ids()["Amount"])
    assert len(now.rows) == 3
    said = run(FORM.results(after))
    assert isinstance(said, tuple)
    assert "the filter shows 1 of 3 rows, and none is taken out" in said
    assert "the total of Amount in those: $30.00" in said
    # What the model reads back it can write again, and nothing changes.
    again = rewritten(after, None, FORM.written(after, FORM.scope(after, None)))
    assert again == ()
    cleared = rewritten(after, table.part_id, {"filter": [], "sort": None})
    assert isinstance(cleared, tuple)
    bare = tables(saved_with(after, cleared))[0]
    assert (bare.filters, bare.sort) == ((), None)


def test_a_filter_goes_with_its_column_and_with_its_type() -> None:
    at = made(with_text(filter=[{"column": "Amount", "from": 20}]))
    table = tables(at)[0]
    amount = table.ids()["Amount"]
    renamed = rewritten(at, amount, {"name": "Cost"})
    assert isinstance(renamed, tuple)
    assert tables(saved_with(at, renamed))[0].filters == table.filters
    days = replace(table.columns[2], form=CellForm("date"))
    parts = [
        replace(part, settings={"type": "date"})
        if part.part_id == days.part_id
        else part
        for part in at.parts
    ]
    assert tables(replace(at, parts=tuple(parts)))[0].filters == ()


@pytest.mark.parametrize(
    ("kept", "why"),
    [
        ({"column": "Shop", "is": ["Alma"]}, "The columns are Date, Where"),
        ({"column": "Where", "is": ["Alba"]}, "It has Alma, City Taxi, Rail."),
        ({"column": "Where", "from": 3}, "is written with `is`"),
        ({"column": "Amount", "is": [3]}, "is written with `from`, `to`"),
        ({"column": "Amount", "from": "much"}, "a plain number"),
        ({"column": "Amount", "to": 10**400}, "a plain number"),
        ({"column": "Date", "from": "January"}, "a day such as 2026-01-31"),
        ({"column": "Date", "during": "last week"}, "`during` is one of today"),
        ({"column": "Amount", "above": 3}, "A filter has no `above`"),
    ],
)
def test_a_filter_that_can_t_be_is_refused_with_what_would_do(
    kept: dict[str, object], why: str
) -> None:
    assert why in refused(filter=[kept])


def test_a_list_of_no_words_hides_nothing() -> None:
    at = made(with_text(filter=[{"column": "Where", "is": list[str]()}]))
    assert tables(at)[0].filters == ()


def test_two_filters_by_one_column_are_refused() -> None:
    kept = {"column": "Amount", "from": 3}
    assert "Two filters are by Amount" in refused(filter=[kept, kept])


def test_a_saved_word_whose_rows_are_gone_may_stay_in_the_filter() -> None:
    at = made(with_text(filter=[{"column": "Where", "is": ["Rail", "Alma"]}]))
    table = tables(at)[0]
    rail = rewritten(at, table.rows[2].part_id, {"Where": "Bus"})
    assert isinstance(rail, tuple)
    after = saved_with(at, rail)
    kept = [{"column": "Where", "is": ["Rail", "Bus"]}]
    assert isinstance(rewritten(after, table.part_id, {"filter": kept}), tuple)


def test_ticks_are_yes_or_no_and_an_empty_one_is_no() -> None:
    column = SheetColumn(WHERE, "Paid", CellForm("tick"))
    values = TableValues(((True,), (False,), (None,)), {}, {})
    table = replace(receipts(), columns=(column,), rows=receipts().rows[:3])
    no = replace(table, filters=(SheetFilter(WHERE, ("No",)),))
    assert rows_showing(no, values, TODAY) == (1, 2)
    choices, _ = choices_of(table, values, WHERE, TODAY)
    assert [(each.words, each.count) for each in choices] == [("No", 2), ("Yes", 1)]
