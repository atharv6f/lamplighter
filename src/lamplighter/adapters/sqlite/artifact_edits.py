"""Applies the edits of one save to an artifact's parts, inside its transaction."""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from lamplighter.adapters.sqlite.artifact_cells import (
    cells_of,
    columns_beside,
    row_contents,
    rows_beside,
    same_cell,
    write_row_words,
)
from lamplighter.adapters.sqlite.artifact_rows import Contents, Layout, PartRows
from lamplighter.core.artifact_places import place_between
from lamplighter.ports import (
    COLUMN,
    FIRST,
    LAST,
    ROW,
    AddPart,
    Failure,
    MovePart,
    ShapePart,
    TakeOutPart,
    WriteCells,
    WritePart,
    saved_json,
)

SOURCE = "ArtifactStore/sqlite"

# Parts put one by one between the same two have ever longer places. This is
# room for about 8,000 of them.
_LONGEST_PLACE = 2_000

type PartEdit = AddPart | WritePart | WriteCells | MovePart | ShapePart | TakeOutPart


@dataclass(slots=True)
class Editing:
    """One save under way: its rows, and what its edits leave to settle.

    `columns_changed` are the places whose columns came, went or moved, and
    `rows_moved` the rows put beside other columns.
    `followers` counts, for each part the save adds, the parts it adds after
    that one, each after the one before, so that they share the room there.
    """

    rows: PartRows
    max_record_bytes: int
    columns_changed: set[str | None] = field(default_factory=set[str | None])
    rows_moved: set[str] = field(default_factory=set[str])
    followers: Mapping[str, int] = field(default_factory=dict[str, int])

    def put(self, part_id: str, layout: Layout) -> None:
        """Put a part where `layout` says."""
        before = self.rows.layout(part_id)
        self._note_column(before)
        self._note_column(layout)
        if layout.kind == ROW and before is not None and before.parent != layout.parent:
            self.rows_moved.add(part_id)
        self.rows.write_layout(part_id, layout)
        held = self.rows.contents(part_id)
        if held is not None and layout.kind != ROW:
            self.rows.write_contents(part_id, _to_find(layout, held))

    def fill(self, part_id: str, layout: Layout, contents: Contents) -> None:
        """Make a part that is there hold `contents`."""
        if layout.kind == ROW:
            columns = columns_beside(self.rows, layout.parent)
            contents = row_contents(cells_of(contents), columns)
        else:
            contents = _to_find(layout, contents)
        self.rows.write_contents(part_id, contents)

    def end_one(self, part_id: str, went_with: str | None) -> None:
        """Take out one part alone. What is under it is for the caller."""
        self._note_column(self.rows.layout(part_id))
        self.rows.end(part_id, went_with)

    def take_out(self, part_id: str, went_with: str | None) -> None:
        """Take a part out with all under it, which goes along with it."""
        for each in self.rows.under(part_id):
            self.end_one(each, went_with if each == part_id else went_with or part_id)

    def finish(self) -> Failure | None:
        """Settle what the edits left: lost parts, places taken twice, rows' words."""
        written = self.rows.changed_in(self.rows.version)
        lost = self._lost(written)
        apart = lost or self.rows.in_no_tab()
        if apart:
            return clash(apart)
        for part_id in written:
            self._leave_taken_place(part_id)
        for parent in self.columns_changed:
            write_row_words(self.rows, parent, rows_beside(self.rows, parent))
        for part_id in self.rows_moved:
            layout = self.rows.layout(part_id)
            if layout is not None and layout.parent not in self.columns_changed:
                write_row_words(self.rows, layout.parent, (part_id,))
        if self.rows.has_body_over(self.max_record_bytes):
            return _too_large(f"A part would be over {self.max_record_bytes} bytes.")
        return None

    def _note_column(self, layout: Layout | None) -> None:
        if layout is not None and layout.kind == COLUMN:
            self.columns_changed.add(layout.parent)

    def _lost(self, written: Iterable[str]) -> list[str]:
        # A part that is there must reach the top. Nothing can be left under
        # one that is gone, since whatever is under it goes or moves with it.
        # What is known of each part on the way up is kept, so a long chain
        # of parts is climbed once and not once for each of them.
        known: dict[str, bool] = {}
        lost: list[str] = []
        for part_id in written:
            if self.rows.layout(part_id) is None:
                continue
            climbed: list[str] = []
            here: str | None = part_id
            while here is not None and here not in known:
                layout = self.rows.layout(here)
                # Until the top is reached this part counts as lost, so a
                # chain that comes round to itself ends here.
                known[here] = True
                if layout is None:
                    break
                climbed.append(here)
                here = layout.parent
            is_lost = here is not None and known[here]
            known.update(dict.fromkeys(climbed, is_lost))
            if is_lost:
                lost.append(part_id)
        return lost

    def _leave_taken_place(self, part_id: str) -> None:
        # Two parts can meet in one place only when one of them came back to
        # where it was, and another had been put there since.
        layout = self.rows.layout(part_id)
        if layout is None:
            return
        (sharing,) = self.rows.connection.execute(
            "SELECT count(*) FROM artifact_layouts WHERE artifact_id = ?"
            " AND parent IS ? AND place = ? AND until IS NULL",
            (self.rows.artifact_id, layout.parent, layout.place),
        ).fetchone()
        if sharing > 1:
            after = self.rows.next_place(layout.parent, layout.place)
            place = place_between(layout.place, after, 0)
            self.rows.write_layout(part_id, replace(layout, place=place))


def _to_find(layout: Layout, contents: Contents) -> Contents:
    # A part that holds nothing, such as a column, has only its name to be
    # found by.
    return replace(contents, words=layout.name) if contents.body == "{}" else contents


def clash(parts: Iterable[str]) -> Failure:
    """Give the `conflict` for parts that changed since the writer read them."""
    named = sorted(set(parts))
    return Failure(
        kind="conflict",
        effect="none",
        message="A part changed after it was read. Read it again.",
        source=SOURCE,
        detail={"check": "part_changed", "parts": list(named)},
    )


def refused(message: str) -> Failure:
    """Give the `invalid_input` for an edit that does not fit the artifact."""
    return Failure(kind="invalid_input", effect="none", message=message, source=SOURCE)


def _too_large(message: str) -> Failure:
    return Failure(kind="too_large", effect="none", message=message, source=SOURCE)


def edit_part(editing: Editing, edit: PartEdit) -> Failure | None:
    """Apply an edit of one part, or say why it can't be."""
    if isinstance(edit, AddPart):
        return _add(editing, edit)
    there = _found(editing.rows, edit.part_id, edit.read_at)
    if isinstance(there, Failure):
        return there
    match edit:
        case WritePart():
            return _write(editing, edit, there)
        case WriteCells():
            return _write_cells(editing, edit, there)
        case MovePart():
            return _move(editing, edit, there)
        case ShapePart():
            if editing.rows.layout_changed_since(edit.part_id, edit.read_at):
                return clash([edit.part_id])
            settings = saved_json(edit.settings)
            editing.put(edit.part_id, replace(there, name=edit.name, settings=settings))
            return None
        case TakeOutPart():
            rows = editing.rows
            changed = changed_under(rows, edit.part_id, edit.read_at)
            changed += written_beside(rows, rows.under(edit.part_id), edit.read_at)
            if changed:
                return clash(changed)
            editing.take_out(edit.part_id, None)
            return None


def changed_under(rows: PartRows, part_id: str, read_at: int) -> list[str]:
    """Give each part at or under one that an earlier save changed since `read_at`."""
    return [each for each in rows.under(part_id) if _changed_since(rows, each, read_at)]


def written_beside(rows: PartRows, leaving: Iterable[str], read_at: int) -> list[str]:
    """Give each row with a cell written since `read_at` in a column that leaves it.

    The cell stays in its row, but nobody sees it once its column is gone
    or beside other rows.
    """
    columns: dict[str | None, list[str]] = {}
    for part_id in leaving:
        layout = rows.layout(part_id)
        if layout is not None and layout.kind == COLUMN:
            columns.setdefault(layout.parent, []).append(part_id)
    return [
        row
        for parent, gone in columns.items()
        for row in rows_beside(rows, parent)
        if _written_since(rows, row, gone, read_at)
    ]


def _written_since(
    rows: PartRows, row: str, columns: Collection[str], read_at: int
) -> bool:
    # Says whether an earlier save changed one of these cells of the row.
    if not rows.contents_changed_since(row, read_at):
        return False
    read = cells_of(rows.contents_at(row, read_at))
    saved = cells_of(rows.contents_at(row, rows.version - 1))
    return any(not same_cell(read.get(c), saved.get(c)) for c in columns)


def _changed_since(rows: PartRows, part_id: str, read_at: int) -> bool:
    return rows.layout_changed_since(part_id, read_at) or rows.contents_changed_since(
        part_id, read_at
    )


def _found(rows: PartRows, part_id: str, read_at: int) -> Layout | Failure:
    layout = rows.layout(part_id)
    if layout is not None:
        return layout
    # A part taken out since the writer read it is news to the writer. One
    # that was gone by then, or never there, is a mistake.
    if rows.layout_at(part_id, read_at) is not None and rows.layout_changed_since(
        part_id, read_at
    ):
        return clash([part_id])
    return refused(f"The artifact has no part {part_id}.")


def _add(editing: Editing, edit: AddPart) -> Failure | None:
    rows = editing.rows
    if rows.newest_layout(edit.part_id) is not None:
        return Failure(
            kind="conflict",
            effect="none",
            message=f"The id {edit.part_id} was used before.",
            source=SOURCE,
            detail={"check": "part_id_used"},
        )
    more = editing.followers.get(edit.part_id, 0)
    place = _place(rows, edit.parent, edit.after, None, more)
    if isinstance(place, Failure):
        return place
    settings = saved_json(edit.settings)
    layout = Layout(edit.kind, edit.parent, place, edit.name, settings)
    contents = _to_find(layout, Contents(saved_json(edit.body), edit.words))
    if edit.kind == ROW:
        columns = columns_beside(rows, edit.parent)
        unknown = _no_column(edit.body, columns)
        if unknown is not None:
            return unknown
        contents = row_contents(edit.body, columns)
    if edit.kind == COLUMN:
        editing.columns_changed.add(edit.parent)
    rows.add(edit.part_id, layout, contents)
    return None


def _write(editing: Editing, edit: WritePart, there: Layout) -> Failure | None:
    if there.kind == ROW:
        return refused(f"The part {edit.part_id} is a row: write its cells.")
    if editing.rows.contents_changed_since(edit.part_id, edit.read_at):
        return clash([edit.part_id])
    editing.fill(edit.part_id, there, Contents(saved_json(edit.body), edit.words))
    return None


def _write_cells(editing: Editing, edit: WriteCells, there: Layout) -> Failure | None:
    rows, part_id = editing.rows, edit.part_id
    if there.kind != ROW:
        return refused(f"The part {part_id} is not a row.")
    unknown = _no_column(edit.cells, columns_beside(rows, there.parent))
    if unknown is not None:
        # A column that went or moved since the writer read is news to them.
        gone = [c for c in edit.cells if rows.layout_changed_since(c, edit.read_at)]
        return clash(gone) if gone else unknown
    if _written_since(rows, part_id, edit.cells.keys(), edit.read_at):
        return clash([part_id])
    cells = {**cells_of(rows.contents(part_id)), **edit.cells}
    editing.fill(part_id, there, Contents(saved_json(cells), ""))
    return None


def _move(editing: Editing, edit: MovePart, there: Layout) -> Failure | None:
    rows, part_id = editing.rows, edit.part_id
    if rows.layout_changed_since(part_id, edit.read_at):
        return clash([part_id])
    if edit.parent in rows.under(part_id):
        return refused(f"The part {part_id} can't go under itself.")
    if edit.parent != there.parent:
        written = written_beside(rows, [part_id], edit.read_at)
        if written:
            return clash(written)
    here = there.place if edit.parent == there.parent else None
    place = _place(rows, edit.parent, edit.after, here, 0)
    if isinstance(place, Failure):
        return place
    editing.put(part_id, replace(there, parent=edit.parent, place=place))
    return None


def _place(
    rows: PartRows, parent: str | None, after: str, here: str | None, more: int
) -> str | Failure:
    # `here` is the place of the part itself when it moves under the parent
    # it has. It is kept when the part is already where it should go. `more`
    # is how many parts of the save go right after this one.
    if parent is not None and rows.layout(parent) is None:
        return _gone(rows, parent)
    low: str | None = None
    if after == LAST:
        low = rows.place_before(parent, None)
        if low == here and here is not None:
            return here
        return place_between(low, None, 0)
    if after != FIRST:
        beside = rows.layout(after)
        if beside is None:
            return _gone(rows, after)
        if beside.parent != parent:
            return refused(f"The part {after} is not under {parent or 'the top'}.")
        low = beside.place
    high = rows.next_place(parent, low)
    if here is not None and here in (low, high):
        return here
    place = place_between(low, high, more)
    if len(place) > _LONGEST_PLACE:
        return _too_large("Too many parts were put here one by one. Put it last.")
    return place


def _gone(rows: PartRows, part_id: str) -> Failure:
    # The writer read the part it names here, but did not say when. A part
    # that was there once has gone since.
    newest = rows.newest_layout(part_id)
    if newest is None or newest.until == rows.version:
        return refused(f"The artifact has no part {part_id}.")
    return clash([part_id])


def _no_column(cells: Iterable[str], columns: Sequence[str]) -> Failure | None:
    unknown = sorted(set(cells) - set(columns))
    if not unknown:
        return None
    return refused(f"There is no column {unknown[0]} beside the row.")
