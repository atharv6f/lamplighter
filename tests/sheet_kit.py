"""Made-up sheets, and a short way to work one out in a test."""

import asyncio
from datetime import date

from lamplighter.adapters import XlsxWorkbooks
from lamplighter.adapters.ironcalc_calculator import IronCalcCalculator
from lamplighter.adapters.sheet_form import SheetForm
from lamplighter.core.sheet import (
    CellForm,
    RowSource,
    SheetColumn,
    SheetNumber,
    SheetRow,
    SheetTable,
)
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.core.sheet_formula import BadFormula, read_formula, saved_formula
from lamplighter.core.sheet_values import TableValues, work_out
from lamplighter.ports import Failure, Grid
from tests.artifact_kit import part_id

TODAY = date(2026, 1, 12)
# The form for a test that gives a run what it makes artifacts with, and works
# out no sheet: its calculator has no wall to run behind.
NO_SHEETS = SheetForm(IronCalcCalculator(()), lambda: TODAY)
NO_EXCEL = ExcelMaker(IronCalcCalculator(()), XlsxWorkbooks())
MONEY = CellForm("money", currency="$")
TABLE, DAY, WHERE, KIND, AMOUNT = map(part_id, range(1, 6))
IDS = {"Date": DAY, "Where": WHERE, "What for": KIND, "Amount": AMOUNT}
MEALS, SHARE = part_id(10), part_id(11)

_RECEIPTS = (
    ("2026-01-11", "Alma", "Meals", 46.5),
    ("2026-01-11", "Fern & Co", "Supplies", 18.4),
    ("2026-01-09", "City Taxi", "Travel", 22),
    ("2026-01-08", "Alma", "Meals", 31),
    ("2026-01-06", "Post office", "Supplies", 9.2),
    ("2026-01-05", "Rail", "Travel", 64),
    ("2026-01-04", "Café Nord", "Meals", 23.8),
)


class FailingCalculator:
    """Works nothing out, as when a sheet is too heavy for this Mac."""

    asked = 0

    async def work_out(self, grid: Grid) -> Failure:
        """Give the failure, whatever the grid is."""
        self.asked += 1
        return Failure("too_large", "none", "This sheet takes too long.", "made_up")


def saved(formula: str, in_row: bool = False) -> str:
    """Give a formula that names the receipts' columns in the form it is saved in."""
    tree = read_formula(formula, IDS, in_row)
    assert not isinstance(tree, BadFormula), tree
    return saved_formula(tree)


def row_id(number: int) -> str:
    """Give the id of a receipt's row, the first being 0."""
    return part_id(100 + number)


def receipts(
    *numbers: tuple[str, str],
    extra: SheetColumn | None = None,
    total: str | None = None,
) -> SheetTable:
    """Give seven receipts, with numbers above them by name and formula."""
    columns = (
        SheetColumn(DAY, "Date", CellForm("date")),
        SheetColumn(WHERE, "Where"),
        SheetColumn(KIND, "What for"),
        SheetColumn(AMOUNT, "Amount", MONEY, total=total and saved(total)),
    )
    return SheetTable(
        TABLE,
        "Receipts",
        "January",
        columns if extra is None else (*columns, extra),
        tuple(
            SheetNumber(part_id(10 + at), name, saved(formula), MONEY)
            for at, (name, formula) in enumerate(numbers)
        ),
        tuple(
            SheetRow(
                row_id(at),
                dict(zip(IDS.values(), cells, strict=True)),
                RowSource("email", f"Receipt {at}"),
            )
            for at, cells in enumerate(_RECEIPTS)
        ),
    )


def worked_out(table: SheetTable) -> TableValues:
    """Work a table out with the real calculator."""
    found = asyncio.run(work_out(IronCalcCalculator(()), table, TODAY))
    assert isinstance(found, TableValues), found
    return found
