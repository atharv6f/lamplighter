"""A diagram as a block of text, and as the boxes and arrows it shows.

It is written as a whiteboard is, so a model has one way to learn, and the app
draws both alike.
"""

import json
import re
from typing import cast

from lamplighter.adapters.board_text import (
    DIAGRAM_SHAPES,
    Board,
    board_text,
    quoted,
    read_board,
)
from lamplighter.ports import JsonObject, Unreadable

# More can't be read in the width of a page. A whiteboard has room for them.
MOST_BOXES = 30
MOST_ARROWS = 60
_TITLE = re.compile(r"\s*title:[ \t]*(.*)", re.IGNORECASE)
_FENCE = re.compile(r"^\s*`{3,}\w*\s*$", re.MULTILINE)


def read_diagram(text: str) -> JsonObject | Unreadable:
    """Give what the block shows: its title, way, boxes and arrows."""
    line = _TITLE.match(text)
    rest = text[line.end() :] if line else text
    board = read_board(rest, shapes=DIAGRAM_SHAPES)
    if isinstance(board, Unreadable):
        return board
    title = line[1].strip() if line else _title_inside(rest)
    if problem := _lost(rest, title) or _too_full(board):
        return Unreadable((problem,))
    shown = cast("JsonObject", json.loads(board_text(board)))
    return {"title": title, **shown}


def _title_inside(rest: str) -> str:
    """Give the title that a model wrote into the JSON."""
    return " ".join(str(_json(rest).get("title") or "").split())


def _json(rest: str) -> dict[str, object]:
    return json.loads(rest[rest.index("{") : rest.rindex("}") + 1])


def _lost(rest: str, title: str) -> str | None:
    """Name words that are neither the title nor the JSON, which would be lost."""
    around = rest[: rest.index("{")] + "\n" + rest[rest.rindex("}") + 1 :]
    if words := _FENCE.sub("", around).strip():
        return f"Only a title line may stand before the JSON, and not {quoted(words)}."
    if (inside := _title_inside(rest)) and inside != title:
        return f"It has two titles, {quoted(title)} and {quoted(inside)}."
    return None


def _too_full(board: Board) -> str | None:
    if len(board.boxes) > MOST_BOXES:
        return f"A diagram in a document has at most {MOST_BOXES} boxes."
    if len(board.arrows) > MOST_ARROWS:
        return f"A diagram in a document has at most {MOST_ARROWS} arrows."
    return None


def diagram_text(body: JsonObject) -> str:
    """Give the block's text for a diagram that was read."""
    title = f"title: {body['title']}\n" if body["title"] else ""
    return title + board_text(_board(body))


def diagram_words(body: JsonObject) -> str:
    """Give the words of a diagram that a search looks at."""
    if "broken" in body:
        return ""
    board = _board(body)
    texts = [str(body["title"]), *(box.text for box in board.boxes)]
    texts += dict.fromkeys(box.group for box in board.boxes)
    texts += [arrow.text for arrow in board.arrows]
    return "\n".join(filter(None, texts))


def _board(body: JsonObject) -> Board:
    board = read_board(json.dumps(body), shapes=DIAGRAM_SHAPES)
    assert isinstance(board, Board), "only a diagram that was read is saved so"
    return board
