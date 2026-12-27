"""Working out a sheet: its rows, its totals and the numbers above it."""

import time
from dataclasses import replace

import pytest

from lamplighter.core.sheet import CellForm, SheetColumn, SheetRow, day_of
from lamplighter.core.sheet_functions import COLUMN, FUNCTIONS, OVER_MANY
from lamplighter.core.sheet_values import letters
from lamplighter.ports import CellError
from tests.artifact_kit import part_id
from tests.sheet_kit import (
    AMOUNT,
    DAY,
    MEALS,
    receipts,
    saved,
    worked_out,
)

EXTRA = part_id(6)
NUMBER = CellForm("number")


def column(formula: str, form: CellForm = NUMBER) -> SheetColumn:
    return SheetColumn(EXTRA, "Extra", form, saved(formula, in_row=True))


def last_cells(formula: str, form: CellForm = NUMBER) -> list[object]:
    return [row[-1] for row in worked_out(receipts(extra=column(formula, form))).rows]


def test_totals_and_numbers_are_over_all_rows() -> None:
    table = receipts(
        ("Meals", '=SUMIF([What for],"Meals",[Amount])'), total="=SUM([Amount])"
    )
    found = worked_out(table)
    assert found.numbers == {MEALS: pytest.approx(101.3)}
    assert found.totals == {AMOUNT: pytest.approx(214.9)}
    assert found.rows[0] == ("2026-01-11", "Alma", "Meals", 46.5)


def test_a_row_s_formula_uses_its_own_cells_and_whole_columns() -> None:
    assert last_cells("=[Amount]*2")[:2] == [93, 36.8]
    assert last_cells("=[Amount]/MAX([Amount])")[5] == 1
    # The rule is this row's own, so each kind gets its own total.
    kinds = last_cells("=SUMIF([What for],[What for],[Amount])")
    assert kinds[0] == kinds[3] == kinds[6] == pytest.approx(101.3)


def test_a_day_is_worked_with_and_comes_back_as_a_day() -> None:
    assert last_cells("=[Date]+30", CellForm("date"))[0] == "2026-02-10"
    # Today is given by the caller and not read from the machine's clock.
    assert last_cells("=TODAY()-[Date]")[:3] == [1, 1, 3]


def test_a_broken_or_lost_column_is_an_error_in_the_cells_that_use_it() -> None:
    table = receipts(extra=column("=[Amount]*2"), total="=SUM([Amount])")
    fewer = replace(table, columns=(*table.columns[:3], table.columns[4]))
    assert worked_out(fewer).rows[0][-1] == CellError("#REF!")
    broken = replace(table.columns[4], formula="=[p-0")
    damaged = replace(table, columns=(*table.columns[:4], broken))
    found = worked_out(damaged)
    assert found.rows[0][-1] == CellError("#REF!")
    assert found.totals[AMOUNT] == pytest.approx(214.9)


def test_a_table_with_no_rows_still_has_its_totals() -> None:
    table = replace(
        receipts(("All", "=SUM([Amount])"), total="=COUNT([Date])"), rows=()
    )
    found = worked_out(table)
    assert (found.rows, found.numbers, found.totals) == ((), {MEALS: 0}, {AMOUNT: 0})


def test_a_share_of_the_total_in_many_rows_is_quick() -> None:
    table = receipts(extra=column("=[Amount]/SUM([Amount])"))
    rows = tuple(
        SheetRow(part_id(1000 + at), {AMOUNT: 2.0, DAY: "2026-01-01"})
        for at in range(20_000)
    )
    began = time.monotonic()
    found = worked_out(replace(table, rows=rows))
    assert found.rows[-1][-1] == pytest.approx(1 / 20_000)
    # Adding up all rows once for each row takes over 15 seconds.
    assert time.monotonic() - began < 5


def test_the_calculator_knows_every_function_a_formula_may_use() -> None:
    for name, takes in FUNCTIONS.items():
        count = max(takes.least, len(takes.first) if name in ("SWITCH",) else 0)
        whole = name in OVER_MANY
        inputs = ",".join(
            "[Amount]" if whole or takes.kind_of(at) == COLUMN else "1"
            for at in range(count)
        )
        value = last_cells(f"={name}({inputs})")[0]
        assert value != CellError("#NAME?"), name


def test_letters_go_on_after_z() -> None:
    named = [letters(at) for at in (0, 25, 26, 701, 702)]
    assert named == ["A", "Z", "AA", "ZZ", "AAA"]


def test_a_number_that_is_no_day_gives_none() -> None:
    assert day_of(0) is None and day_of(1e9) is None
