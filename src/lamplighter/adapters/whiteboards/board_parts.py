"""A whiteboard as the store keeps it: a part for each box, group and arrow. Pure.

The kinds of part, beside each other at the top but for a box in a group:
- `board`: one, with the way the arrows mostly go in its settings.
- `group`: its name is the words over it, and its boxes are under it.
- `box`: its words are its body. Its settings hold its key, which the arrows
  call it by, its shape, and `at` once you have dragged it: how far you
  dragged it from where code puts it, and how the board was laid out then. The
  app alone uses `at`, since it draws the board, and only while the board
  goes the way it went then.
- `arrow`: its words are its body, and the keys of its two boxes its settings.

A part made by other code may not fit this. It is left out, never an error.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.adapters.whiteboards.board import Arrow, Board, Box, Way
from lamplighter.ports import ArtifactPart, JsonObject, JsonValue, PartDraft

BOARD = "board"
GROUP = "group"
BOX = "box"
ARROW = "arrow"


@dataclass(frozen=True, slots=True)
class KeptBoard:
    """A saved board, and the part each piece of it is kept in.

    `boxes` is by key, `arrows` by the keys at both ends, `groups` by name.
    `loose` are arrows whose box is gone, and what came second under a key or
    between two boxes, as when two chats added the same at once. They are on
    no board, and the next change of it takes them out.
    """

    board: Board
    root: ArtifactPart | None
    boxes: dict[str, ArtifactPart]
    arrows: dict[tuple[str, str], ArtifactPart]
    groups: dict[str, ArtifactPart]
    loose: tuple[ArtifactPart, ...]


def kept_board(parts: Sequence[ArtifactPart]) -> KeptBoard:
    """Read the board out of its parts."""
    root = next((part for part in parts if part.kind == BOARD), None)
    names = {part.part_id: part.name for part in parts if part.kind == GROUP}
    groups: dict[str, ArtifactPart] = {}
    boxes: dict[str, tuple[Box, ArtifactPart]] = {}
    arrows: dict[tuple[str, str], tuple[Arrow, ArtifactPart]] = {}
    loose: list[ArtifactPart] = []
    for part in parts:
        if part.kind == GROUP:
            groups.setdefault(part.name, part)
        elif box := _box(part, names.get(part.parent or "", "")):
            if boxes.setdefault(box.key, (box, part))[1] is not part:
                loose.append(part)
        elif arrow := _arrow(part):
            ends = (arrow.start, arrow.end)
            if arrows.setdefault(ends, (arrow, part))[1] is not part:
                loose.append(part)
    whole = {ends: a for ends, a in arrows.items() if boxes.keys() >= set(ends)}
    way = "right" if root and root.settings.get("way") == "right" else "down"
    return KeptBoard(
        Board(
            way,
            tuple(b for b, _ in boxes.values()),
            tuple(a for a, _ in whole.values()),
        ),
        root,
        {key: part for key, (_, part) in boxes.items()},
        {ends: part for ends, (_, part) in whole.items()},
        groups,
        (*loose, *(p for ends, (_, p) in arrows.items() if ends not in whole)),
    )


def _box(part: ArtifactPart, group: str) -> Box | None:
    key, text = part.settings.get("key"), part.body.get("text")
    shape = part.settings.get("shape", "box")
    if part.kind != BOX or not isinstance(key, str) or not isinstance(text, str):
        return None
    if shape not in ("box", "question", "note"):
        return None
    return Box(key, text, shape, group)


def _arrow(part: ArtifactPart) -> Arrow | None:
    start, end = part.settings.get("from"), part.settings.get("to")
    text = part.body.get("text", "")
    if part.kind != ARROW or not isinstance(text, str):
        return None
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    return Arrow(start, end, text)


def dragged_place(value: JsonValue) -> JsonObject | None:
    """Give the place of a dragged box as it is saved, or None for no such place."""
    if not isinstance(value, dict) or set(value) != _PLACE:
        return None
    x, y = value["x"], value["y"]
    if not _is_near(x) or not _is_near(y):
        return None
    if value["way"] not in _WAYS or value["board_way"] not in _WAYS:
        return None
    return value if isinstance(value["side_by_side"], bool) else None


_PLACE = {"x", "y", "way", "side_by_side", "board_way"}
_WAYS = ("down", "right")
# Past this a board would be drawn too small to read. The app draws no box
# that is further away.
_FURTHEST = 20_000


def _is_near(value: JsonValue) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return abs(value) <= _FURTHEST


def board_drafts(board: Board) -> tuple[PartDraft, ...]:
    """Give the parts of a new board, in the order it was written."""
    drafts = [root_draft(board.way)]
    grouped: set[str] = set()
    for box in board.boxes:
        if not box.group:
            drafts.append(box_draft(box))
        elif box.group not in grouped:
            grouped.add(box.group)
            under = (box_draft(b) for b in board.boxes if b.group == box.group)
            drafts.append(group_draft(box.group, tuple(under)))
    return (*drafts, *map(arrow_draft, board.arrows))


def root_draft(way: Way) -> PartDraft:
    """Give the part that keeps which way the board goes."""
    return PartDraft(BOARD, settings={"way": way})


def group_draft(name: str, boxes: tuple[PartDraft, ...] = ()) -> PartDraft:
    """Give a group's part, with its boxes under it."""
    return PartDraft(GROUP, words=name, name=name, under=boxes)


def box_draft(box: Box) -> PartDraft:
    """Give a box's part."""
    settings = {"key": box.key, "shape": box.shape}
    return PartDraft(BOX, {"text": box.text}, box.text, settings=settings)


def arrow_draft(arrow: Arrow) -> PartDraft:
    """Give an arrow's part."""
    settings = {"from": arrow.start, "to": arrow.end}
    return PartDraft(ARROW, {"text": arrow.text}, arrow.text, settings=settings)
