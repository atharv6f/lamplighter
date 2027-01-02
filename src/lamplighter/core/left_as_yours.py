"""What a job's run may change in a sheet: rows, and none of what you typed there.

You correct a row by hand because you know better than an email does. A run
that looks the same thing up again would write over that each morning, so code
takes such a cell out of its change, whatever the model asked for.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import assert_never

from lamplighter.core.row_keys import key_of
from lamplighter.core.sheet import SheetColumn, read_sheet
from lamplighter.ports import (
    ROW,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    GoBack,
    GoBackLayout,
    JsonObject,
    JsonValue,
    MovePart,
    SetLook,
    SetTitle,
    ShapePart,
    TakeBack,
    TakeOutPart,
    WriteCells,
    WritePart,
    YourHand,
)


@dataclass(frozen=True, slots=True)
class KeptYours:
    """One thing a run would have changed that you had decided yourself.

    `row` is None for a row you took out. `column` is None when it is about the
    whole row. `yours` is what the cell says and still says, and `found` what
    the run would have written. `stood` is what the cell said before you wrote in it.
    """

    row: str | None
    column: str | None
    yours: JsonValue
    found: JsonValue
    stood: JsonValue = None


@dataclass(frozen=True, slots=True)
class LeftAsYours:
    """The edits that are left, and what was taken out of them."""

    edits: tuple[ArtifactEdit, ...]
    kept: tuple[KeptYours, ...]


def changes_only_rows(edits: Sequence[ArtifactEdit], at: ArtifactAt) -> bool:
    """Say whether the edits leave the layout as it is, which rows are no part of."""
    rows = {part.part_id for part in at.parts if part.kind == ROW}
    return all(_is_of_a_row(edit, rows) for edit in edits)


def _is_of_a_row(edit: ArtifactEdit, rows: set[str]) -> bool:
    match edit:
        case AddPart():
            return edit.kind == ROW
        case WritePart() | WriteCells() | MovePart() | ShapePart() | TakeOutPart():
            return edit.part_id in rows or isinstance(edit, WriteCells)
        case SetLook() | SetTitle() | GoBack() | GoBackLayout() | TakeBack():
            return False
        case _:
            assert_never(edit)


def left_as_yours(
    edits: Sequence[ArtifactEdit], at: ArtifactAt, hand: YourHand
) -> LeftAsYours:
    """Take out of a run's edits all that would undo what you did by hand.

    `at` is the sheet the edits are worked out on. A row you took out comes back
    only when its key is another: with no key nothing says that it is the same.
    A row whose key you corrected is still the run's row of the old key, so the
    run changes that one and adds no second.
    """
    sorting = _Sorting(at, hand)
    for edit in edits:
        sorting.take(edit)
    return LeftAsYours(tuple(sorting.left), tuple(sorting.kept))


class _Sorting:
    """Goes through a run's edits, and puts each with what stays or what is yours."""

    def __init__(self, at: ArtifactAt, hand: YourHand) -> None:
        self.left: list[ArtifactEdit] = []
        self.kept: list[KeptYours] = []
        self._version, self._hand = at.version, hand
        self._rows = {part.part_id: part for part in at.parts if part.kind == ROW}
        self._keys = _Keys(
            {table.part_id: table.columns for table in read_sheet(at.parts)}
        )
        self._renamed = _renamed(self._rows, self._keys, hand)
        self._gone = {self._keys.of(row.parent, row.cells) for row in hand.taken_out}
        # What comes after a row that isn't added goes where that one would have.
        self._instead: dict[str, str] = {}

    def take(self, edit: ArtifactEdit) -> None:
        match edit:
            case AddPart(kind=kind) if kind == ROW:
                self._row(edit)
            case AddPart() | MovePart():
                self._place(edit)
            case WriteCells():
                self._cells(edit)
            case TakeOutPart(part_id=part_id) if self._hand.cells.get(part_id):
                self.kept.append(KeptYours(part_id, None, None, None))
            case _:
                self.left.append(edit)

    def _place(self, edit: AddPart | MovePart) -> None:
        after = self._instead.get(edit.after, edit.after)
        self.left.append(replace(edit, after=after))

    def _row(self, edit: AddPart) -> None:
        key = self._keys.of(edit.parent, edit.body)
        if key is not None and key in self._renamed:
            row = self._instead[edit.part_id] = self._renamed[key]
            self._cells(WriteCells(row, self._version, edit.body))
        elif key is not None and key in self._gone:
            self._instead[edit.part_id] = self._instead.get(edit.after, edit.after)
            self.kept.append(KeptYours(None, None, None, edit.body))
        else:
            self._place(edit)

    def _cells(self, edit: WriteCells) -> None:
        mine = self._hand.cells.get(edit.part_id, {})
        row = self._rows.get(edit.part_id)
        for column in sorted(edit.cells.keys() & mine.keys()):
            yours = None if row is None else row.body.get(column)
            found = edit.cells[column]
            if yours != found:
                stood = mine[column]
                self.kept.append(KeptYours(edit.part_id, column, yours, found, stood))
        rest = {name: cell for name, cell in edit.cells.items() if name not in mine}
        if rest:
            self.left.append(replace(edit, cells=rest))


type _Key = tuple[str | None, tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class _Keys:
    """Says which row of a sheet some cells are, by its table and its key."""

    columns: Mapping[str | None, Sequence[SheetColumn]]

    def of(self, table: str | None, cells: JsonObject) -> _Key | None:
        """Give the key of a row, or None when it has none."""
        key = key_of(cells, self.columns.get(table, ()))
        return (table, key) if key else None


def _renamed(
    rows: Mapping[str, ArtifactPart], keys: _Keys, hand: YourHand
) -> dict[_Key, str]:
    """Give the rows whose key you corrected, by the key they had before."""
    found: dict[_Key, str] = {}
    for row_id, before in hand.cells.items():
        row = rows.get(row_id)
        if row is None:
            continue
        was = keys.of(row.parent, {**row.body, **before})
        if was is not None and was != keys.of(row.parent, row.body):
            found[was] = row_id
    return found


def saved_kept(kept: Sequence[KeptYours]) -> list[JsonValue]:
    """Give what was left as yours for the call's saved result, for the app to show."""
    return [
        {
            "row": each.row,
            "column": each.column,
            "yours": each.yours,
            "found": each.found,
        }
        for each in kept
    ]


def written(value: JsonValue) -> str:
    """Give a cell as the model reads it in a sheet."""
    return "empty" if value is None else json.dumps(value, ensure_ascii=False)
