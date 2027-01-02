"""What a row of a sheet is found again by, when it is written a second time."""

from collections.abc import Iterable

from lamplighter.core.sheet import SheetColumn
from lamplighter.core.sheet_formula import plain_name
from lamplighter.ports import JsonObject


def key_of(cells: JsonObject, columns: Iterable[SheetColumn]) -> tuple[str, ...]:
    """Give what a row is found again by. It is empty when the row has no key."""
    kept = [cells.get(column.part_id) for column in columns if column.key]
    if all(cell is None for cell in kept):
        return ()
    return tuple("" if cell is None else plain_name(str(cell)) for cell in kept)


def named_by(cells: JsonObject, columns: Iterable[SheetColumn]) -> str | None:
    """Give what you know a row by: its key, or its first cell with words. Or None."""
    listed = [(column.key, cells.get(column.part_id)) for column in columns]
    said = [(key, str(cell)) for key, cell in listed if cell not in (None, "")]
    of_key = [words for key, words in said if key]
    return ", ".join(of_key or [words for _, words in said[:1]]) or None
