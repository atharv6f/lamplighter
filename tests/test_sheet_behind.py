"""What is behind a number: the rows it counts, and where they came from."""

import asyncio
from dataclasses import replace

import pytest

from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.core.sheet import CellForm, RowSource, SheetColumn, SheetTable
from lamplighter.core.sheet_behind import Behind, CameFrom, PartOfNumber, behind
from tests.artifact_kit import part_id
from tests.sheet_kit import AMOUNT, MEALS, TODAY, WHERE, receipts, row_id, saved

EXTRA = part_id(6)


def ask(table: SheetTable, pressed: str) -> Behind | None:
    found = asyncio.run(behind(IronCalcCalculator(()), table, pressed, TODAY))
    assert found is None or isinstance(found, Behind), found
    return found


def of(formula: str) -> Behind:
    found = ask(receipts(("Number", formula)), MEALS)
    assert found is not None
    return found


def rows_of(part: PartOfNumber) -> list[int]:
    return [int(row.part_id[2:], 16) - 100 for row in part.rows]


def test_a_total_with_a_rule_shows_the_rows_that_fit_it() -> None:
    found = of('=SUMIF([What for],"Meals",[Amount])')
    assert (found.name, found.value) == ("Number", "$101.30")
    (part,) = found.parts
    assert part.words == "Total of Amount, What for is Meals"
    assert part.value == "$101.30"
    assert [row.cells for row in part.rows] == [
        ("Alma", "January 11", "46.50"),
        ("Alma", "January 8", "31.00"),
        ("Café Nord", "January 4", "23.80"),
    ]
    assert found.came_from == (
        CameFrom("email", 3, ("Receipt 0", "Receipt 3", "Receipt 6")),
    )


@pytest.mark.parametrize(
    ("formula", "rows"),
    [
        ("=SUM([Amount])", [0, 1, 2, 3, 4, 5, 6]),
        ('=SUMIFS([Amount],[What for],"meals",[Amount],">25")', [0, 3]),
        ('=COUNTIFS([Where],"*a*")', [0, 2, 3, 5, 6]),
        ('=COUNTIF([Date],">="&DATE(2026,1,9))', [0, 1, 2]),
        ("=MAX([Amount])", [5]),
        ("=COUNTA([Where])", [0, 1, 2, 3, 4, 5, 6]),
        ('=AVERAGEIF([What for],"Travel",[Amount])', [2, 5]),
    ],
)
def test_the_rows_are_the_ones_the_formula_counts(
    formula: str, rows: list[int]
) -> None:
    (part,) = of(formula).parts
    assert (rows_of(part), part.count) == (rows, len(rows))


def test_a_total_passes_over_texts_and_the_commonest_source_is_first() -> None:
    table = receipts(("All", "=SUM([Amount])"))
    first, second, third, *_ = table.rows
    rows = (
        replace(first, source=RowSource("file", "Bank.pdf")),
        second,
        replace(third, cells={**third.cells, AMOUNT: "soon"}),
        table.rows[3],
    )
    found = ask(replace(table, rows=rows), MEALS)
    assert found is not None
    assert rows_of(found.parts[0]) == [0, 1, 3]
    assert len(found.parts[0].columns) == len(found.parts[0].rows[0].cells) > 1
    assert found.parts[0].columns[-1] == "Amount"
    assert [(each.kind, each.count) for each in found.came_from] == [
        ("email", 2),
        ("file", 1),
    ]


def test_a_number_from_two_others_shows_both() -> None:
    found = of('=SUM([Amount])-SUMIF([What for],"Meals",[Amount])')
    assert found.value == "$113.60"
    assert [(part.value, part.count) for part in found.parts] == [
        ("$214.90", 7),
        ("$101.30", 3),
    ]


def test_a_rule_with_no_plain_words_is_shown_as_the_formula() -> None:
    (part,) = of('=COUNTIF([Amount],">25")').parts
    assert part.words == 'COUNTIF([Amount],">25")'


def test_a_cell_shows_what_it_is_worked_out_from_and_its_own_source() -> None:
    formula = saved("=[Amount]/SUM([Amount])", in_row=True)
    share = SheetColumn(EXTRA, "Share", CellForm("percent", decimals=0), formula)
    found = ask(receipts(extra=share), f"{row_id(5)}.{EXTRA}")
    assert found is not None
    assert (found.name, found.value) == ("Share", "30%")
    assert [(part.words, part.value) for part in found.parts] == [
        ("Amount", "$64.00"),
        ("Total of Amount", "$214.90"),
    ]
    assert found.came_from == (CameFrom("email", 1, ("Receipt 5",)),)


def test_a_typed_cell_shows_its_source_alone() -> None:
    found = ask(receipts(), f"{row_id(0)}.{WHERE}")
    assert found == Behind("Where", "Alma", (), (CameFrom("email", 1, ("Receipt 0",)),))


def test_a_column_s_total_can_be_pressed_and_what_isn_t_there_gives_none() -> None:
    table = receipts(total="=SUM([Amount])")
    found = ask(table, AMOUNT)
    assert found is not None and found.value == "$214.90"
    for lost in (WHERE, part_id(99), f"{part_id(99)}.{WHERE}", f"{row_id(0)}.p-x"):
        assert ask(table, lost) is None


def test_many_rows_are_cut_and_counted() -> None:
    table = receipts(("All", "=SUM([Amount])"))
    rows = tuple(
        replace(table.rows[0], part_id=row_id(at), source=None) for at in range(80)
    )
    found = ask(replace(table, rows=rows), MEALS)
    assert found is not None
    assert (len(found.parts[0].rows), found.parts[0].count) == (50, 80)
    assert found.came_from == ()
