"""The cells of a row: which columns they are in, and the words a search finds."""

import json
from collections.abc import Mapping, Sequence
from typing import cast

from lamplighter.adapters.sqlite.artifact_rows import Contents, PartRows
from lamplighter.ports import (
    COLUMN,
    ROW,
    JsonObject,
    JsonValue,
    saved_json,
)


def cells_of(contents: Contents | None) -> JsonObject:
    """Give a row's cells by their columns' ids. A row that is not there has none.

    Raises ValueError for a saved body that is damaged.
    """
    return cells_in(None if contents is None else contents.body)


def cells_in(body: str | None) -> JsonObject:
    """Give the cells of a row's saved body, or none for no body.

    Raises ValueError for one that is damaged.
    """
    if body is None:
        return {}
    cells = json.loads(body)
    if not isinstance(cells, dict):
        raise ValueError("a row's body holds no cells")
    return cast(JsonObject, cells)


def same_cell(one: JsonValue, other: JsonValue) -> bool:
    """Say whether two cells are saved as the same text.

    Python says that 1, 1.0 and True are equal, and a cell that goes from
    one to another did change.
    """
    return saved_json(one) == saved_json(other)


def columns_beside(rows: PartRows, parent: str | None) -> tuple[str, ...]:
    """Give the columns under `parent` now, in order."""
    # The kind is written out, since the index of the columns alone is used
    # only for a question that names it. A long list is asked for each row.
    found = rows.connection.execute(
        "SELECT part_id FROM artifact_layouts WHERE artifact_id = ? AND parent IS ?"
        f" AND kind = '{COLUMN}' AND until IS NULL ORDER BY place",
        (rows.artifact_id, parent),
    )
    return tuple(part_id for (part_id,) in found)


def row_contents(cells: JsonObject, columns: Sequence[str]) -> Contents:
    """Give a row's contents, with the words of the cells whose column is there."""
    kept = {column: cell for column, cell in cells.items() if cell is not None}
    shown = (_words_in(kept.get(column)) for column in columns)
    return Contents(saved_json(kept), ", ".join(filter(None, shown)))


def rows_beside(rows: PartRows, parent: str | None) -> tuple[str, ...]:
    """Give the rows under `parent` now, in order."""
    found = rows.connection.execute(
        "SELECT part_id FROM artifact_layouts WHERE artifact_id = ? AND parent IS ?"
        " AND kind = ? AND until IS NULL ORDER BY place",
        (rows.artifact_id, parent, ROW),
    )
    return tuple(part_id for (part_id,) in found)


def write_row_words(
    rows: PartRows, parent: str | None, part_ids: Sequence[str]
) -> None:
    """Work out again what a search finds in these rows, which are under `parent`."""
    columns = columns_beside(rows, parent)
    for part_id in part_ids:
        rows.write_contents(
            part_id, row_contents(cells_of(rows.contents(part_id)), columns)
        )


def _words_in(cell: JsonValue) -> str:
    # A cell can be a list, such as the choices picked. A tick has no words.
    if cell is None or isinstance(cell, bool):
        return ""
    if isinstance(cell, Mapping):
        return " ".join(filter(None, map(_words_in, cell.values())))
    if isinstance(cell, (list, tuple)):
        return " ".join(filter(None, map(_words_in, cell)))
    return str(cell)
