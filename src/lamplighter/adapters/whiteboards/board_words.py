"""Plain words to add to a whiteboard, read as the boxes and arrows they name.

A model on this Mac often adds a box by its words alone, and an arrow as
`b5 -> b6`. Only a line that can be one thing is read. The rest gives nothing, so
that the model is told how to write it.
"""

import re
from collections.abc import Iterable, Mapping, Sequence

from lamplighter.adapters.board_text import Box, free_key

_JOINS = re.compile(
    r"(?:arrow:?\s+)?(?:from\s+)?(?P<start>[^|]+?)\s*(?:-+>|→)\s*(?P<end>[^|]+)",
    re.IGNORECASE,
)
_SAYS_TO = re.compile(
    r"arrow:?\s+(?:from\s+)?(?P<start>[^|]+?)\s+to\s+(?P<end>[^|]+)", re.IGNORECASE
)
_KEYED = re.compile(r"(?P<key>[a-z]\d{1,3})\s*:\s*(?P<words>[^|{}<>]+)")
# Words that open an order, such as "Add a box for the bill", and not a box's text.
_ORDER = re.compile(
    r"(?:an? )?(?:add|arrow|box|connect|draw|insert|join|link|new|note|put)\b",
    re.IGNORECASE,
)
# A box says a thing in a few words. With more marks than these it is something else.
_PLAIN = re.compile(r"[^\W_][^|{}<>\[\]:;\n→]*")


def pieces_in_words(
    text: str, boxes: Sequence[Box], named: Mapping[str, str]
) -> list[Mapping[str, object]] | None:
    """Give the boxes and arrows that plain words name, or None when it isn't clear.

    `boxes` are on the board already, and `named` gives a box's key by its part id.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    keys = {**named, **_keys_of(boxes)}
    found: list[Mapping[str, object]] = []
    for line in lines:
        if said := _KEYED.fullmatch(line):
            found.append({"id": said["key"], "text": said["words"]})
            keys[said["key"]] = keys[said["words"].casefold()] = said["key"]
        elif arrow := _arrow(line, keys):
            found.append(arrow)
        elif len(lines) == 1 and _is_a_box(line, keys):
            found.append({"id": free_key([box.key for box in boxes]), "text": line})
        else:
            return None
    return found or None


def _keys_of(boxes: Sequence[Box]) -> dict[str, str]:
    """Give each box's key by the key and by its words, where only it says them."""
    said = [box.text.casefold() for box in boxes]
    words = {box.text.casefold(): box.key for box in boxes}
    alone = {text: key for text, key in words.items() if said.count(text) == 1}
    return {**alone, **{box.key: box.key for box in boxes}}


def _arrow(line: str, keys: Mapping[str, str]) -> Mapping[str, object] | None:
    said = _JOINS.fullmatch(line) or _SAYS_TO.fullmatch(line)
    if said is None:
        return None
    end, _, words = said["end"].partition(":")
    ends = [_key(each, keys) for each in (said["start"], end)]
    if None in ends:
        return None
    arrow = {"from": ends[0], "to": ends[1]}
    return {**arrow, "text": words.strip()} if words.strip() else arrow


def _key(end: str, keys: Mapping[str, str]) -> str | None:
    end = end.strip().strip('"')
    return keys.get(end) or keys.get(end.casefold())


def _is_a_box(line: str, keys: Iterable[str]) -> bool:
    """Say whether a line is the words of one new box, and of nothing else.

    One that names a box that is there may ask for an arrow, or for another change.
    """
    if _ORDER.match(line) or not _PLAIN.fullmatch(line):
        return False
    return not any(
        re.search(rf"(?<!\w){re.escape(key)}(?!\w)", line, re.IGNORECASE)
        for key in keys
        if key
    )
