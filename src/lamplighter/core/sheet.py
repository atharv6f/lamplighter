"""What a sheet is: tables with columns, rows, and numbers worked out from them.

The artifact store keeps a sheet as parts. A table is a part, and its
columns, its rows and its numbers are the parts under it. A row's cells are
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

type CellType = Literal["text", "number", "money", "percent", "date", "tick", "choice"]
CELL_TYPES: tuple[str, ...] = get_args(CellType.__value__)
# These stand on the right and have decimals.
AMOUNTS = ("number", "money", "percent")

type SourceKind = Literal["email", "file", "web", "event", "chat"]
SOURCE_KINDS: tuple[str, ...] = get_args(SourceKind.__value__)

MOST_DECIMALS = 10
MOST_COLUMNS = 100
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
class RowSource:
    """Where a row came from, as the writer of the row said."""

    kind: SourceKind
    title: str


@dataclass(frozen=True, slots=True)
class SheetRow:
    """A row. `cells` holds what was typed or written, by the columns' ids."""

    part_id: str
    cells: JsonObject
    source: RowSource | None = None


@dataclass(frozen=True, slots=True)
class SheetTable:
    """One table, with the line that stands under its name."""

    part_id: str
    name: str
    note: str = ""
    columns: tuple[SheetColumn, ...] = ()
    numbers: tuple[SheetNumber, ...] = ()
    rows: tuple[SheetRow, ...] = ()

    def names(self) -> dict[str, str]:
        """Give each column's name by its id."""
        return {column.part_id: column.name for column in self.columns}

    def ids(self) -> dict[str, str]:
        """Give each column's id by its name."""
        return {column.name: column.part_id for column in self.columns}


@dataclass
class _Parts:
    columns: list[SheetColumn] = field(default_factory=list[SheetColumn])
    numbers: list[SheetNumber] = field(default_factory=list[SheetNumber])
    rows: list[SheetRow] = field(default_factory=list[SheetRow])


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
            case "row":
                beside.rows.append(
                    SheetRow(part.part_id, part.body, _source(part.settings))
                )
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
    )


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
    return {"note": table.note} if table.note else {}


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


def row_settings(source: RowSource | None) -> dict[str, JsonValue]:
    """Give the settings that `read_sheet` reads a row's source from."""
    if source is None:
        return {}
    return {"source": {"kind": source.kind, "title": source.title}}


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
