"""Works out the store's edits that make one sheet into another."""

from bisect import bisect_left
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from lamplighter.core.sheet import (
    NUMBER,
    TABLE,
    SheetTable,
    column_settings,
    number_settings,
    row_settings,
    table_settings,
)
from lamplighter.ports import (
    COLUMN,
    FIRST,
    LAST,
    ROW,
    AddPart,
    ArtifactEdit,
    JsonValue,
    MovePart,
    ShapePart,
    TakeOutPart,
    WriteCells,
)


@dataclass(frozen=True, slots=True)
class _Thing:
    """A table, or a column, a number or a row of one, as the store keeps it."""

    part_id: str
    kind: str
    parent: str | None
    name: str = ""
    settings: Mapping[str, JsonValue] = field(default_factory=dict[str, JsonValue])
    cells: Mapping[str, JsonValue] = field(default_factory=dict[str, JsonValue])


def table_edits(
    old: Sequence[SheetTable], new: Sequence[SheetTable], read_at: int
) -> tuple[ArtifactEdit, ...]:
    """Give the edits that make the old tables the new ones.

    A thing is the same one when its id is. What stays in its order isn't moved.
    """
    before = {table.part_id: _lists_of(table) for table in old}
    edits = list(_edits_of(_tables(old), _tables(new), read_at))
    for table in new:
        there = before.get(table.part_id, ((), (), ()))
        # The columns go first, since the rows' cells name them.
        for was, now in zip(there, _lists_of(table), strict=True):
            edits += _edits_of(was, now, read_at)
    return tuple(edits)


def _tables(tables: Sequence[SheetTable]) -> tuple[_Thing, ...]:
    return tuple(
        _Thing(each.part_id, TABLE, None, each.name, table_settings(each))
        for each in tables
    )


def _lists_of(table: SheetTable) -> tuple[tuple[_Thing, ...], ...]:
    """Give the columns, the numbers and the rows of a table."""
    parent = table.part_id
    ids = [column.part_id for column in table.columns]
    return (
        tuple(
            _Thing(each.part_id, COLUMN, parent, each.name, column_settings(each))
            for each in table.columns
        ),
        tuple(
            _Thing(each.part_id, NUMBER, parent, each.name, number_settings(each))
            for each in table.numbers
        ),
        tuple(
            _Thing(
                row.part_id,
                ROW,
                parent,
                settings=row_settings(row.source),
                cells={key: row.cells.get(key) for key in ids},
            )
            for row in table.rows
        ),
    )


def _edits_of(
    old: Sequence[_Thing], new: Sequence[_Thing], read_at: int
) -> Iterator[ArtifactEdit]:
    """Give the edits for one list of things of one kind."""
    before = {thing.part_id: thing for thing in old}
    after = {thing.part_id for thing in new}
    for thing in old:
        if thing.part_id not in after:
            yield TakeOutPart(thing.part_id, read_at)
    places = {thing.part_id: at for at, thing in enumerate(old)}
    stay = _in_order([places.get(thing.part_id) for thing in new])
    # The first one goes before those that stay. With none to stay before,
    # it goes last, behind the parts of other kinds.
    place = FIRST if stay else LAST
    for at, thing in enumerate(new):
        was = before.get(thing.part_id)
        if was is None:
            yield _added(thing, place)
        else:
            if at not in stay:
                yield MovePart(thing.part_id, read_at, thing.parent, place)
            yield from _changed(was, thing, read_at)
        place = thing.part_id


def _added(thing: _Thing, after: str) -> AddPart:
    cells = {key: value for key, value in thing.cells.items() if value is not None}
    return AddPart(
        thing.part_id,
        thing.kind,
        thing.parent,
        after,
        cells,
        name=thing.name,
        settings=thing.settings,
    )


def _changed(was: _Thing, now: _Thing, read_at: int) -> Iterator[ArtifactEdit]:
    if (was.name, was.settings) != (now.name, now.settings):
        yield ShapePart(now.part_id, read_at, now.name, now.settings)
    other = {
        key: value
        for key, value in now.cells.items()
        if not _same(was.cells.get(key), value)
    }
    if other:
        yield WriteCells(now.part_id, read_at, other)


def _in_order(places: Sequence[int | None]) -> frozenset[int]:
    """Give which of these can stay: the most that are in rising order already."""
    ends: list[int] = []
    end_at: list[int] = []
    before: dict[int, int | None] = {}
    for at, place in enumerate(places):
        if place is None:
            continue
        length = bisect_left(ends, place)
        before[at] = end_at[length - 1] if length else None
        ends[length : length + 1] = [place]
        end_at[length : length + 1] = [at]
    stay: list[int] = []
    at = end_at[-1] if end_at else None
    while at is not None:
        stay.append(at)
        at = before[at]
    return frozenset(stay)


def _same(one: JsonValue, other: JsonValue) -> bool:
    # In Python True is 1, and a tick is no number.
    return one == other and isinstance(one, bool) == isinstance(other, bool)
