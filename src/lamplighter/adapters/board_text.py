"""Boxes and arrows as a model writes them: JSON. Pure.

A whiteboard is one of these, and so is a diagram in a document.

The model says what the boxes are and what leads to what. It never says where
anything stands: the app places it all when it draws the board.
"""

import json
import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import count
from typing import Literal, cast, get_args

from lamplighter.ports import Unreadable

type Way = Literal["down", "right"]
type Shape = Literal["box", "question", "note", "oval", "diamond", "text"]

# A board past this can't be taken in at a glance, and placing it takes the
# app longer the more there is.
MOST_BOXES = 60
MOST_ARROWS = 100
LONGEST_TEXT = 200
LONGEST_LABEL = 60
_KEY = re.compile(r"[A-Za-z0-9_-]{1,24}")
# A bracket in the words around the JSON, such as [new], opens none.
# A model may write the two lists of a board with no brackets round both.
_BETWEEN = re.compile(r'[\s,]*(?:"?(?:boxes|arrows)"?\s*:\s*)?')
_OPENS = re.compile(r"\{|\[(?=\s*\{)")
# They count as not printable, and hold an emoji of a family or a Persian word
# together.
_JOINERS = "\u200c\u200d"
_WAYS = get_args(Way.__value__)
SHAPES = get_args(Shape.__value__)
# What a diagram in a document may have: Word draws each as a box.
DIAGRAM_SHAPES = ("box", "question", "note")
# Enough to mend, and no wall of text when all of a board is wrong.
_MOST_PROBLEMS = 10


@dataclass(frozen=True, slots=True)
class Box:
    """A box. `key` is the name the arrows call it by, and `group` may be empty."""

    key: str
    text: str
    shape: Shape = "box"
    group: str = ""


@dataclass(frozen=True, slots=True)
class Arrow:
    """An arrow from one box to another, by their keys. Its text may be empty."""

    start: str
    end: str
    text: str = ""


@dataclass(frozen=True, slots=True)
class Board:
    """A whole board. `way` is where its arrows mostly go."""

    way: Way
    boxes: tuple[Box, ...]
    arrows: tuple[Arrow, ...]


def read_board(
    text: str,
    known: Sequence[str] = (),
    shapes: Sequence[str] = SHAPES,
    unwritten: Collection[str] = (),
) -> Board | Unreadable:
    """Give the board a model wrote, or what is wrong with it.

    `known` are the keys of boxes that are on the board already, which the
    text may name in its arrows and may not give to a box of its own. `shapes`
    are those a box may have. `unwritten` are the keys of boxes drawn by hand,
    which may have no words.
    """
    value = _json_in(text)
    if value is None:
        return Unreadable(
            ('Write one JSON object: {"way": ..., "boxes": [...], "arrows": [...]}.',)
        )
    reader = _Reader(shapes, unwritten)
    way = value.get("way", "down")
    if way not in _WAYS:
        reader.problems.append('"way" must be "down" or "right".')
    boxes = [reader.box(each) for each in reader.listed(value, "boxes", MOST_BOXES)]
    arrows = [
        reader.arrow(each) for each in reader.listed(value, "arrows", MOST_ARROWS)
    ]
    board = Board(
        cast(Way, way),
        tuple(box for box in boxes if box is not None),
        tuple(arrow for arrow in arrows if arrow is not None),
    )
    problems = reader.problems or _clashes(board, known)
    return Unreadable(tuple(problems[:_MOST_PROBLEMS])) if problems else board


def read_added(
    pieces: Sequence[Mapping[str, object]],
    there: Board,
    named: Mapping[str, str],
) -> Board | Unreadable:
    """Give the boxes and arrows to add to a board, out of the pieces of a text.

    A model writes them as a board of only what is new, or as the boxes and
    arrows alone, one after another. An object with an end is an arrow, and any
    other is a box, so neither can be taken for the other. `there` is the board as
    it is, and `named` gives the key for a box's part id, since
    a model that has read the board may write an arrow's end that way.
    An arrow may name a box that is there, and a new box may not take its key.
    A text that says all of the board again, and more, adds only what is more.
    """
    if len(pieces) > MOST_BOXES + MOST_ARROWS:
        return Unreadable((_most(MOST_BOXES, "boxes"), _most(MOST_ARROWS, "arrows")))
    reader = _Reader(SHAPES, without_words(there))
    new, arrows = reader.pieces(pieces)
    known = {box.key for box in there.boxes}
    keys = {*known, *(box.key for box in new)}

    def key_of(end: str) -> str:
        # A model copies a part's id without its "p-" now and then.
        return end if end in keys else named.get(end, named.get(f"p-{end}", end))

    joined = tuple(
        Arrow(key_of(arrow.start), key_of(arrow.end), arrow.text) for arrow in arrows
    )
    # With one of them left out or changed, it may mean to take that out or change it.
    if {*there.boxes} <= {*new} and {*there.arrows} <= {*joined}:
        new = tuple(box for box in new if box not in there.boxes)
        joined = tuple(arrow for arrow in joined if arrow not in there.arrows)
    # The board's own way stays, whatever a text to add says of it.
    board = Board("down", new, joined)
    problems = reader.problems or _clashes(board, known)
    return Unreadable(tuple(problems[:_MOST_PROBLEMS])) if problems else board


def without_words(board: Board) -> frozenset[str]:
    """Give the keys of the boxes that have no words, each drawn by hand so."""
    return frozenset(box.key for box in board.boxes if not box.text)


def too_full(board: Board) -> str | None:
    """Say so when a board holds more than one may."""
    if len(board.boxes) > MOST_BOXES:
        return _most(MOST_BOXES, "boxes")
    return _most(MOST_ARROWS, "arrows") if len(board.arrows) > MOST_ARROWS else None


def _most(count: int, name: str) -> str:
    return f"A board has at most {count} {name}."


def board_text(
    board: Board,
    parts: Mapping[str, str] | None = None,
    near: Mapping[str, str] | None = None,
) -> str:
    """Give the board as a model writes it, with a line for each box and arrow.

    `parts` are the ids to show, by the box's key, by `start>end` for an
    arrow, by `group:name` for a group and by nothing for the board itself.
    `near` is the box that each thing drawn by hand stands by: a box by its
    key, and a drawing by its part's id, which starts with `p-`.
    """
    ids = parts or {}
    by = near or {}
    boxes = [
        _box_value(box, ids) | ({"near": by[box.key]} if box.key in by else {})
        for box in board.boxes
    ]
    arrows = [_arrow_value(arrow, ids) for arrow in board.arrows]
    lists = [("boxes", boxes), ("arrows", arrows)]
    keys = {box.key for box in board.boxes}
    groups = dict.fromkeys(box.group for box in board.boxes if box.group)
    if parts is not None and groups:
        lists.append(
            ("groups", [{"name": g, "part": ids[f"group:{g}"]} for g in groups])
        )
    drawings = [
        {"part": part_id, "near": key}
        for part_id, key in by.items()
        if part_id not in keys
    ]
    if drawings:
        lists.append(("drawings", drawings))
    shown = [f'"{name}": {_lines(values)}' for name, values in lists]
    whole = {"way": board.way} | ({"part": ids[""]} if "" in ids else {})
    return json.dumps(whole)[:-1] + ",\n" + ",\n".join(shown) + "}"


def _box_value(box: Box, ids: Mapping[str, str]) -> dict[str, str]:
    value = {"id": box.key, "text": box.text}
    if box.shape != "box":
        value["shape"] = box.shape
    if box.group:
        value["group"] = box.group
    if box.key in ids:
        value["part"] = ids[box.key]
    return value


def _arrow_value(arrow: Arrow, ids: Mapping[str, str]) -> dict[str, str]:
    value = {"from": arrow.start, "to": arrow.end}
    if arrow.text:
        value["text"] = arrow.text
    if (name := f"{arrow.start}>{arrow.end}") in ids:
        value["part"] = ids[name]
    return value


def _lines(values: Sequence[dict[str, str]]) -> str:
    if not values:
        return "[]"
    lines = ",\n  ".join(json.dumps(value, ensure_ascii=False) for value in values)
    return f"[\n  {lines}]"


def quoted(text: str) -> str:
    """Give the start of a text in quotes, for a sentence about it."""
    return f'"{text[:40]}…"' if len(text) > 41 else f'"{text}"'


def _json_in(text: str) -> Mapping[str, object] | None:
    # Models put a fence or a sentence round their JSON now and then.
    start, end = text.find("{"), text.rfind("}")
    try:
        value: object = json.loads(text[start : end + 1]) if start >= 0 else None
    except (ValueError, RecursionError):
        return None
    return cast(Mapping[str, object], value) if isinstance(value, dict) else None


def pieces_in(text: str) -> list[Mapping[str, object]] | None:
    """Give the JSON objects of a text, one after another or in a list.

    None when anything but commas or the name of a list stands between two of them:
    those words would be lost without a word.
    """
    decoder, found, at = json.JSONDecoder(), list[object](), 0
    while (start := _next_json(text, at)) is not None:
        if found and not _BETWEEN.fullmatch(text, at, start):
            return None
        try:
            value, at = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            return None
        found += cast(list[object], value) if isinstance(value, list) else [value]
    if not found or not all(isinstance(each, dict) for each in found):
        return None
    return cast(list[Mapping[str, object]], found)


def _next_json(text: str, at: int) -> int | None:
    found = _OPENS.search(text, at)
    return None if found is None else found.start()


class _Reader:
    """Reads the pieces of a board and keeps what is wrong with them."""

    def pieces(
        self, pieces: Sequence[Mapping[str, object]]
    ) -> tuple[tuple[Box, ...], tuple[Arrow, ...]]:
        """Read boxes, arrows and boards of either, whichever each piece is."""
        boxes, arrows = list[Box | None](), list[Arrow | None]()
        for piece in pieces:
            names = piece.keys()
            lists, ends = names & {"boxes", "arrows"}, names & {"from", "to"}
            of_a_box = names & {"shape", "group"}
            if (lists and (ends or of_a_box or names & {"id", "text"})) or (
                ends and of_a_box
            ):
                self.problems.append(_MIXED)
            elif lists or not names - {"way"}:
                boxes += map(self.box, self.listed(piece, "boxes", MOST_BOXES))
                arrows += map(self.arrow, self.listed(piece, "arrows", MOST_ARROWS))
            elif ends:
                arrows.append(self.arrow(piece))
            else:
                boxes.append(self.box(piece))
        return (
            tuple(box for box in boxes if box is not None),
            tuple(arrow for arrow in arrows if arrow is not None),
        )

    def __init__(self, shapes: Sequence[str], unwritten: Collection[str]) -> None:
        self._shapes = shapes
        self._unwritten = unwritten
        self.problems: list[str] = []

    def listed(
        self, value: Mapping[str, object], name: str, most: int
    ) -> list[Mapping[str, object]]:
        """Give the objects of one list."""
        found = value.get(name, [])
        if not isinstance(found, list):
            self.problems.append(f'"{name}" must be a list.')
            return []
        items = cast(list[object], found)
        if len(items) > most:
            self.problems.append(_most(most, name))
            return []
        if not all(isinstance(item, dict) for item in items):
            self.problems.append(f'Each of "{name}" must be an object.')
            return []
        return cast(list[Mapping[str, object]], items)

    def box(self, value: Mapping[str, object]) -> Box | None:
        """Give one box, or None and say why."""
        key, text = _key(value.get("id")), plain_words(value.get("text"))
        shape, group = value.get("shape") or "box", plain_words(value.get("group"))
        if key is None:
            self.problems.append(
                'Each box needs an "id" such as "b1": letters and digits, at most 24.'
            )
        elif text is None or not self._fits(text, key, shape):
            self.problems.append(
                f'The box {key} needs a "text" of at most {LONGEST_TEXT} characters.'
            )
        elif shape not in self._shapes:
            known = ", ".join(self._shapes)
            self.problems.append(
                f'The "shape" of the box {key} must be one of {known}.'
            )
        elif group is None or len(group) > LONGEST_LABEL:
            self.problems.append(
                f'The "group" of the box {key} must be a name of at most '
                f"{LONGEST_LABEL} characters."
            )
        else:
            return Box(key, text, cast(Shape, shape), group)
        return None

    def _fits(self, text: str, key: str, shape: object) -> bool:
        # Text has no outline, so without words there is nothing to see of it.
        may_be_empty = key in self._unwritten and shape != "text"
        return bool(text or may_be_empty) and len(text) <= LONGEST_TEXT

    def arrow(self, value: Mapping[str, object]) -> Arrow | None:
        """Give one arrow, or None and say why."""
        start, end = _key(value.get("from")), _key(value.get("to"))
        text = plain_words(value.get("text"))
        if start is None or end is None:
            self.problems.append(
                'Each arrow needs "from" and "to", each the id of a box.'
            )
        elif text is None or len(text) > LONGEST_LABEL:
            self.problems.append(
                f'The "text" of the arrow from {start} to {end} must be at most '
                f"{LONGEST_LABEL} characters."
            )
        else:
            return Arrow(start, end, text)
        return None


def _key(value: object) -> str | None:
    # Some models number their boxes.
    text = str(value) if type(value) is int else value
    return text if isinstance(text, str) and _KEY.fullmatch(text) else None


def plain_words(value: object) -> str | None:
    """Give a text on one line, "" for one left out, and None for no text."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    shown = "".join(c for c in value if c.isprintable() or c.isspace() or c in _JOINERS)
    return " ".join(shown.split())


def free_key(taken: Collection[str]) -> str:
    """Give the first key such as `b6` that no box has."""
    return next(key for n in count(1) if (key := f"b{n}") not in taken)


_MIXED = (
    'Write each box and each arrow as an object of its own: a box with "id" and "text",'
    ' and an arrow with "from" and "to".'
)


def _clashes(board: Board, known: Collection[str] = ()) -> list[str]:
    boxes = Counter(box.key for box in board.boxes)
    keys = {*boxes, *known}
    ways = Counter((arrow.start, arrow.end) for arrow in board.arrows)
    free = free_key(keys)
    problems = [] if keys else ["A board needs at least one box."]
    problems += [
        f"There are two boxes with the id {k}." for k, n in boxes.items() if n > 1
    ]
    problems += [
        f"There is a box {k} already. Give a new one an id of its own, such as {free}."
        for k in boxes
        if k in known
    ]
    for start, end in ways:
        problems += [
            f"An arrow goes from {start} to {end}, and there is no box {key}."
            for key in dict.fromkeys((start, end))
            if key not in keys
        ]
    problems += [f"An arrow goes from {a} to itself." for a, b in ways if a == b]
    problems += [
        f"There are two arrows from {a} to {b}. Give their words to one."
        for (a, b), n in ways.items()
        if n > 1
    ]
    return problems
