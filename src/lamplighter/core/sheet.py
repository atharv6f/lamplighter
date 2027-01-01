"""What a sheet is: tables with columns, rows, and numbers worked out from them.

The artifact store keeps a sheet as parts. A table is a part, and its
columns, its rows, its numbers and its marks are the parts under it. A row's cells are
kept by their columns' ids. This file turns the parts into a sheet to work
with, and says what each part's settings are.
"""

import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal, TypeIs, cast, get_args

from lamplighter.ports import ArtifactPart, JsonObject, JsonValue

# The kinds of part only a sheet has. The store knows COLUMN and ROW.
TABLE = "table"
NUMBER = "number"
MARK = "mark"

type CellType = Literal["text", "number", "money", "percent", "date", "tick", "choice"]
CELL_TYPES: tuple[str, ...] = get_args(CellType.__value__)
# These stand on the right and have decimals.
AMOUNTS = ("number", "money", "percent")

type SourceKind = Literal["email", "file", "web", "event", "chat"]
SOURCE_KINDS: tuple[str, ...] = get_args(SourceKind.__value__)

type MarkColor = Literal["yellow", "orange", "red", "green", "blue"]
MARK_COLORS: tuple[str, ...] = get_args(MarkColor.__value__)
# What a row holds that no mark of its table may color.
NO_MARK: Literal["none"] = "none"

type Period = Literal[
    "today", "this week", "before this week", "this month", "this year"
]
PERIODS: tuple[str, ...] = get_args(Period.__value__)
# The types whose cells are filtered by what they say. All others are by from and to.
IN_WORDS = ("text", "choice", "tick")

MOST_DECIMALS = 10
MOST_COLUMNS = 100
# Each has a formula in every row. More colors than this say nothing any more.
MOST_MARKS = 20
MOST_ROWS = 20_000
# Up to here a number keeps every digit it was written with.
MOST_AMOUNT = 1e15
MOST_CURRENCY_CHARS = 4

# The day Excel counts from. 1 is 31 December 1899 there, and from March 1900
# on its count is right.
_DAY_ZERO = date(1899, 12, 30)
_MOST_DAYS = (date.max - _DAY_ZERO).days


@dataclass(frozen=True, slots=True)
class CellForm:
    """What a cell holds and how it is written.

    `decimals` is None for as many as the number has. `currency` is a sign
    such as `$`, for money. `choices` is for a choice.
    """

    type: CellType = "text"
    decimals: int | None = None
    currency: str = ""
    choices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SheetColumn:
    """A column. `formula` works out each of its cells, and `total` the one below.

    Both hold the columns' ids. A row is found again by its `key` columns.
    """

    part_id: str
    name: str
    form: CellForm = CellForm()
    formula: str | None = None
    total: str | None = None
    key: bool = False


@dataclass(frozen=True, slots=True)
class SheetNumber:
    """A number shown by itself above the table, such as the total for meals."""

    part_id: str
    name: str
    formula: str
    form: CellForm = CellForm("number")


@dataclass(frozen=True, slots=True)
class SheetMark:
    """A color for each row its formula is true in. `name` says what it means.

    `formula` holds the columns' ids. Rows that come later are marked too.
    """

    part_id: str
    name: str
    color: MarkColor
    formula: str


@dataclass(frozen=True, slots=True)
class SheetFilter:
    """Which rows show, by one column. It hides the others and changes nothing.

    `one_of` are the words a cell may say, `""` for an empty one. `low` and
    `high` are amounts, or days as `2026-01-31`, and both ends are in. `during`
    is for days, and moves on as time does. Only one of the three ways is used.
    """

    column: str
    one_of: tuple[str, ...] | None = None
    low: float | str | None = None
    high: float | str | None = None
    during: Period | None = None


@dataclass(frozen=True, slots=True)
class SheetSort:
    """The column the rows are shown in the order of. They stay where they are."""

    column: str
    down: bool = False


@dataclass(frozen=True, slots=True)
class RowSource:
    """Where a row came from, as the writer of the row said."""

    kind: SourceKind
    title: str


@dataclass(frozen=True, slots=True)
class SheetRow:
    """A row. `cells` holds what was typed or written, by the columns' ids.

    `mark` is the row's own color, whatever the table's marks say of it. It is
    NO_MARK for a row that none of them may color.
    """

    part_id: str
    cells: JsonObject
    source: RowSource | None = None
    mark: MarkColor | Literal["none"] | None = None


@dataclass(frozen=True, slots=True)
class SheetTable:
    """One table, with the line that stands under its name.

    `beside` are the other tables its formulas can use, by what they are called there.
    """

    part_id: str
    name: str
    note: str = ""
    columns: tuple[SheetColumn, ...] = ()
    numbers: tuple[SheetNumber, ...] = ()
    rows: tuple[SheetRow, ...] = ()
    marks: tuple[SheetMark, ...] = ()
    filters: tuple[SheetFilter, ...] = ()
    sort: SheetSort | None = None
    beside: "Mapping[str, SheetTable]" = field(default_factory=dict[str, "SheetTable"])

    def names(self) -> dict[str, str]:
        """Give each column's name by its id."""
        return {column.part_id: column.name for column in self.columns}

    def ids(self) -> dict[str, str]:
        """Give each column's id by its name."""
        return {column.name: column.part_id for column in self.columns}

    def names_in_formulas(self) -> dict[str, str]:
        """Give each column a formula can use by its id: `Amount`, or `Costs!Amount`."""
        return {
            **{
                column.part_id: f"{name}!{column.name}"
                for name, table in self.beside.items()
                for column in table.columns
            },
            **self.names(),
        }

    def ids_beside(self) -> dict[str, str]:
        """Give each column of the other tables by its name there: `Costs!Amount`.

        A table that goes by the name of its tab is found by its own name too.
        """
        named = [(table.name, table) for table in self.beside.values()]
        return {
            f"{name}!{column.name}": column.part_id
            for name, table in (*named, *self.beside.items())
            for column in table.columns
        }


@dataclass
class _Parts:
    columns: list[SheetColumn] = field(default_factory=list[SheetColumn])
    numbers: list[SheetNumber] = field(default_factory=list[SheetNumber])
    rows: list[SheetRow] = field(default_factory=list[SheetRow])
    marks: list[SheetMark] = field(default_factory=list[SheetMark])


def read_sheet(parts: Iterable[ArtifactPart]) -> tuple[SheetTable, ...]:
    """Give the tables of a sheet from its parts, which come in reading order."""
    tables: dict[str, ArtifactPart] = {}
    under: dict[str | None, _Parts] = {}
    for part in parts:
        beside = under.setdefault(part.parent, _Parts())
        match part.kind:
            case "table":
                tables[part.part_id] = part
            case "column":
                beside.columns.append(_column(part))
            case "number":
                beside.numbers.append(_number(part))
            case "mark":
                beside.marks.append(_mark(part))
            case "row":
                beside.rows.append(_row(part))
            case _:
                continue
    return tuple(
        _table(part, under.get(part_id, _Parts())) for part_id, part in tables.items()
    )


def _table(part: ArtifactPart, held: _Parts) -> SheetTable:
    return SheetTable(
        part.part_id,
        part.name,
        _text(part.settings, "note"),
        tuple(held.columns),
        tuple(held.numbers),
        tuple(held.rows),
        tuple(held.marks),
        _filters(part.settings, held.columns),
        _sort(part.settings, held.columns),
    )


def _filters(
    settings: JsonObject, columns: Iterable[SheetColumn]
) -> tuple[SheetFilter, ...]:
    """Give the saved filters. One whose column is gone, or of another type, isn't."""
    listed = settings.get("filter")
    types: dict[str, CellType] = {c.part_id: c.form.type for c in columns}
    found = map(_filter, listed) if isinstance(listed, list | tuple) else ()
    return tuple(
        each
        for each in found
        if each is not None and fits(each, types.get(each.column))
    )


def fits(kept: SheetFilter, of: CellType | None) -> bool:
    """Say whether a filter can be used on a column of this type."""
    if kept.one_of is not None:
        return of in IN_WORDS
    if of == "date":
        return not isinstance(kept.low, float) and not isinstance(kept.high, float)
    ends_are_days = isinstance(kept.low, str) or isinstance(kept.high, str)
    return of in AMOUNTS and kept.during is None and not ends_are_days


def _filter(saved: JsonValue) -> SheetFilter | None:
    if not isinstance(saved, Mapping):
        return None
    words, during = saved.get("is"), saved.get("during")
    return SheetFilter(
        _text(saved, "column"),
        tuple(map(str, words)) if isinstance(words, list | tuple) else None,
        _end(saved.get("from")),
        _end(saved.get("to")),
        cast(Period, during) if during in PERIODS else None,
    )


def _end(saved: JsonValue) -> float | str | None:
    if isinstance(saved, int | float) and not isinstance(saved, bool):
        return float(saved)
    return saved if isinstance(saved, str) else None


def _sort(settings: JsonObject, columns: Iterable[SheetColumn]) -> SheetSort | None:
    saved = settings.get("sort")
    if not isinstance(saved, Mapping):
        return None
    column = _text(saved, "column")
    there = any(each.part_id == column for each in columns)
    return SheetSort(column, saved.get("down") is True) if there else None


def _column(part: ArtifactPart) -> SheetColumn:
    return SheetColumn(
        part.part_id,
        part.name,
        _form(part.settings),
        _text(part.settings, "formula") or None,
        _text(part.settings, "total") or None,
        part.settings.get("key") is True,
    )


def _number(part: ArtifactPart) -> SheetNumber:
    formula = _text(part.settings, "formula")
    return SheetNumber(part.part_id, part.name, formula, _form(part.settings))


def _mark(part: ArtifactPart) -> SheetMark:
    color = part.settings.get("color")
    formula = _text(part.settings, "formula")
    return SheetMark(
        part.part_id, part.name, color if is_color(color) else "yellow", formula
    )


def _row(part: ArtifactPart) -> SheetRow:
    mark = part.settings.get("mark")
    kept = mark if is_color(mark) else NO_MARK if mark == NO_MARK else None
    return SheetRow(part.part_id, part.body, _source(part.settings), kept)


def is_color(value: JsonValue) -> TypeIs[MarkColor]:
    """Say whether a value is a color a row can be marked with."""
    return value in MARK_COLORS


def is_currency(text: str) -> bool:
    """Say whether a text is short and plain enough to stand beside an amount.

    It goes into an Excel number format, where quotes and signs mean things.
    """
    return len(text) <= MOST_CURRENCY_CHARS and all(
        letter.isalpha() or unicodedata.category(letter) == "Sc" for letter in text
    )


def is_decimals(value: JsonValue) -> TypeIs[int]:
    """Say whether a value is a number of decimals a cell can be written with."""
    return type(value) is int and 0 <= value <= MOST_DECIMALS


def _form(settings: JsonObject) -> CellForm:
    kind = _text(settings, "type")
    decimals = settings.get("decimals")
    choices = settings.get("choices")
    currency = _text(settings, "currency")
    return CellForm(
        cast(CellType, kind) if kind in CELL_TYPES else "text",
        decimals if is_decimals(decimals) else None,
        currency if is_currency(currency) else "",
        tuple(map(str, choices)) if isinstance(choices, list | tuple) else (),
    )


def _source(settings: JsonObject) -> RowSource | None:
    told = settings.get("source")
    if not isinstance(told, Mapping):
        return None
    kind = told.get("kind")
    if kind not in SOURCE_KINDS:
        return None
    return RowSource(cast(SourceKind, kind), _text(told, "title"))


def _text(settings: JsonObject, name: str) -> str:
    value = settings.get(name)
    return value if isinstance(value, str) else ""


def table_settings(table: SheetTable) -> dict[str, JsonValue]:
    """Give the settings that `read_sheet` reads this table from."""
    settings: dict[str, JsonValue] = {"note": table.note} if table.note else {}
    if table.filters:
        settings["filter"] = [filter_said(each, each.column) for each in table.filters]
    if table.sort is not None:
        settings["sort"] = sort_said(table.sort, table.sort.column)
    return settings


def filter_said(kept: SheetFilter, column: str) -> dict[str, JsonValue]:
    """Give a filter as it is saved, with this for its column: an id, or a name."""
    said: dict[str, JsonValue] = {"column": column}
    if kept.one_of is not None:
        said["is"] = list(kept.one_of)
    if kept.low is not None:
        said["from"] = kept.low
    if kept.high is not None:
        said["to"] = kept.high
    if kept.during is not None:
        said["during"] = kept.during
    return said


def sort_said(sort: SheetSort, column: str) -> dict[str, JsonValue]:
    """Give the order of the rows as it is saved, with this for its column."""
    return {"column": column, "down": sort.down}


def form_settings(form: CellForm) -> dict[str, JsonValue]:
    """Give the settings that `read_sheet` reads this form from."""
    settings: dict[str, JsonValue] = {"type": form.type}
    if form.decimals is not None:
        settings["decimals"] = form.decimals
    if form.currency:
        settings["currency"] = form.currency
    if form.choices:
        settings["choices"] = list(form.choices)
    return settings


def column_settings(column: SheetColumn) -> dict[str, JsonValue]:
    """Give the settings that `read_sheet` reads this column from."""
    settings = form_settings(column.form)
    if column.formula is not None:
        settings["formula"] = column.formula
    if column.total is not None:
        settings["total"] = column.total
    if column.key:
        settings["key"] = True
    return settings


def number_settings(number: SheetNumber) -> dict[str, JsonValue]:
    """Give the settings that `read_sheet` reads this number from."""
    return {**form_settings(number.form), "formula": number.formula}


def mark_settings(mark: SheetMark) -> dict[str, JsonValue]:
    """Give the settings that `read_sheet` reads this mark from."""
    return {"color": mark.color, "formula": mark.formula}


def row_settings(row: SheetRow) -> dict[str, JsonValue]:
    """Give the settings that `read_sheet` reads a row's source and mark from."""
    settings: dict[str, JsonValue] = {}
    if row.source is not None:
        settings["source"] = {"kind": row.source.kind, "title": row.source.title}
    if row.mark is not None:
        settings["mark"] = row.mark
    return settings


def day_number(day: str) -> int:
    """Give the number Excel has for a day written `2026-01-11`.

    Raises ValueError for a text that is no day.
    """
    return (date.fromisoformat(day) - _DAY_ZERO).days


def day_of(number: float) -> str | None:
    """Give the day of Excel's number, or None when there is no such day."""
    if not 1 <= number <= _MOST_DAYS:
        return None
    return date.fromordinal(_DAY_ZERO.toordinal() + int(number)).isoformat()
