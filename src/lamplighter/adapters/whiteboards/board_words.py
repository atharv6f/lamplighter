"""Plain lines to add to a whiteboard, read as the boxes and arrows they name.

A model on this Mac often adds a box as `b6: Customer pays` and an arrow as
`b5 -> b6`. Words alone are never read: they can be a remark, an order or a name.
Then there is nothing, and the model is told how to write it.
"""

import re
from collections.abc import Mapping, Sequence

from lamplighter.adapters.board_text import Box

_KEYED = re.compile(r"([a-z])\d{1,3}:[^|{}<>→]+")
_SIGN = re.compile(r"-{1,5}>|→")


def pieces_in_words(
    text: str, boxes: Sequence[Box], named: Mapping[str, str]
) -> list[Mapping[str, object]] | None:
    """Give the boxes and arrows that plain lines name, or None when it isn't clear.

    `boxes` are on the board already, and `named` gives a box's key by its part id.
    """
    names: dict[str, set[str]] = {}
    for part_id, key in named.items():
        _name(names, key, part_id)
    for box in boxes:
        _name(names, box.key, box.key, box.text)
    # Another letter is part of the words, as in "q1: plan the launch".
    letters = {"b", *(box.key[0] for box in boxes)}
    found: list[Mapping[str, object]] = []
    for line in filter(None, map(str.split, text.splitlines())):
        said = " ".join(line)
        box = _KEYED.fullmatch(said)
        if box is not None and box[1] in letters:
            key, _, words = said.partition(":")
            found.append({"id": key, "text": words.strip()})
            _name(names, key, key, words.strip())
        elif arrow := _arrow(said, names):
            found.append(arrow)
        else:
            return None
    return found or None


def _name(names: dict[str, set[str]], key: str, *said: str) -> None:
    for each in said:
        names.setdefault(each.casefold(), set()).add(key)


def _arrow(line: str, names: Mapping[str, set[str]]) -> Mapping[str, object] | None:
    """Read `b5 -> b6: yes` or `arrow from b5 to b6`, when each end is one box."""
    first, _, rest = line.partition(" ")
    called = first.lower() in ("arrow", "arrow:")
    ends = _SIGN.split(rest if called else line)
    if called and len(ends) == 1:
        ends = rest.split(" to ")
    if len(ends) != 2:
        return None
    start, end = (each.strip() for each in ends)
    nobody = set[str]()
    starts = names.get(start.removeprefix("from ").casefold(), nobody)
    before, _, label = end.partition(":")
    # A colon can stand in a box's own words, so both readings are looked at.
    with_label = names.get(before.strip().casefold(), nobody) if label else nobody
    whole = names.get(end.casefold(), nobody)
    if len(starts) != 1 or len(whole) + len(with_label) != 1:
        return None
    arrow = {"from": next(iter(starts)), "to": next(iter(whole | with_label))}
    return {**arrow, "text": label.strip()} if with_label else arrow
