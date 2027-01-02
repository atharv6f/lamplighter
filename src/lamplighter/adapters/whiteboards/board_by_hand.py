"""The edits for what you drew, moved, colored and took out on a board by hand. Pure.

The app says it all in one piece, for the board's own part:

    {"boxes": {<part>: {"at": {"x", "y", "w", "h"}, "color": "blue"}},
     "add": {"boxes": [{"id", "text", "shape", "group", "at", "color"}],
             "arrows": [{"from", "to"}], "drawings": [{"points": [[x, y], ...]}]},
     "remove": [<part>, ...], "group": {"name": "...", "boxes": [<part>, ...]},
     "tidy": true}

Each is left out when nothing of it changed. With the first thing you do by
hand the app gives every box its place, and from then on no box moves unless
you move it. `tidy` takes the places away, so the app lays the board out anew.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from math import hypot, isfinite
from typing import cast

from lamplighter.adapters.board_text import (
    LONGEST_LABEL,
    Board,
    plain_words,
    read_board,
    too_full,
)
from lamplighter.adapters.whiteboards.board_changes import board_edits
from lamplighter.adapters.whiteboards.board_parts import (
    BOX,
    DRAWING,
    KeptBoard,
    kept_board,
)
from lamplighter.ports import (
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    JsonObject,
    JsonValue,
    NewPartId,
    PartDraft,
    ShapePart,
    TakeOutPart,
    Unreadable,
    added,
)

COLORS = ("white", "blue", "sand", "green", "rose")
MOST_DRAWINGS = 200
MOST_POINTS = 1_000
# Past this a board would be drawn too small to read.
_FURTHEST = 20_000
_LARGEST = 4_000
_SMALLEST = 20
_KEYS = {"boxes", "add", "remove", "group", "tidy"}


def by_hand_edits(
    at: ArtifactAt, asked: JsonObject, new_id: NewPartId
) -> tuple[ArtifactEdit, ...] | Unreadable | None:
    """Give the edits for what you did, or None when it isn't as the app says it."""
    if not asked or not asked.keys() <= _KEYS:
        return None
    try:
        hand = _Hand.read(asked)
    except _NotSo:
        return None
    kept = kept_board(at.parts)
    wanted = _wanted(kept, hand)
    if isinstance(wanted, Unreadable):
        return wanted
    drawings = [part for part in at.parts if part.kind == DRAWING]
    if len(drawings) + len(hand.drawings) > MOST_DRAWINGS:
        return Unreadable((f"A board has at most {MOST_DRAWINGS} drawings.",))
    edits = board_edits(kept, wanted, at.version, new_id)
    drafts = [PartDraft(DRAWING, {"points": points}) for points in hand.drawings]
    return (
        *_looks(at, hand),
        *(_with_look(edit, hand.new_looks) for edit in edits),
        *added(drafts, None, LAST, new_id),
        *(
            TakeOutPart(part.part_id, at.version)
            for part in drawings
            if part.part_id in hand.gone
        ),
    )


class _NotSo(Exception):
    """Ends the reading of what the app doesn't say. It never leaves this file."""


@dataclass(frozen=True, slots=True)
class _Hand:
    """What you did, read. `looks` and `new_looks` are places and colors."""

    looks: Mapping[str, JsonObject]
    new_looks: Mapping[str, JsonObject]
    new: Mapping[str, JsonValue]
    drawings: Sequence[JsonValue]
    gone: frozenset[str]
    group: tuple[str, frozenset[str]] | None
    is_tidied: bool

    @classmethod
    def read(cls, asked: JsonObject) -> "_Hand":
        """Read it, or end with `_NotSo`."""
        new = _object(asked.get("add", {}), {"boxes", "arrows", "drawings"})
        boxes = [_object(each) for each in _list(new.get("boxes", []))]
        looks = _object(asked.get("boxes", {}))
        return cls(
            {part: _look(_object(each)) for part, each in looks.items()},
            {
                str(box.get("id")): _look(
                    {name: box[name] for name in ("at", "color") if name in box}
                )
                for box in boxes
            },
            {name: new[name] for name in ("boxes", "arrows") if name in new},
            [_points(each) for each in _list(new.get("drawings", []))],
            _ids(asked.get("remove", [])),
            _group(asked["group"]) if "group" in asked else None,
            asked.get("tidy") is True,
        )


def _wanted(kept: KeptBoard, hand: _Hand) -> Board | Unreadable:
    """Give the board as it is with all you did."""
    keys = {part.part_id: key for key, part in kept.boxes.items()}
    gone = {keys[part] for part in hand.gone if part in keys}
    arrows = [
        arrow
        for arrow in kept.board.arrows
        if not {arrow.start, arrow.end} & gone
        and kept.arrows[arrow.start, arrow.end].part_id not in hand.gone
    ]
    boxes = [box for box in kept.board.boxes if box.key not in gone]
    if hand.new:
        text = json.dumps(hand.new)
        new = read_board(
            text, known=[box.key for box in boxes], unwritten=hand.new_looks.keys()
        )
        if isinstance(new, Unreadable):
            return new
        drawn = {(arrow.start, arrow.end) for arrow in arrows}
        boxes += new.boxes
        # A second arrow between two boxes would lie on the first.
        arrows += (a for a in new.arrows if (a.start, a.end) not in drawn)
    if hand.group is not None:
        name, parts = hand.group
        held = {keys[part] for part in parts if part in keys}
        boxes = [replace(b, group=name) if b.key in held else b for b in boxes]
    whole = Board(kept.board.way, tuple(boxes), tuple(arrows))
    full = too_full(whole)
    return Unreadable((full,)) if full else whole


def _looks(at: ArtifactAt, hand: _Hand) -> Iterator[ArtifactEdit]:
    for part in at.parts:
        # A box that a chat took out meanwhile has no place any more.
        if part.kind not in (BOX, DRAWING) or part.part_id in hand.gone:
            continue
        settings = {**part.settings, **hand.looks.get(part.part_id, {})}
        if hand.is_tidied and part.kind == BOX:
            settings.pop("at", None)
        if settings != part.settings:
            yield ShapePart(part.part_id, at.version, part.name, settings)


def _with_look(edit: ArtifactEdit, looks: Mapping[str, JsonObject]) -> ArtifactEdit:
    if not isinstance(edit, AddPart) or edit.kind != BOX:
        return edit
    look = looks.get(str(edit.settings.get("key")), {})
    return replace(edit, settings={**edit.settings, **look})


def _object(value: JsonValue, keys: set[str] | None = None) -> JsonObject:
    if not isinstance(value, dict) or (keys is not None and not value.keys() <= keys):
        raise _NotSo
    return value


def _list(value: JsonValue) -> Sequence[JsonValue]:
    if not isinstance(value, list):
        raise _NotSo
    return value


def _ids(value: JsonValue) -> frozenset[str]:
    ids = _list(value)
    if not all(isinstance(each, str) for each in ids):
        raise _NotSo
    return frozenset(cast(Sequence[str], ids))


def _group(value: JsonValue) -> tuple[str, frozenset[str]]:
    said = _object(value, {"name", "boxes"})
    name = plain_words(said.get("name"))
    if name is None or len(name) > LONGEST_LABEL:
        raise _NotSo
    return name, _ids(said.get("boxes", []))


def _look(said: JsonObject) -> JsonObject:
    """Give a place, a color or both, as they are saved."""
    color, look = said.get("color"), dict[str, JsonValue]()
    if not said.keys() <= {"at", "color"}:
        raise _NotSo
    if "color" in said:
        if color not in COLORS:
            raise _NotSo
        look["color"] = color
    if "at" in said:
        look["at"] = _place(_object(said["at"], {"x", "y", "w", "h"}))
    return look


def _place(said: JsonObject) -> JsonObject:
    # A drawing has no size of its own: only how far you moved it is kept.
    names = ("x", "y", "w", "h") if "w" in said or "h" in said else ("x", "y")
    place = {name: _number(said.get(name)) for name in names}
    if "w" in place and not (
        _SMALLEST <= place["w"] <= _LARGEST and _SMALLEST <= place["h"] <= _LARGEST
    ):
        raise _NotSo
    return dict(place)


def _number(value: JsonValue) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _NotSo
    if not isfinite(value) or abs(value) > _FURTHEST:
        raise _NotSo
    # A tenth of a point can't be seen.
    return round(value, 1)


def _points(value: JsonValue) -> JsonValue:
    points = _list(_object(value, {"points"}).get("points"))
    if not 2 <= len(points) <= MOST_POINTS:
        raise _NotSo
    return [[_number(each) for each in _pair(point)] for point in points]


def _pair(value: JsonValue) -> Sequence[JsonValue]:
    pair = _list(value)
    if len(pair) != 2:
        raise _NotSo
    return pair


# What a chat is told of the places: only what stands by what.


def near(parts: Sequence[ArtifactPart], kept: KeptBoard) -> dict[str, str]:
    """Give the box that each thing without an arrow or a group stands by.

    A box is named by its key, and a drawing by its part's id. Empty for a
    board that code laid out, where near means nothing.
    """
    places = {
        key: place
        for key, part in kept.boxes.items()
        if (place := _rect(part.settings.get("at"))) is not None
    }
    joined = {key for ends in kept.arrows for key in ends}
    joined |= {box.key for box in kept.board.boxes if box.group}
    alone = {key: place for key, place in places.items() if key not in joined}
    for part in parts:
        if part.kind == DRAWING and (place := _drawn_rect(part)) is not None:
            alone[part.part_id] = place
    found: dict[str, str] = {}
    for name, place in alone.items():
        others = [(_apart(place, o), key) for key, o in places.items() if key != name]
        if others:
            found[name] = min(others)[1]
    return found


type _Rect = tuple[float, float, float, float]


def _rect(at: JsonValue) -> _Rect | None:
    if not isinstance(at, Mapping):
        return None
    x, y, w, h = (at.get(name) for name in ("x", "y", "w", "h"))
    if not all(isinstance(each, int | float) for each in (x, y, w, h)):
        return None
    left, top, width, height = (float(cast(float, each)) for each in (x, y, w, h))
    return left, top, left + width, top + height


def _drawn_rect(part: ArtifactPart) -> _Rect | None:
    points = part.body.get("points")
    if not isinstance(points, list | tuple) or not points:
        return None
    pairs = [cast(Sequence[float], point) for point in points]
    moved = cast(Mapping[str, float], part.settings.get("at") or {})
    right, down = moved.get("x", 0), moved.get("y", 0)
    xs, ys = [pair[0] + right for pair in pairs], [pair[1] + down for pair in pairs]
    return min(xs), min(ys), max(xs), max(ys)


def _apart(one: _Rect, other: _Rect) -> float:
    """Give how far two are from each other, 0 when one lies on the other."""
    across = max(one[0] - other[2], other[0] - one[2], 0)
    down = max(one[1] - other[3], other[1] - one[3], 0)
    return hypot(across, down)
