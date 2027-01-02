"""The rows of a page: which sheet they are in, and what a page may do to them.

A page keeps nothing itself. It names one sheet, whose tables it reads and
whose rows it saves. It never names a sheet when it asks, so its script can
reach no other one.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date

from lamplighter.core.artifact_tabs import types_in
from lamplighter.core.sheet import SheetRow, SheetTable
from lamplighter.core.sheet_behind import MOST_ROWS_SHOWN, RowBehind
from lamplighter.core.sheet_shown import shown
from lamplighter.core.sheet_values import work_out
from lamplighter.ports import (
    ArtifactAt,
    ArtifactHead,
    ArtifactPart,
    CellError,
    Failure,
    JsonObject,
    JsonValue,
    SheetCalculator,
    WorkedOut,
)

# The kind of the one part a page has, and what its settings hold.
PAGE = "page"
SHEET_SETTING = "rows_in"
# The name a row's id has beside its cells.
ROW_ID = "id"


def sheet_named(parts: Sequence[ArtifactPart]) -> str | None:
    """Give the id of the sheet a page's rows are in, or None when it has none."""
    for part in parts:
        named = part.settings.get(SHEET_SETTING)
        if part.kind == PAGE and isinstance(named, str):
            return named
    return None


def rows_in(at: ArtifactAt) -> str | None:
    """Give the id of the artifact with the rows of this one, or None without any.

    A sheet has them itself, and a page in the sheet it names. Any other has them
    when one of its tabs is a sheet.
    """
    named = sheet_named(at.parts)
    has_own = "sheet" in types_in(at, None)
    if has_own and (at.head.type == "sheet" or named is None):
        return at.head.artifact_id
    return named


def may_hold_rows(page: ArtifactHead, sheet: ArtifactAt | None) -> bool:
    """Say whether the rows of the page can be in this artifact.

    A page that is not kept on this Mac may go to a model elsewhere, so it gets
    no rows of a sheet that is.
    """
    return (
        sheet is not None
        and "sheet" in types_in(sheet, None)
        and sheet.head.deleted_at is None
        and (page.kept_here or not sheet.head.kept_here)
    )


async def rows_told(
    calculator: SheetCalculator, tables: Sequence[SheetTable], today: date
) -> dict[str, JsonValue] | Failure:
    """Give every table's rows by the table's name, as the page's script gets them.

    A row has its id and a value for each column, by the column's name. A
    formula with no answer is null, as an empty cell is.
    """
    told: dict[str, JsonValue] = {}
    for table in tables:
        values = await work_out(calculator, table, today)
        if isinstance(values, Failure):
            return values
        # Of two tables with one name, the first is the one that is meant.
        told.setdefault(
            table.name,
            [
                _row_told(table, row, cells)
                for row, cells in zip(table.rows, values.rows, strict=True)
            ],
        )
    return told


def _row_told(
    table: SheetTable, row: SheetRow, cells: Sequence[WorkedOut]
) -> dict[str, JsonValue]:
    told: dict[str, JsonValue] = {
        column.name: None if isinstance(cell, CellError) else cell
        for column, cell in zip(table.columns, cells, strict=True)
    }
    # Last, so that no column can stand in for the row's own id.
    told[ROW_ID] = row.part_id
    return told


@dataclass(frozen=True, slots=True)
class RowsBehind:
    """The rows a page says a number is made from, and how many there are."""

    rows: tuple[RowBehind, ...]
    count: int


async def rows_behind(
    calculator: SheetCalculator,
    table: SheetTable,
    named: Collection[str],
    today: date,
) -> RowsBehind | Failure:
    """Give the first of the named rows, with every cell as the sheet shows it.

    The page only names rows. What they say is read here, so a page that got
    its sum wrong is found out by whoever looks.
    """
    values = await work_out(calculator, table, today)
    if isinstance(values, Failure):
        return values
    forms = [column.form for column in table.columns]
    wanted = set(named)
    counted = [
        (row.part_id, cells)
        for row, cells in zip(table.rows, values.rows, strict=True)
        if row.part_id in wanted
    ]
    return RowsBehind(
        tuple(
            RowBehind(
                row,
                tuple(
                    shown(cell, form, today.year, sign=False)
                    for cell, form in zip(cells, forms, strict=True)
                ),
            )
            for row, cells in counted[:MOST_ROWS_SHOWN]
        ),
        len(counted),
    )


@dataclass(frozen=True, slots=True)
class RowRefused:
    """Why a page's save can't be made, in words for whoever wrote the page."""

    why: str


def table_named(tables: Sequence[SheetTable], name: str) -> SheetTable | RowRefused:
    """Give the table a page's script names."""
    for table in tables:
        if table.name == name:
            return table
    return RowRefused(f"There is no table {_quoted([name])}. {_there_are(tables)}")


def row_refused(table: SheetTable, row: str) -> RowRefused | None:
    """Refuse an id that is no row of the table: a page changes nothing else."""
    if any(each.part_id == row for each in table.rows):
        return None
    return RowRefused(f"The table {_quoted([table.name])} has no such row.")


def cells_refused(table: SheetTable, cells: JsonObject) -> RowRefused | None:
    """Refuse cells whose columns are not there, or are worked out."""
    typed = {column.name for column in table.columns if column.formula is None}
    worked = {column.name for column in table.columns} - typed
    if not cells:
        return RowRefused("There is nothing to save.")
    if wrong := cells.keys() & worked:
        return RowRefused(f"{_quoted(wrong)} is worked out and can't be saved.")
    if wrong := cells.keys() - typed:
        return RowRefused(
            f"There is no column {_quoted(wrong)}. The columns are {_quoted(typed)}."
        )
    return None


def _there_are(tables: Collection[SheetTable]) -> str:
    return f"The sheet has {_quoted([table.name for table in tables])}."


def _quoted(names: Collection[str]) -> str:
    return ", ".join(f'"{name[:80]}"' for name in sorted(names)[:30]) or "none"
