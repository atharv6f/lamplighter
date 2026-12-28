"""The edits of a saved whiteboard: to one a model wrote, or for typed words. Pure.

A model gives the whole board back, and only what differs is saved. So a box
it left alone keeps its id, its comments and the place you dragged it to.
"""

from collections.abc import Iterator

from lamplighter.adapters.whiteboards.board import (
    LONGEST_LABEL,
    LONGEST_TEXT,
    Board,
    plain_words,
)
from lamplighter.adapters.whiteboards.board_parts import (
    ARROW,
    BOX,
    GROUP,
    KeptBoard,
    arrow_draft,
    box_draft,
    group_draft,
    root_draft,
)
from lamplighter.ports import (
    FIRST,
    LAST,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    JsonObject,
    JsonValue,
    MovePart,
    NewPartId,
    PartDraft,
    ShapePart,
    TakeOutPart,
    Unreadable,
    WritePart,
    added,
)


def board_edits(
    kept: KeptBoard, wanted: Board, version: int, new_id: NewPartId
) -> tuple[ArtifactEdit, ...]:
    """Give the edits that make the saved board the wanted one."""
    edits = tuple(_Changes(kept, wanted, version, new_id).edits())
    if not edits:
        return ()
    # A new box could get the key a loose arrow still names.
    loose = (TakeOutPart(part.part_id, version) for part in kept.loose)
    return (*loose, *edits)


def typed_edits(
    at: ArtifactAt, part: ArtifactPart, typed: JsonValue
) -> tuple[ArtifactEdit, ...] | Unreadable | None:
    """Give the edits for the words you typed on a part, or say what is wrong.

    None for a part that shows no words of its own.
    """
    words = plain_words(typed) if isinstance(typed, str) else None
    if words is None or part.kind not in (BOX, GROUP, ARROW):
        return None
    most = LONGEST_TEXT if part.kind == BOX else LONGEST_LABEL
    if len(words) > most:
        return Unreadable((f"There is room for {most} characters here.",))
    if not words and part.kind != ARROW:
        return Unreadable(("This can't be empty.",))
    if part.kind != GROUP:
        body = {**part.body, "text": words}
        same = part.body == body
        return () if same else (WritePart(part.part_id, at.version, body, words),)
    if words == part.name:
        return ()
    # A model tells groups apart by their names.
    if any(other.kind == GROUP and other.name == words for other in at.parts):
        return Unreadable((f"Another group is called {words} already.",))
    return _renamed(part, words, at.version)


def _renamed(part: ArtifactPart, name: str, version: int) -> tuple[ArtifactEdit, ...]:
    draft = group_draft(name)
    return (
        ShapePart(part.part_id, version, name, part.settings),
        # What a search finds it by.
        WritePart(part.part_id, version, draft.body, draft.words),
    )


class _Changes:
    """One board against another, both by the boxes' keys."""

    def __init__(
        self, kept: KeptBoard, wanted: Board, version: int, new_id: NewPartId
    ) -> None:
        self._kept = kept
        self._wanted = wanted
        self._version = version
        self._new_id = new_id
        # The part of each group once the edits so far are made.
        self._groups: dict[str, str] = {}

    def edits(self) -> Iterator[ArtifactEdit]:
        """Give each edit, so that what it names is there when it is made."""
        yield from self._way()
        yield from self._group_edits()
        yield from self._box_edits()
        yield from self._arrow_edits()
        yield from self._taken_out()

    def _way(self) -> Iterator[ArtifactEdit]:
        root, way = self._kept.root, self._wanted.way
        if root is None:
            yield from added([root_draft(way)], None, FIRST, self._new_id)
        elif self._kept.board.way != way:
            yield self._shaped(root, root.name, {**root.settings, "way": way})

    def _group_edits(self) -> Iterator[ArtifactEdit]:
        names = dict.fromkeys(box.group for box in self._wanted.boxes if box.group)
        gone = {n: p for n, p in self._kept.groups.items() if n not in names}
        after = LAST
        for name in names:
            part = self._kept.groups.get(name)
            if part is None and (old := self._renamed_from(name, gone)) is not None:
                part = gone.pop(old)
                yield from _renamed(part, name, self._version)
            if part is None:
                (new,) = added([group_draft(name)], None, after, self._new_id)
                yield new
                self._groups[name] = new.part_id
            else:
                self._groups[name] = part.part_id
            after = self._groups[name]

    def _renamed_from(self, name: str, gone: dict[str, ArtifactPart]) -> str | None:
        """Give the group that is gone and whose box this new one now holds."""
        was = {box.key: box.group for box in self._kept.board.boxes}
        held = (was.get(box.key) for box in self._wanted.boxes if box.group == name)
        return next((group for group in held if group in gone), None)

    def _box_edits(self) -> Iterator[ArtifactEdit]:
        was = {box.key: box for box in self._kept.board.boxes}
        # A new box goes after the one written before it, in the same group.
        after: dict[str, str] = {}
        for box in self._wanted.boxes:
            parent = self._groups.get(box.group)
            place = after.get(box.group, LAST)
            old = was.get(box.key)
            if old is None:
                (new,) = added([box_draft(box)], parent, place, self._new_id)
                yield new
                after[box.group] = new.part_id
                continue
            part = self._kept.boxes[box.key]
            if part.parent != parent:
                yield MovePart(part.part_id, self._version, parent, place)
            if old.text != box.text:
                yield self._written(part, box_draft(box))
            settings = {**part.settings, "shape": box.shape}
            if settings != {"shape": "box", **part.settings}:
                yield self._shaped(part, part.name, settings)
            after[box.group] = part.part_id

    def _arrow_edits(self) -> Iterator[ArtifactEdit]:
        was = {(arrow.start, arrow.end): arrow for arrow in self._kept.board.arrows}
        for arrow in self._wanted.arrows:
            old = was.get((arrow.start, arrow.end))
            if old is None:
                yield from added([arrow_draft(arrow)], None, LAST, self._new_id)
            elif old.text != arrow.text:
                part = self._kept.arrows[arrow.start, arrow.end]
                yield self._written(part, arrow_draft(arrow))

    def _taken_out(self) -> Iterator[ArtifactEdit]:
        """Give the arrows first and the groups last, which then are empty."""
        arrows = {(arrow.start, arrow.end) for arrow in self._wanted.arrows}
        boxes = {box.key for box in self._wanted.boxes}
        left = set(self._groups.values())
        gone = [part for ends, part in self._kept.arrows.items() if ends not in arrows]
        gone += [part for key, part in self._kept.boxes.items() if key not in boxes]
        gone += [p for p in self._kept.groups.values() if p.part_id not in left]
        for part in gone:
            yield TakeOutPart(part.part_id, self._version)

    def _shaped(self, part: ArtifactPart, name: str, settings: JsonObject) -> ShapePart:
        return ShapePart(part.part_id, self._version, name, settings)

    def _written(self, part: ArtifactPart, draft: PartDraft) -> WritePart:
        return WritePart(part.part_id, self._version, draft.body, draft.words)
