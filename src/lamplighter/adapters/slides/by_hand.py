"""What you change on a slide with the mouse: a thing's place, size and color.

A thing is a box, or a block of the frame round some boxes, such as a card.
The app works out how its style must be for it to stand where you put it, and
only the few styles listed here are ever taken from it.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.adapters.slides.slide_tags import PLACE, Tag
from lamplighter.ports import JsonObject

_LENGTH = r"\d{1,4}px"
_COLOR = r"var\(--(text|quiet|accent|page)\)"
# `translate` moves a thing and leaves the room it had, so nothing round it
# moves along. A margin gives back the room that a new size takes.
_STYLES = {
    "translate": f"-?{_LENGTH} -?{_LENGTH}",
    "width": _LENGTH,
    "height": f"{_LENGTH}|auto",
    "min-height": _LENGTH,
    # What a box may grow to at most would keep the size you drag it to away.
    "max-width": "none",
    "max-height": "none",
    "margin-right": f"-?{_LENGTH}",
    "margin-bottom": f"-?{_LENGTH}",
    "flex": "none",
    "align-self": "start",
    "display": "inline-block",
    "position": "relative",
    "z-index": r"\d{1,3}",
    "color": _COLOR,
    "background": _COLOR,
}
_CLOSED_BY = {'"': '"', "'": "'", "(": ")"}


@dataclass(frozen=True, slots=True)
class ByHand:
    """One change: the thing's style, and which block of the frame it is.

    `up` counts from the box to the block that holds it, and is 0 for the box.
    `holds` are the ids of the boxes in that block, so a frame that has
    changed since is never taken for the one you saw.
    """

    style: Mapping[str, str]
    up: int = 0
    holds: frozenset[str] = frozenset()


def read_by_hand(asked: JsonObject) -> ByHand | None:
    """Read what the app asks for, or give None when a value isn't right."""
    style, up, holds = asked.get("style"), asked.get("up", 0), asked.get("holds", [])
    if not isinstance(style, Mapping) or not style or set(asked) - _KEYS:
        return None
    if not isinstance(up, int) or isinstance(up, bool) or up < 0:
        return None
    if isinstance(holds, str) or not isinstance(holds, Sequence):
        return None
    given: dict[str, str] = {}
    for name, value in style.items():
        allowed = _STYLES.get(name)
        if not isinstance(value, str) or not allowed:
            return None
        if not re.fullmatch(allowed, value, re.ASCII):
            return None
        given[name] = value
    return ByHand(given, up, frozenset(str(each) for each in holds))


_KEYS = frozenset({"style", "up", "holds"})


def with_style(tag: Tag, style: Mapping[str, str]) -> Tag:
    """Give an element with these styles in place of the ones of the same name."""
    kept = [
        each.strip()
        for each in _declarations(tag.get("style"))
        if each.strip() and each.split(":")[0].strip().lower() not in style
    ]
    new = [f"{name}:{value}" for name, value in style.items()]
    return tag.with_attribute("style", ";".join((*kept, *new)))


def _declarations(style: str) -> list[str]:
    """Split a style at each `;` that is in no text and in no bracket.

    What is left open at the end is closed there, as a browser does. Or it
    would take in whatever is written after it.
    """
    found: list[str] = []
    waits_for: list[str] = []
    start = 0
    for at, char in enumerate(style):
        if waits_for and char == waits_for[-1]:
            waits_for.pop()
        elif waits_for and waits_for[-1] != ")":
            continue
        elif char in _CLOSED_BY:
            waits_for.append(_CLOSED_BY[char])
        elif char == ";" and not waits_for:
            found.append(style[start:at])
            start = at + 1
    return [*found, style[start:] + "".join(reversed(waits_for))]


def with_block_style(
    frame: Tag, place: str, hand: ByHand, places: Mapping[str, str]
) -> Tag | None:
    """Give the frame with a block in it styled, or None when it isn't there.

    `places` gives the id of the box in each place. The slide itself is no
    block: it can't be moved.
    """
    path = _path_to(frame, place)
    if path is None or not 0 < hand.up < len(path):
        return None
    return _changed(frame, path[: -hand.up], hand, places)


def _path_to(tag: Tag, place: str) -> tuple[int, ...] | None:
    for at, each in enumerate(tag.inside):
        if isinstance(each, str):
            continue
        if each.name == PLACE and each.get("name") == place:
            return (at,)
        under = _path_to(each, place)
        if under is not None:
            return (at, *under)
    return None


def _changed(
    tag: Tag, path: tuple[int, ...], hand: ByHand, places: Mapping[str, str]
) -> Tag | None:
    if not path:
        # A place stays in the frame when its box is taken out.
        held = frozenset(places[name] for name in _places_in(tag) if name in places)
        return with_style(tag, hand.style) if held == hand.holds else None
    first, *rest = path
    each = tag.inside[first]
    new = None if isinstance(each, str) else _changed(each, tuple(rest), hand, places)
    if new is None:
        return None
    return replace(tag, inside=(*tag.inside[:first], new, *tag.inside[first + 1 :]))


def _places_in(tag: Tag) -> Iterator[str]:
    return (each.get("name") for each in tag.every() if each.name == PLACE)
