"""Works out every formula of a sheet's tables, through the calculator."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import partial
from itertools import chain
from typing import cast

from lamplighter.core.sheet import (
    CellForm,
    SheetColumn,
    SheetRow,
    SheetTable,
    day_number,
    day_of,
)
from lamplighter.core.sheet_beside import tables_used
from lamplighter.core.sheet_formula import (
    BadFormula,
    Call,
    Named,
    Node,
    read_saved_formula,
    written,
)
from lamplighter.ports import (
    CellError,
    CellValue,
    Failure,
    Formula,
    JsonValue,
    SheetCalculator,
    WorkedOut,
)

# What a cell shows when its formula names a column that was taken out.
GONE = CellError("#REF!")
# What a formula's cell shows when the whole table couldn't be worked out.
NOT_WORKED_OUT = CellError("not worked out")


@dataclass(frozen=True, slots=True)
class TableValues:
    """What a table shows: each cell, each column's total and each number.

    `rows` are in the table's order, and hold the cells in the order of its
    columns. The totals are by the column's id, and the numbers by their own.
    `marks` holds what each mark's formula came to in every row, by the mark's
    id. A day is written `2026-01-11`. `why_not` says why the formulas couldn't be
    worked out, and then only what was typed is there.
    """

    rows: "Cells"
    totals: Mapping[str, WorkedOut]
    numbers: Mapping[str, WorkedOut]
    why_not: str | None = None
    marks: Mapping[str, tuple[WorkedOut, ...]] = field(
        default_factory=dict[str, tuple[WorkedOut, ...]]
    )


def letters(place: int) -> str:
    """Give a column's letters in Excel by its place from 0: A, B, and after Z, AA."""
    name = ""
    left = place + 1
    while left:
        left, letter = divmod(left - 1, 26)
        name = chr(ord("A") + letter) + name
    return name


@dataclass(frozen=True, slots=True)
class Places:
    """Where a table's columns and rows stand, to write a formula with places.

    `first` is the number of the first row, and `last` of the last one. `beside` has
    the place of each whole column of another table that a formula can use.
    """

    columns: Mapping[str, str]
    first: int
    last: int
    beside: Mapping[str, str] = field(default_factory=dict[str, str])

    def of(self, named: Named, row: int | None) -> str:
        """Give the place of a whole column, or of its cell in the row."""
        letter = self.columns.get(named.column)
        if letter is not None:
            return self.whole(letter) if named.whole else f"{letter}{row}"
        return self.beside.get(named.column, GONE.code) if named.whole else GONE.code

    def whole(self, letter: str) -> str:
        """Give the place of all rows of a column."""
        return f"${letter}${self.first}:${letter}${self.last}"

    def wholes(self) -> dict[str, str]:
        """Give the place of each whole column of the table, by its id."""
        return {part_id: self.whole(letter) for part_id, letter in self.columns.items()}


def places_of(
    columns: Sequence[SheetColumn], rows: int, first: int, left: int = 0
) -> Places:
    """Give the places of a table whose first of `rows` rows is number `first`.

    `left` is how many columns stand to the left of it.
    """
    named = {column.part_id: letters(at) for at, column in enumerate(columns, left)}
    # A column of no rows still needs a cell to name, which is empty.
    return Places(named, first, first + max(rows, 1) - 1)


type Cells = tuple[tuple[WorkedOut, ...], ...]


@dataclass(frozen=True, slots=True)
class GridAnswers:
    """What the cells of a grid came to.

    `rows` are each table's own, by its id. `below` are the cells below the rows, and
    `asked` the columns that were asked for beside them.
    """

    rows: Mapping[str, Cells]
    below: tuple[WorkedOut, ...]
    asked: Cells = ()


@dataclass
class TableGrid:
    """The cells to hand to the calculator: the table's rows, then all the rest.

    The other tables its formulas use stand to the right of it. What stands below
    the rows is one cell each, in the first column. A part of a row's formula that
    is the same for every row, such as `SUM([Cost])`, gets such a cell too.
    Otherwise each of 5,000 rows would add up 5,000.
    """

    table: SheetTable
    today: date
    tables: Mapping[str, tuple[SheetTable, Places]] = field(init=False)
    _below: dict[str, int] = field(default_factory=dict[str, int])

    def __post_init__(self) -> None:
        """Work out where everything stands."""
        left = 0
        laid: list[tuple[SheetTable, Places]] = []
        for table in (self.table, *tables_used(self.table)):
            laid.append((table, places_of(table.columns, len(table.rows), 1, left)))
            left += len(table.columns)
        whole = {
            part_id: place
            for _, places in laid
            for part_id, place in places.wholes().items()
        }
        self.tables = {
            table.part_id: (table, replace(places, beside=whole))
            for table, places in laid
        }

    @property
    def _last(self) -> int:
        return max(places.last for _, places in self.tables.values())

    def below(self, formula: str) -> int:
        """Give a formula a cell of its own, and say which one it is, from 0."""
        return self._below.setdefault(formula, len(self._below))

    def total(self, tree: Node) -> int:
        """Give a cell of its own to a formula that belongs to no row."""
        return self.below(self.text(tree, None))

    def text(self, tree: Node, row: int | None, table_id: str | None = None) -> str:
        """Write a formula with places. What is the same in each row is shared.

        `table_id` is the table whose row it is, when it isn't the grid's own.
        """
        places = self.tables[table_id or self.table.part_id][1]

        def shared(call: Call) -> str | None:
            if call.name == "TODAY":
                # The clock is ours, so a test and a second look give the same.
                return str(day_number(self.today.isoformat()))
            if row is None or not _same_in_each_row(call):
                return None
            return self.place_below(self.below(self.text(call, None)))

        return written(tree, lambda named: places.of(named, row), shared)

    def place_below(self, at: int) -> str:
        """Give the place of a cell below the rows."""
        return f"$A${self._last + 1 + at}"

    async def worked_out(
        self, calculator: SheetCalculator, asked: Sequence[Sequence[Formula]] = ()
    ) -> GridAnswers | Failure:
        """Give what each cell comes to. `asked` are more columns, at the right."""
        held = [
            row_cells(table, partial(self.text, table_id=part_id))
            for part_id, (table, _) in self.tables.items()
        ]
        widths = [len(table.columns) for table, _ in self.tables.values()]
        lines = (
            (
                *chain.from_iterable(
                    rows[at] if at < len(rows) else (None,) * width
                    for rows, width in zip(held, widths, strict=True)
                ),
                *(column[at] if at < len(column) else None for column in asked),
            )
            for at in range(self._last)
        )
        rows = tuple(lines)
        below = tuple((Formula(f"={text}"),) for text in self._below)
        found = await calculator.work_out((*rows, *below))
        if isinstance(found, Failure):
            return found
        return self._answers(found, [len(column) for column in asked])

    def _answers(self, found: Cells, asked: Sequence[int]) -> GridAnswers:
        """Take what the calculator gave apart again."""
        rows: dict[str, Cells] = {}
        left = 0
        for part_id, (table, _) in self.tables.items():
            right = left + len(table.columns)
            rows[part_id] = tuple(row[left:right] for row in found[: len(table.rows)])
            left = right
        return GridAnswers(
            rows,
            tuple(row[0] for row in found[self._last :]),
            tuple(
                tuple(row[left + at] for row in found[:length])
                for at, length in enumerate(asked)
            ),
        )


def _same_in_each_row(call: Call) -> bool:
    """Say whether a function uses a whole column and nothing of its own row."""
    named: list[Named] = []
    written(call, lambda each: named.append(each) or "")
    return any(each.whole for each in named) and all(each.whole for each in named)


def cell_value(value: JsonValue, form: CellForm) -> CellValue:
    """Give what a formula sees of a saved cell. A day is its number."""
    match value:
        case str() if form.type == "date":
            try:
                return day_number(value)
            except ValueError:
                return value
        case None | bool() | int() | float() | str():
            return value
        case _:
            return None


def shown_value(value: WorkedOut, form: CellForm) -> WorkedOut:
    """Give what a formula came to as a cell of this form would hold it."""
    if form.type == "date" and type(value) in (int, float):
        return day_of(float(cast(float, value))) or CellError("#NUM!")
    return value


def row_cells(
    table: SheetTable, text: Callable[[Node, int], str]
) -> tuple[tuple[CellValue | Formula, ...], ...]:
    """Give the table's cells for the calculator, by `text`'s writing of formulas."""
    trees = {
        column.part_id: read_saved_formula(column.formula, in_row=True)
        for column in table.columns
        if column.formula is not None
    }

    def cell(column: SheetColumn, saved: JsonValue, at: int) -> CellValue | Formula:
        tree = trees.get(column.part_id)
        if tree is None:
            return cell_value(saved, column.form)
        # A formula is checked before it is saved, so a bad one is damaged.
        broken = isinstance(tree, BadFormula)
        return Formula(f"={GONE.code if broken else text(tree, at + 1)}")

    return tuple(
        tuple(
            cell(column, row.cells.get(column.part_id), at) for column in table.columns
        )
        for at, row in enumerate(table.rows)
    )


async def work_out(
    calculator: SheetCalculator, table: SheetTable, today: date
) -> TableValues | Failure:
    """Work out all that a table shows."""
    marked = _with_marks(table)
    grid = TableGrid(marked, today)
    asked = {
        column.part_id: (column.total, column.form)
        for column in table.columns
        if column.total is not None
    }
    asked |= {each.part_id: (each.formula, each.form) for each in table.numbers}
    below: dict[str, int] = {}
    for part_id, (formula, _) in asked.items():
        tree = read_saved_formula(formula, in_row=False)
        if not isinstance(tree, BadFormula):
            below[part_id] = grid.total(tree)
    found = await grid.worked_out(calculator)
    if isinstance(found, Failure):
        return found
    cells, others = found.rows[table.part_id], found.below
    answers = {
        part_id: shown_value(others[below[part_id]], form) if part_id in below else GONE
        for part_id, (_, form) in asked.items()
    }
    forms = [column.form for column in table.columns]
    marks = {
        mark.part_id: tuple(row[at] for row in cells)
        for at, mark in enumerate(table.marks, start=len(forms))
    }
    return TableValues(
        # The marks' columns come last, and are no part of what is shown.
        tuple(tuple(map(shown_value, row, forms)) for row in cells),
        {c.part_id: answers[c.part_id] for c in table.columns if c.part_id in answers},
        {each.part_id: answers[each.part_id] for each in table.numbers},
        marks=marks,
    )


def _with_marks(table: SheetTable) -> SheetTable:
    """Give the table with a column at its end for each mark's formula."""
    columns = (
        SheetColumn(mark.part_id, "", CellForm("tick"), mark.formula)
        for mark in table.marks
    )
    return replace(table, columns=(*table.columns, *columns))


async def work_out_or_typed(
    calculator: SheetCalculator, tables: Sequence[SheetTable], today: date
) -> list[TableValues]:
    """Work out every table, and give what was typed in one that can't be.

    A sheet that is too heavy must still open, or nobody could make it lighter.
    After one failed no more are tried, since each may take as long to fail.
    """
    given: list[TableValues] = []
    failed: Failure | None = None
    for table in tables:
        if failed is None:
            found = await work_out(calculator, table, today)
            if not isinstance(found, Failure):
                given.append(found)
                continue
            failed = found
        given.append(_typed(table, failed.message))
    return given


def _typed(table: SheetTable, why_not: str) -> TableValues:
    def cell(row: SheetRow, column: SheetColumn) -> WorkedOut:
        if column.formula is not None:
            return NOT_WORKED_OUT
        return cell_text(row.cells.get(column.part_id))

    return TableValues(
        tuple(
            tuple(cell(row, column) for column in table.columns) for row in table.rows
        ),
        {c.part_id: NOT_WORKED_OUT for c in table.columns if c.total is not None},
        {each.part_id: NOT_WORKED_OUT for each in table.numbers},
        why_not,
    )


def cell_text(value: JsonValue) -> WorkedOut:
    """Give a saved cell as a value to show. What is damaged is empty."""
    return value if isinstance(value, bool | int | float | str) else None
