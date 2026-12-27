"""Puts an artifact's parts back as they were, inside one save's transaction.

Nothing is undone in the rows themselves: a part put back gets a new row,
so going back is a version like any other and can be taken back too.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from lamplighter.adapters.sqlite.artifact_cells import cells_of, same_cell
from lamplighter.adapters.sqlite.artifact_edits import (
    Editing,
    changed_under,
    clash,
    written_beside,
)
from lamplighter.adapters.sqlite.artifact_rows import Contents, Layout, PartRows
from lamplighter.ports import (
    ROW,
    Failure,
    saved_json,
)


@dataclass(frozen=True, slots=True)
class _Then:
    """How a part was: where it was and what it held, or None when not there."""

    layout: Layout | None
    contents: Contents | None


def go_back(editing: Editing, to: int, read_at: int) -> Failure | None:
    """Make every part as it was at version `to`."""
    rows = editing.rows
    then = {p: _then(rows, p, to) for p in rows.changed_after(to)}
    differs = [p for p, was in then.items() if was != _now(rows, p)]
    changed = [p for p in differs if _changed(rows, p, read_at)]
    if changed:
        return clash(changed)
    _put_all(editing, {part_id: then[part_id] for part_id in differs})
    return None


def go_back_layout(editing: Editing, to: int, read_at: int) -> Failure | None:
    """Make the layout as it was at version `to`, and keep every row there can be."""
    rows = editing.rows
    then: dict[str, Layout | None] = {}
    for part_id in rows.changed_after(to):
        newest = rows.newest_layout(part_id)
        was = rows.layout_at(part_id, to)
        if newest is None or newest.layout.kind == ROW or was == rows.layout(part_id):
            continue
        then[part_id] = was
    going = [p for p, was in then.items() if was is None]
    changed = [p for p in then if rows.layout_changed_since(p, read_at)]
    for top in set(_tops_of(rows, going).values()):
        changed += changed_under(rows, top, read_at)
    leaving = [p for p in then if _leaves_its_list(rows, p, to)]
    changed += written_beside(rows, leaving, read_at)
    if changed:
        return clash(changed)
    came_back = _put_layouts(editing, then)
    for part_id in going:
        _keep_rows(editing, part_id, to)
    _end_all(editing, going)
    for part_id, ended_at in came_back.items():
        _bring_rows(editing, part_id, ended_at)
    return None


def take_back(editing: Editing, version: int, read_at: int) -> Failure | None:
    """Make what `version` changed as it was before it.

    What later versions up to `read_at` changed in the same places is lost.
    """
    rows = editing.rows
    before = {p: _then(rows, p, version - 1) for p in rows.changed_in(version)}
    after = {p: _then(rows, p, version) for p in before}
    changed = [
        p for p in before if _changed_again(rows, p, before[p], after[p], read_at)
    ]
    added = [p for p, was in before.items() if was.layout is None]
    going, moved_in = _under_added(rows, added, version)
    changed += [p for p in going - set(added) if _changed(rows, p, read_at)]
    changed += [p for p in moved_in if rows.layout_changed_since(p, read_at)]
    put_back = moved_in | {p for p in before if before[p].layout != after[p].layout}
    leaving = [p for p in put_back | going if _leaves_its_list(rows, p, version - 1)]
    changed += written_beside(rows, leaving, read_at)
    if changed:
        return clash(changed)
    back = {
        p: _merged(rows, p, before[p], after[p])
        for p in before
        if before[p].layout is not None
    }
    for part_id in moved_in:
        was = back.get(part_id, _now(rows, part_id))
        layout = rows.layout_at(part_id, version - 1)
        back[part_id] = _Then(layout, was.contents)
    _put_all(editing, back)
    _end_all(editing, going)
    return None


def _under_added(
    rows: PartRows, added: Collection[str], version: int
) -> tuple[set[str], set[str]]:
    # Gives what goes with the parts the version added, and the parts right
    # under those that were there before it, which go back to where they were.
    going: set[str] = set()
    moved_in: set[str] = set()
    waiting = [part_id for part_id in added if rows.layout(part_id) is not None]
    while waiting:
        part_id = waiting.pop()
        if part_id in going:
            continue
        going.add(part_id)
        for below in rows.children(part_id):
            if rows.layout_at(below, version - 1) is None:
                waiting.append(below)
            else:
                moved_in.add(below)
    return going, moved_in


def _leaves_its_list(rows: PartRows, part_id: str, to: int) -> bool:
    now, was = rows.layout(part_id), rows.layout_at(part_id, to)
    return now is not None and (was is None or was.parent != now.parent)


def _then(rows: PartRows, part_id: str, version: int) -> _Then:
    return _Then(rows.layout_at(part_id, version), rows.contents_at(part_id, version))


def _now(rows: PartRows, part_id: str) -> _Then:
    return _Then(rows.layout(part_id), rows.contents(part_id))


def _changed(rows: PartRows, part_id: str, read_at: int) -> bool:
    return rows.layout_changed_since(part_id, read_at) or rows.contents_changed_since(
        part_id, read_at
    )


def _put_all(editing: Editing, then: dict[str, _Then]) -> None:
    # Those that go are taken out one by one and not with all under them: a
    # part under one of them may have a place elsewhere.
    _end_all(editing, [p for p, was in then.items() if was.layout is None])
    there = {p: was for p, was in then.items() if was.layout is not None}
    for part_id, was in there.items():
        if was.layout is not None:
            editing.put(part_id, was.layout)
    # A row's words need its columns, so the contents come after every layout.
    for part_id, was in there.items():
        if was.layout is not None and was.contents is not None:
            editing.fill(part_id, was.layout, was.contents)


def _end_all(editing: Editing, going: Collection[str]) -> None:
    # Each goes with the highest part above it that goes too, so that a list
    # that comes back later can bring its rows.
    for part_id, top in _tops_of(editing.rows, going).items():
        editing.end_one(part_id, None if top == part_id else top)


def _tops_of(rows: PartRows, going: Collection[str]) -> dict[str, str]:
    # Gives the highest part above each one that goes too, or the part itself.
    leaving = set(going)
    tops: dict[str, str] = {}
    for part_id in going:
        climbed = [part_id]
        while climbed[-1] not in tops:
            here = climbed[-1]
            layout = rows.layout(here)
            if layout is None or layout.parent not in leaving:
                tops[here] = here
            else:
                climbed.append(layout.parent)
        tops.update(dict.fromkeys(climbed, tops[climbed[-1]]))
    return tops


def _put_layouts(editing: Editing, then: dict[str, Layout | None]) -> dict[str, int]:
    # Gives each part that came back, and the version that had ended it.
    rows = editing.rows
    came_back: dict[str, int] = {}
    for part_id, was in then.items():
        if was is None:
            continue
        newest = rows.newest_layout(part_id)
        held = rows.newest_contents(part_id)
        if newest is not None and newest.until is not None:
            came_back[part_id] = newest.until
        editing.put(part_id, was)
        if held is not None:
            editing.fill(part_id, was, held)
    return came_back


def _keep_rows(editing: Editing, going: str, to: int) -> None:
    # A row of a list that goes returns to the list it was in at `to`. One
    # that was in none goes with this list, and comes back with it.
    rows = editing.rows
    for part_id in rows.children(going):
        layout = rows.layout(part_id)
        if layout is None or layout.kind != ROW:
            continue
        was = rows.layout_at(part_id, to)
        if was is not None:
            held = rows.contents(part_id)
            editing.put(part_id, was)
            if held is not None:
                editing.fill(part_id, was, held)
        else:
            editing.take_out(part_id, going)


def _bring_rows(editing: Editing, came_back: str, ended_at: int) -> None:
    rows = editing.rows
    for part_id in rows.went_along(came_back, ended_at):
        newest = rows.newest_layout(part_id)
        held = rows.newest_contents(part_id)
        if newest is None or newest.until != ended_at or held is None:
            continue
        editing.put(part_id, newest.layout)
        editing.fill(part_id, newest.layout, held)


def _changed_again(
    rows: PartRows, part_id: str, before: _Then, after: _Then, read_at: int
) -> bool:
    now = _now(rows, part_id)
    if (
        before.layout != after.layout
        and now.layout != after.layout
        and rows.layout_changed_since(part_id, read_at)
    ):
        return True
    if before.contents == after.contents or now.contents == after.contents:
        return False
    if not rows.contents_changed_since(part_id, read_at):
        return False
    if not _is_row_throughout(before, after, now):
        return True
    was, made, holds = (cells_of(each.contents) for each in (before, after, now))
    return any(
        not same_cell(was.get(c), made.get(c))
        and not same_cell(holds.get(c), made.get(c))
        for c in _columns_of(was, made)
    )


def _merged(rows: PartRows, part_id: str, before: _Then, after: _Then) -> _Then:
    # What the version changed, as it was, and the rest as it is now. A part
    # taken out since comes back, and the rest of it is as it last was.
    newest = rows.newest_layout(part_id)
    now = _Then(newest and newest.layout, rows.newest_contents(part_id))
    layout = before.layout if before.layout != after.layout else now.layout
    if before.contents == after.contents:
        return _Then(layout, now.contents)
    if not _is_row_throughout(before, after, now):
        return _Then(layout, before.contents)
    was, made, holds = (cells_of(each.contents) for each in (before, after, now))
    back = {
        c: was.get(c)
        for c in _columns_of(was, made)
        if not same_cell(was.get(c), made.get(c))
    }
    return _Then(layout, Contents(saved_json({**holds, **back}), ""))


def _is_row_throughout(*each: _Then) -> bool:
    return all(
        one.layout is not None and one.layout.kind == ROW and one.contents is not None
        for one in each
    )


def _columns_of(one: Iterable[str], other: Iterable[str]) -> set[str]:
    return {*one, *other}
