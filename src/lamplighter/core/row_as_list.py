"""Reads a row of a sheet that a model replaces as the list it was shown. Pure.

A reading gives each row as its cells in the order of the columns. In the sheet's own
text a cell has its column's name, so the words of a list are never found there.
"""

import json
from collections.abc import Sequence
from typing import cast

from lamplighter.core.sheet import SheetColumn, SheetRow, read_sheet
from lamplighter.ports import ArtifactPart, JsonObject, JsonValue


def cells_changed(
    parts: Sequence[ArtifactPart], row_id: str, old: str, new: str
) -> JsonObject | None:
    """Give the cells in which a row's new list differs, each by its column's name.

    None when the texts are no lists of this row, when `old` is not what those cells
    hold now, and when a cell that is worked out would be another.
    """
    was, now = _list_in(old), _list_in(new)
    for table in read_sheet(parts):
        for row in table.rows:
            if row.part_id == row_id:
                if not len(was) == len(now) == len(table.columns):
                    return None
                cells = zip(table.columns, was, now, strict=True)
                changed = [(c, a, b) for c, a, b in cells if not _same(a, b)]
                if not all(_holds(row, column, said) for column, said, _ in changed):
                    return None
                return {column.name: said for column, _, said in changed} or None
    return None


def _holds(row: SheetRow, column: SheetColumn, said: JsonValue) -> bool:
    return _same(row.cells.get(column.part_id), said)


def _same(one: JsonValue, other: JsonValue) -> bool:
    # To Python a ticked box is the number 1.
    return one == other and isinstance(one, bool) == isinstance(other, bool)


def _list_in(text: str) -> list[JsonValue]:
    try:
        value: object = json.loads(text)
    except (ValueError, RecursionError):
        return []
    return cast(list[JsonValue], value) if isinstance(value, list) else []
