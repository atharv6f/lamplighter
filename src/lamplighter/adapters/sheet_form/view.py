"""Reads and writes which rows of a table show, and in what order."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import cast

from lamplighter.adapters.sheet_form.problems import Problems, as_list, as_object
from lamplighter.core.sheet import (
    IN_WORDS,
    MOST_AMOUNT,
    PERIODS,
    CellType,
    Period,
    SheetColumn,
    SheetFilter,
    SheetSort,
    SheetTable,
    filter_said,
    fits,
    sort_said,
)
from lamplighter.core.sheet_filter import words_of
from lamplighter.core.sheet_formula import plain_name
from lamplighter.core.sheet_values import cell_text
from lamplighter.ports import JsonObject, JsonValue

_FILTER_KEYS = frozenset({"column", "is", "from", "to", "during"})
_SORT_KEYS = frozenset({"column", "down"})
_MOST_WORDS_TOLD = 12


def with_view(table: SheetTable, given: JsonObject, problems: Problems) -> SheetTable:
    """Give the table with the filter and the sort its text says.

    What it says nothing of stays, unless the column it is by has gone.
    """
    types: dict[str, CellType] = {c.part_id: c.form.type for c in table.columns}
    filters = tuple(
        each for each in table.filters if fits(each, types.get(each.column))
    )
    sort = table.sort if table.sort and table.sort.column in types else None
    if "filter" in given:
        filters = _filters(table, given["filter"], problems)
    if "sort" in given:
        sort = _sort(table, given["sort"], problems)
    return replace(table, filters=filters, sort=sort)


def is_view(table: SheetTable, given: JsonObject) -> bool:
    """Say whether a text says only which rows show and in what order.

    A table may have a column named so, and then it is a row.
    """
    columns = {plain_name(column.name) for column in table.columns}
    return bool(given) and given.keys() <= {"filter", "sort"} - columns


def view_written(table: SheetTable) -> dict[str, JsonValue]:
    """Give the filter and the sort as a model writes them."""
    names, said = table.names(), dict[str, JsonValue]()
    if table.filters:
        said["filter"] = [
            {
                key: _as_typed(value)
                for key, value in filter_said(each, names[each.column]).items()
            }
            for each in table.filters
        ]
    if table.sort is not None:
        said["sort"] = sort_said(table.sort, names[table.sort.column])
    return said


def _as_typed(value: JsonValue) -> JsonValue:
    """Give 40.0 as 40, which is how it was written and how it is looked for again."""
    whole = isinstance(value, float) and value.is_integer()
    return int(value) if whole else value


def _filters(
    table: SheetTable, value: JsonValue, problems: Problems
) -> tuple[SheetFilter, ...]:
    # A model writes one filter alone about as often as a list of one.
    alone = isinstance(value, dict)
    listed = [value] if alone else as_list(value or [], "`filter`")
    found = [_filter(table, each, problems) for each in listed]
    read = tuple(each for each in found if each is not None)
    columns = [each.column for each in read]
    for column_id in {each for each in columns if columns.count(each) > 1}:
        problems.add(
            f"Two filters are by {table.names()[column_id]}. Write one, with all it is."
        )
    return read


def _filter(
    table: SheetTable, value: JsonValue, problems: Problems
) -> SheetFilter | None:
    given = as_object(value, "A filter")
    column = _column(table, given, _FILTER_KEYS, "A filter", problems)
    if column is None:
        return None
    if column.form.type in IN_WORDS:
        if set(given) != {"column", "is"}:
            problems.add(
                f"A filter by {column.name} is written with `is`, a list of what its "
                f"cells say. {_told(_said(table, column))}"
            )
            return None
        return _by_words(table, column, given["is"], problems)
    return _by_range(column, given, problems)


def _by_words(
    table: SheetTable, column: SheetColumn, value: JsonValue, problems: Problems
) -> SheetFilter | None:
    listed = value if isinstance(value, list | tuple) else [value]
    if not listed:
        # Nothing asked for is no filter. It would hide every row.
        return None
    asked = [_words(each) for each in listed]
    if column.formula is None and table.rows:
        # A word that no row says would leave an empty table, and nobody would
        # know why. One that is saved already may have lost its rows since.
        before = [each for each in table.filters if each.column == column.part_id]
        there = _said(table, column)
        known = {plain_name(each) for each in (*there, *column.form.choices)}
        known |= {plain_name(w) for each in before for w in each.one_of or ()}
        for words in asked:
            if plain_name(words) not in known:
                problems.add(
                    f"No row says {words[:40] or 'nothing'} in {column.name}. "
                    f"{_told(there)}"
                )
    return SheetFilter(column.part_id, tuple(asked))


def _words(value: JsonValue) -> str:
    match value:
        case None:
            return ""
        case bool():
            return "Yes" if value else "No"
        case _:
            return str(value)


def _said(table: SheetTable, column: SheetColumn) -> list[str]:
    """Give each thing the cells of a column say, once."""
    if column.formula is not None:
        return []
    cells = (cell_text(row.cells.get(column.part_id)) for row in table.rows)
    return list(
        {plain_name(w): w for w in (words_of(c, column) for c in cells)}.values()
    )


def _told(words: Sequence[str]) -> str:
    said = [each[:40] for each in words if each][:_MOST_WORDS_TOLD]
    return f"It has {', '.join(said)}." if said else ""


def _by_range(
    column: SheetColumn, given: JsonObject, problems: Problems
) -> SheetFilter | None:
    is_day = column.form.type == "date"
    if is_day and "during" in given:
        during = given["during"]
        if during in PERIODS and set(given) == {"column", "during"}:
            return SheetFilter(column.part_id, during=cast(Period, during))
        problems.add(
            f"`during` is one of {', '.join(PERIODS)}, and stands without from and to."
        )
        return None
    if "is" in given or "during" in given or not given.keys() & {"from", "to"}:
        during = ', or "during": "this week"' if is_day else ""
        problems.add(
            f"A filter by {column.name} is written with `from`, `to` or both{during}. "
            "Both ends are in it."
        )
        return None
    end = _day if is_day else _amount
    low, high = (end(given.get(name)) for name in ("from", "to"))
    for name, read in (("from", low), ("to", high)):
        if given.get(name) is not None and read is None:
            form = "a day such as 2026-01-31" if is_day else "a plain number, 1234.5"
            problems.add(f"`{name}` of the filter by {column.name} is {form}.")
    if low is None and high is None:
        return None
    return SheetFilter(column.part_id, None, low, high)


def _day(value: JsonValue) -> str | None:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        return None


def _amount(value: JsonValue) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    # Compared before it is made a float, which a longer number has no room in.
    return float(value) if abs(value) <= MOST_AMOUNT else None


def _sort(table: SheetTable, value: JsonValue, problems: Problems) -> SheetSort | None:
    if value is None:
        return None
    given = as_object(value, "`sort`")
    column = _column(table, given, _SORT_KEYS, "`sort`", problems)
    return column and SheetSort(column.part_id, given.get("down") is True)


def _column(
    table: SheetTable,
    given: JsonObject,
    keys: frozenset[str],
    what: str,
    problems: Problems,
) -> SheetColumn | None:
    """Give the column a filter or a sort names."""
    for name in given.keys() - keys:
        problems.add(f"{what} has no `{name[:40]}`. It has {', '.join(sorted(keys))}.")
    named = plain_name(str(given.get("column", "")))
    for column in table.columns:
        if plain_name(column.name) == named:
            return column
    names = ", ".join(column.name for column in table.columns)
    problems.add(f"{what} needs the `column` it is by. The columns are {names}.")
    return None
