"""Moves the parts of a job's page about, as you ask for it in words. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal, cast

from lamplighter.ports import (
    JobLayout,
    JobPart,
    JsonValue,
    layout_fields,
    layout_problem,
)

type PartPlace = Literal["top", "left", "right", "off"]
UNDER_ITSELF = "{part} can't stand under itself."
UNDER_ONE_OFF = "{under} is off the page, so nothing can stand under it."
SAYS_NOTHING = "Say where {part} goes with to or under, or give it a name."
# How a page is laid out until you move something. The app puts what needs you, when
# something does, in the same first place.
AS_IT_STARTS = JobLayout(
    top=("headline",),
    left=("needs_you", "page", "result"),
    right=("done_lately", "coming_up", "what_it_may_do"),
)
_PLACES: tuple[PartPlace, ...] = ("top", "left", "right", "off")


@dataclass(frozen=True, slots=True)
class PartMove:
    """One part of the page, and what is to become of it.

    `to` puts it first in that place, or takes it off the page. `under` puts it
    right under another part. `name` is its new heading, and an empty one gives
    it its own again.
    """

    part: JobPart
    to: PartPlace | None = None
    under: JobPart | None = None
    name: str | None = None


def moves_asked(given: JsonValue) -> tuple[PartMove, ...]:
    """Give the moves of a tool's call, whose form was checked before. None for none."""
    return tuple(
        PartMove(**cast(dict[str, Any], each))
        for each in cast(list[JsonValue], given or [])
    )


def rearranged(layout: JobLayout | None, moves: Sequence[PartMove]) -> JobLayout | str:
    """Give the layout after the moves, in their order, or why it can't be so."""
    now = layout or AS_IT_STARTS
    for move in moves:
        moved = _moved(now, move)
        if isinstance(moved, str):
            return moved
        now = moved
    return layout_problem(layout_fields(now)) or now


def _moved(layout: JobLayout, move: PartMove) -> JobLayout | str:
    if move.to is None and move.under is None and move.name is None:
        return SAYS_NOTHING.format(part=move.part)
    if move.name is not None:
        names = {**dict(layout.names), move.part: move.name.strip()}
        kept = sorted((part, name) for part, name in names.items() if name)
        layout = replace(layout, names=tuple(kept))
    if move.under is not None:
        return _under(layout, move.part, move.under)
    return layout if move.to is None else _first_in(layout, move.part, move.to)


def _under(layout: JobLayout, part: JobPart, under: JobPart) -> JobLayout | str:
    if part == under:
        return UNDER_ITSELF.format(part=part)
    if under in layout.off:
        return UNDER_ONE_OFF.format(under=under)
    left = _without(layout, part)
    place = _place_of(left, under)
    there = _in(left, place)
    at = there.index(under) + 1
    return _with(left, place, (*there[:at], part, *there[at:]))


def _first_in(layout: JobLayout, part: JobPart, place: PartPlace) -> JobLayout:
    left = _without(layout, part)
    return _with(left, place, (part, *_in(left, place)))


def _without(layout: JobLayout, part: JobPart) -> JobLayout:
    place = _place_of(layout, part)
    parts = _in(layout, place)
    at = parts.index(part)
    return _with(layout, place, parts[:at] + parts[at + 1 :])


def _place_of(layout: JobLayout, part: JobPart) -> PartPlace:
    return next(place for place in _PLACES if part in _in(layout, place))


def _in(layout: JobLayout, place: PartPlace) -> tuple[JobPart, ...]:
    return {
        "top": layout.top,
        "left": layout.left,
        "right": layout.right,
        "off": layout.off,
    }[place]


def _with(layout: JobLayout, place: PartPlace, parts: tuple[JobPart, ...]) -> JobLayout:
    match place:
        case "top":
            return replace(layout, top=parts)
        case "left":
            return replace(layout, left=parts)
        case "right":
            return replace(layout, right=parts)
        case "off":
            return replace(layout, off=parts)
