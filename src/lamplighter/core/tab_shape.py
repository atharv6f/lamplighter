"""Finds the tables in a tab of a workbook: where each starts, and its header.

A tab is a plane with things put anywhere on it: a title, a table, the total
under it, another table beside. What stands together, with no empty column
between, is one group, and a row of texts over other values starts a table.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.cell_refs import column_letters
from lamplighter.core.sheet_formula import plain_name
from lamplighter.ports import ReadCell

# A row's cells by their columns, and a table's rows by their numbers.
type RowCells = Mapping[int, ReadCell]
type Rows = dict[int, RowCells]

MOST_NAME_CHARS = 120
# Whole numbers that are more likely years at the head of columns than amounts.
_YEARS = range(1900, 2101)


@dataclass(frozen=True, slots=True)
class FoundTable:
    """One table: the rows above it, its columns' names, and its rows.

    `rows` still hold a total that stands under them.
    """

    above: Rows
    header: int | None
    names: Mapping[int, str]
    rows: Rows


def one_line(value: object) -> str:
    """Give a value as a short text on one line."""
    return " ".join(str(value).split())[:MOST_NAME_CHARS].strip()


def tables_in(cells: Iterable[ReadCell]) -> tuple[FoundTable, ...]:
    """Give the tables of a tab, from left to right and then downwards."""
    found: list[FoundTable] = []
    for group in _groups(cells):
        rows: dict[int, dict[int, ReadCell]] = defaultdict(dict)
        for cell in group:
            rows[cell.row][cell.column] = cell
        found += _under_each_other({at: rows[at] for at in sorted(rows)})
    return tuple(found)


def _groups(cells: Iterable[ReadCell]) -> list[list[ReadCell]]:
    """Split the cells where a whole column between them is empty."""
    by_column: dict[int, list[ReadCell]] = defaultdict(list)
    for cell in cells:
        by_column[cell.column].append(cell)
    groups: list[list[ReadCell]] = []
    last = None
    for column in sorted(by_column):
        if last is None or column != last + 1:
            groups.append([])
        groups[-1] += by_column[column]
        last = column
    return groups


def _under_each_other(rows: Rows) -> list[FoundTable]:
    """Split a group into tables, where a new header stands under an empty row."""
    first = _first_row(rows)
    above = {at: rows[at] for at in rows if at < first}
    held = {at: rows[at] for at in rows if at >= first}
    starts = [first]
    before = first
    # The columns that hold something else than texts since the last header.
    no_texts: set[int] = set()
    for at in list(held)[1:]:
        if at > before + 1 and _is_new_header(held, at, no_texts):
            starts.append(at)
            no_texts = set()
        no_texts |= {
            column
            for column, cell in held[at].items()
            if not isinstance(cell.value, str) or cell.is_day
        }
        before = at
    ends = [*starts[1:], None]
    return [
        _table(
            above if start == first else {},
            {at: held[at] for at in held if start <= at and (end is None or at < end)},
        )
        for start, end in zip(starts, ends, strict=True)
    ]


def _first_row(rows: Rows) -> int:
    """Give the row a table starts at, past a title and a rate above it.

    That is a row of names wider than all rows over it. In a table with none
    it is the first row about as wide as the table.
    """
    widest = max(len(cells) for cells in rows.values())
    least = min(widest, max(2, (widest + 1) // 2))
    before = 0
    for at, cells in rows.items():
        if len(cells) >= least and len(cells) > before and _is_header(cells):
            return at
        before = max(before, len(cells))
    return next(at for at, cells in rows.items() if len(cells) >= least)


def _table(above: Rows, rows: Rows) -> FoundTable:
    first = next(iter(rows))
    header = first if _is_header(rows[first]) else None
    below = {at: cells for at, cells in rows.items() if at != header}
    columns = sorted({column for cells in rows.values() for column in cells})
    names = _names(columns, None if header is None else rows[first])
    return FoundTable(above, header, names, below)


def _is_header(cells: RowCells) -> bool:
    """Say whether a row holds names: texts, with years or days among them."""
    values = list(cells.values())
    return any(isinstance(cell.value, str) and not cell.is_day for cell in values) and (
        all(
            cell.formula is None
            and (isinstance(cell.value, str) or cell.value in _YEARS)
            for cell in values
        )
    )


def _is_new_header(rows: Rows, at: int, no_texts: set[int]) -> bool:
    """Say whether a row under an empty one names columns of another table.

    A row of texts alone could be one more row of a table of texts, so the
    table before must hold something else in one of the same columns.
    """
    cells = rows[at]
    named = len(cells) >= 2 and at + 1 in rows and _is_header(cells)
    return named and not no_texts.isdisjoint(cells)


def _names(columns: Sequence[int], header: RowCells | None) -> dict[int, str]:
    """Give each column a name of its own, that a formula can hold in [ ]."""
    names: dict[int, str] = {}
    taken: set[str] = set()
    for column in columns:
        cell = header.get(column) if header else None
        said = one_line("" if cell is None or cell.value is None else cell.value)
        said = said.replace("[", "(").replace("]", ")").lstrip("@_ ")
        name = own_name(said or f"Column {column_letters(column)}", taken)
        taken.add(plain_name(name))
        names[column] = name
    return names


def own_name(name: str, taken: Iterable[str]) -> str:
    """Give the name, with a number after it when another has it already."""
    held = set(taken)
    again, count = name, 1
    while plain_name(again) in held:
        count += 1
        again = f"{name[: MOST_NAME_CHARS - 5]} {count}"
    return again
