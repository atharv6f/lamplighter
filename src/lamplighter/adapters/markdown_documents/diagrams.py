"""A diagram as a block of text, and as the boxes and arrows it shows.

It is written as a whiteboard is, so a model has one way to learn, and the app
draws both alike.
"""

import json
import re
from typing import cast

from lamplighter.adapters.board_text import Board, board_text, read_board
from lamplighter.ports import JsonObject, Unreadable

# More can't be read in the width of a page. A whiteboard has room for them.
MOST_BOXES = 30
_TITLE = re.compile(r"\s*title:[ \t]*(.*)")


def read_diagram(text: str) -> JsonObject | Unreadable:
    """Give what the block shows: its title, way, boxes and arrows."""
    title = _TITLE.match(text)
    board = read_board(text[title.end() :] if title else text)
    if isinstance(board, Unreadable):
        return board
    if len(board.boxes) > MOST_BOXES:
        return Unreadable((f"A diagram in a document has at most {MOST_BOXES} boxes.",))
    shown = cast("JsonObject", json.loads(board_text(board)))
    return {"title": title[1].strip() if title else "", **shown}


def diagram_text(body: JsonObject) -> str:
    """Give the block's text for a diagram that was read."""
    title = f"title: {body['title']}\n" if body["title"] else ""
    return title + board_text(_board(body))


def diagram_words(body: JsonObject) -> str:
    """Give the words of a diagram that a search looks at."""
    if "broken" in body:
        return ""
    texts = [str(body["title"]), *(box.text for box in _board(body).boxes)]
    return "\n".join(filter(None, texts))


def _board(body: JsonObject) -> Board:
    board = read_board(json.dumps(body))
    assert isinstance(board, Board), "only a diagram that was read is saved so"
    return board
