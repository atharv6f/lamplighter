"""Finds what is wrong in a table that is saved: no answers, odd cells, equal keys."""

from collections import Counter
from collections.abc import Iterator, Sequence

from lamplighter.adapters.sheet_form.cells import WrongCell, read_cell
from lamplighter.adapters.sheet_form.reading import key_of
from lamplighter.adapters.sheet_form.showing import rows_counted
from lamplighter.core.sheet import SheetColumn, SheetTable
from lamplighter.core.sheet_shown import error_words
from lamplighter.core.sheet_values import TableValues
from lamplighter.ports import CellError, WorkedOut


def table_faults(table: SheetTable, values: TableValues) -> Iterator[str]:
    """Give the faults of a table, each with the id of the part it is in."""
    for at, column in enumerate(table.columns):
        cells = [row[at] for row in values.rows]
        yield from _column_faults(table, column, cells)
        total = values.totals.get(column.part_id)
        if isinstance(total, CellError):
            yield (
                f"{column.part_id}: the total of {column.name} has no answer. "
                f"{error_words(total)}."
            )
    for number in table.numbers:
        value = values.numbers.get(number.part_id)
        if isinstance(value, CellError):
            yield (
                f"{number.part_id}: the number {number.name} has no answer. "
                f"{error_words(value)}."
            )
    yield from _mark_faults(table, values)
    yield from _equal_keys(table)


def _mark_faults(table: SheetTable, values: TableValues) -> Iterator[str]:
    for mark in table.marks:
        cells = values.marks.get(mark.part_id, ())
        # An empty text is how a formula often says no: =IF([Amount]>9,TRUE,"").
        wrong = [cell for cell in cells if cell and isinstance(cell, CellError | str)]
        if not wrong:
            continue
        why = "It comes to a text, and not to true or false."
        if isinstance(wrong[0], CellError):
            why = f"{error_words(wrong[0])}."
        yield (
            f"{mark.part_id}: the mark {mark.name} has no answer in "
            f"{rows_counted(len(wrong))}. {why}"
        )


def _column_faults(
    table: SheetTable, column: SheetColumn, cells: Sequence[WorkedOut]
) -> Iterator[str]:
    if column.formula is not None:
        wrong = [at for at, cell in enumerate(cells) if isinstance(cell, CellError)]
        if wrong:
            first = cells[wrong[0]]
            assert isinstance(first, CellError)
            yield (
                f"{column.part_id}: the formula of {column.name} has no answer in "
                f"{rows_counted(len(wrong))}. {error_words(first)}. The first is "
                f"{table.rows[wrong[0]].part_id}."
            )
        return
    for row in table.rows:
        try:
            read_cell(row.cells.get(column.part_id), column.form)
        except WrongCell as wrong:
            # One line for a column is enough to go and look at it.
            yield f"{row.part_id}: its cell in {column.name} {wrong}"
            return


def _equal_keys(table: SheetTable) -> Iterator[str]:
    keys = Counter(key_of(row.cells, table.columns) for row in table.rows)
    for key, count in keys.items():
        if key and count > 1:
            yield (
                f"{table.part_id}: {rows_counted(count)} have the same key, "
                f"{', '.join(key)}. A key finds one row."
            )
            return
