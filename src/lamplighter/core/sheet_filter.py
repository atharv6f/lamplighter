"""Says which rows of a table show and in what order, by its filters and its sort.

A filter only hides. The table keeps every row where it is, and its formulas
count them all.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from lamplighter.core.sheet import (
    AMOUNTS,
    IN_WORDS,
    Period,
    SheetColumn,
    SheetFilter,
    SheetRow,
    SheetTable,
)
from lamplighter.core.sheet_formula import plain_name
from lamplighter.core.sheet_shown import cell_shown
from lamplighter.core.sheet_values import NOT_WORKED_OUT, TableValues, work_out
from lamplighter.ports import CellError, Failure, SheetCalculator, WorkedOut

# More can't be looked through in a card. How many are left out is said.
MOST_CHOICES = 1_000
_MOST_CHOICE_CHARS = 200_000


@dataclass(frozen=True, slots=True)
class Showing:
    """What is seen of a table.

    `rows` are the places of the rows that show, in the order they do. `totals`
    are the columns' totals of those rows alone. It is empty when no row is
    hidden, since the table's own totals are right then.
    """

    rows: tuple[int, ...]
    totals: Mapping[str, WorkedOut] = field(default_factory=dict[str, WorkedOut])


@dataclass(frozen=True, slots=True)
class Choice:
    """Something the cells of a column say, and how many of its rows say it.

    `on` is whether the column's filter shows such rows. Without a filter all are.
    """

    words: str
    count: int
    on: bool


async def showing(
    calculator: SheetCalculator, table: SheetTable, values: TableValues, today: date
) -> Showing:
    """Say what is seen of a table, and what that comes to."""
    rows = rows_showing(table, values, today)
    if len(rows) == len(table.rows) or not values.totals:
        return Showing(rows)
    totals = await work_out(calculator, only_these(table, values, rows), today)
    if isinstance(totals, Failure):
        return Showing(rows, dict.fromkeys(values.totals, NOT_WORKED_OUT))
    return Showing(rows, _with_errors(values.totals, totals.totals))


def _with_errors(
    whole: Mapping[str, WorkedOut], some: Mapping[str, WorkedOut]
) -> dict[str, WorkedOut]:
    """Keep the error of a total that has one: a cell with none is an error too,
    and is empty where the rows were taken out to be added up."""
    return {
        part_id: whole[part_id]
        if isinstance(whole[part_id], CellError)
        else some[part_id]
        for part_id in whole
    }


def rows_showing(
    table: SheetTable, values: TableValues, today: date
) -> tuple[int, ...]:
    """Give the places of the rows that show, in the order they do.

    When the formulas couldn't be worked out all rows show: a filter by such a
    column would hide them all.
    """
    if values.why_not is not None:
        return tuple(range(len(table.rows)))
    shows = _rows_kept(table, values, table.filters, today)
    return tuple(at for at in rows_in_order(table, values) if at in shows)


def rows_in_order(table: SheetTable, values: TableValues) -> tuple[int, ...]:
    """Give the places of all rows in the order of the table's sort.

    Empty cells and those with no answer come last, whichever way it goes.
    """
    every = range(len(table.rows))
    if table.sort is None:
        return tuple(every)
    of = [column.part_id for column in table.columns].index(table.sort.column)
    cells = [_sort_key(row[of], table.columns[of]) for row in values.rows]
    said = [at for at in every if cells[at] is not None]
    rest = [at for at in every if cells[at] is None]
    said.sort(key=lambda at: cells[at] or (0, ""), reverse=table.sort.down)
    return (*said, *rest)


def _sort_key(value: WorkedOut, column: SheetColumn) -> tuple[float, str] | None:
    """Give what a cell is ordered by: amounts by size, and texts by letter."""
    if column.form.type == "tick":
        return (float(value is True), "")
    if value is None or value == "" or isinstance(value, CellError):
        return None
    if isinstance(value, str):
        # In a column of amounts, a text comes after them all.
        return (float("inf"), plain_name(value))
    return (float(value), "")


def _rows_kept(
    table: SheetTable,
    values: TableValues,
    filters: Sequence[SheetFilter],
    today: date,
) -> frozenset[int]:
    kept = range(len(table.rows))
    ids = [column.part_id for column in table.columns]
    for each in filters:
        of = ids.index(each.column)
        column, test = table.columns[of], _Test(each, today)
        kept = [at for at in kept if test.passes(values.rows[at][of], column)]
    return frozenset(kept)


@dataclass
class _Test:
    """Tests cells against one filter."""

    kept: SheetFilter
    today: date
    words: frozenset[str] = field(init=False)
    ends: tuple[float | str | None, float | str | None] = field(init=False)

    def __post_init__(self) -> None:
        self.words = frozenset(map(plain_name, self.kept.one_of or ()))
        self.ends = ends_of(self.kept, self.today)

    def passes(self, value: WorkedOut, column: SheetColumn) -> bool:
        """Say whether the row of this cell shows."""
        if self.kept.one_of is not None:
            return plain_name(words_of(value, column)) in self.words
        low, high = self.ends
        if column.form.type in AMOUNTS:
            if isinstance(value, bool | str | CellError) or value is None:
                return False
            return not (
                (isinstance(low, float) and value < low)
                or (isinstance(high, float) and value > high)
            )
        if not isinstance(value, str) or not _is_day(value):
            return False
        # Days written this way stand in the order of their texts.
        return not (
            (isinstance(low, str) and value < low)
            or (isinstance(high, str) and value > high)
        )


def _is_day(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def words_of(value: WorkedOut, column: SheetColumn) -> str:
    """Give what a cell says, for a filter by words. An empty tick is a no."""
    if column.form.type == "tick":
        return "Yes" if value is True else "No"
    # No year is needed: a column of days is never filtered by its words.
    return cell_shown(value, column, this_year=0)


def ends_of(
    kept: SheetFilter, today: date
) -> tuple[float | str | None, float | str | None]:
    """Give the first and the last value a filter lets through."""
    if kept.during is None:
        return kept.low, kept.high
    first, last = _days_of(kept.during, today)
    return first and first.isoformat(), last.isoformat()


def _days_of(period: Period, today: date) -> tuple[date | None, date]:
    monday = today - timedelta(days=today.weekday())
    match period:
        case "today":
            return today, today
        case "this week":
            return monday, monday + timedelta(days=6)
        case "before this week":
            return None, monday - timedelta(days=1)
        case "this month":
            # The 28th and four days are always in the next month.
            next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
            return today.replace(day=1), next_month - timedelta(days=1)
        case "this year":
            return today.replace(month=1, day=1), today.replace(month=12, day=31)


def only_these(
    table: SheetTable, values: TableValues, rows: Sequence[int]
) -> SheetTable:
    """Give a table of these rows alone, with every worked-out cell written in it.

    Worked out anew over fewer rows, a share of the whole would be a share of
    what shows.
    """
    ids = [column.part_id for column in table.columns]

    def written(at: int) -> SheetRow:
        cells = {
            part_id: None if isinstance(value, CellError) else value
            for part_id, value in zip(ids, values.rows[at], strict=True)
        }
        return replace(table.rows[at], cells=cells)

    return replace(
        table,
        columns=tuple(replace(column, formula=None) for column in table.columns),
        numbers=(),
        marks=(),
        rows=tuple(map(written, rows)),
        filters=(),
        sort=None,
    )


def choices_of(
    table: SheetTable, values: TableValues, column_id: str, today: date
) -> tuple[tuple[Choice, ...], int]:
    """Give what the cells of a column say, to choose from, and how many are left out.

    Each is counted among the rows that the other columns' filters show.
    """
    of = [column.part_id for column in table.columns].index(column_id)
    column = table.columns[of]
    if column.form.type not in IN_WORDS:
        return (), 0
    others = [each for each in table.filters if each.column != column_id]
    asked = [w for f in table.filters if f.column == column_id for w in f.one_of or ()]
    kept = _rows_kept(table, values, others, today)
    names: dict[str, str] = {}
    counts: Counter[str] = Counter()
    for at, row in enumerate(values.rows):
        words = words_of(row[of], column)
        plain = plain_name(words)
        names.setdefault(plain, words)
        counts[plain] += at in kept
    # What is asked for stays in the list, also when no row says it any more.
    for words in asked:
        names.setdefault(plain_name(words), words)
    chosen = frozenset(map(plain_name, asked))
    # One that is left out couldn't be kept with the next choice.
    first = sorted(names, key=lambda plain: (plain not in chosen, not plain, plain))
    chars, found = 0, list[str]()
    for plain in first[:MOST_CHOICES]:
        chars += len(plain)
        if chars > _MOST_CHOICE_CHARS:
            break
        found.append(plain)
    # The empty one comes last.
    found.sort(key=lambda plain: (not plain, plain))
    choices = (
        Choice(names[plain], counts[plain], not chosen or plain in chosen)
        for plain in found
    )
    return tuple(choices), len(names) - len(found)
