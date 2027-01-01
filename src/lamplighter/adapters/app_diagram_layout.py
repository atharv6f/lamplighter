"""The places of a document's diagrams as the app works them out.

What the app sends is checked value by value: it ends up in a file that other
people open.
"""

import base64
import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import cast

from lamplighter.ports import (
    DrawnArrow,
    DrawnBox,
    Failure,
    LaidOutDiagram,
    is_part_id,
)

_COLOR = re.compile(r"[0-9a-f]{6}\Z")
# Far more than a full diagram has, and small enough for any file.
_MOST_ITEMS = 1_000
_MOST_TEXT = 1_000
_FARTHEST = 100_000.0
_PNG_START = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
_PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"


@dataclass(frozen=True)
class AppDiagramLayout:
    """Places diagrams in the app.

    `measured` waits for the JSON the app sends for one version of a document,
    or gives why there is none.
    """

    measured: Callable[[str, int, str | None], Awaitable[str | Failure]]

    async def lay_out(
        self, artifact_id: str, version: int, tab: str | None
    ) -> Mapping[str, LaidOutDiagram] | Failure:
        """Give where everything in each diagram stands."""
        found = await self.measured(artifact_id, version, tab)
        if isinstance(found, Failure):
            return found
        try:
            return _diagrams(json.loads(found))
        except (_NotALayout, ValueError, RecursionError):
            return Failure(
                kind="invalid_input",
                effect="none",
                message="The app gave no usable places for the diagrams.",
                source="diagram_layout",
            )


class _NotALayout(Exception):
    pass


def _diagrams(value: object) -> dict[str, LaidOutDiagram]:
    found: dict[str, LaidOutDiagram] = {}
    for part_id, each in _object(value).items():
        if not is_part_id(part_id):
            raise _NotALayout
        fields = _object(each)
        width, height = _number(fields.get("width")), _number(fields.get("height"))
        if width <= 0 or height <= 0:
            raise _NotALayout
        items = tuple(_item(_object(item)) for item in _list(fields.get("items")))
        picture = _picture(fields.get("picture"))
        found[part_id] = LaidOutDiagram(width, height, items, picture)
    return found


def _picture(value: object) -> bytes | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _NotALayout
    data = base64.b64decode(value, validate=True)
    if not data.startswith(_PNG_START) or not data.endswith(_PNG_END):
        raise _NotALayout
    return data


def _item(fields: Mapping[str, object]) -> DrawnBox | DrawnArrow:
    if "points" in fields:
        points = tuple(_point(each) for each in _list(fields["points"]))
        if len(points) < 2:
            raise _NotALayout
        return DrawnArrow(points, _color(fields.get("color")), _flag(fields, "dotted"))
    return DrawnBox(
        x=_number(fields.get("x")),
        y=_number(fields.get("y")),
        width=_size(fields.get("width")),
        height=_size(fields.get("height")),
        corner=_size(fields.get("corner")),
        fill=_maybe_color(fields.get("fill")),
        edge=_maybe_color(fields.get("edge")),
        lines=tuple(_text(each) for each in _list(fields.get("lines"))),
        color=_color(fields.get("color")),
        size=_size(fields.get("size")),
        at_left=_flag(fields, "at_left"),
    )


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _NotALayout
    return cast("dict[str, object]", value)


def _list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise _NotALayout
    entries = cast("list[object]", value)
    if len(entries) > _MOST_ITEMS:
        raise _NotALayout
    return entries


def _point(value: object) -> tuple[float, float]:
    match _list(value):
        case [x, y]:
            return _number(x), _number(y)
        case _:
            raise _NotALayout


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _NotALayout
    # What is no number fails this too.
    if not abs(value) <= _FARTHEST:
        raise _NotALayout
    return float(value)


def _size(value: object) -> float:
    size = _number(value)
    if size < 0:
        raise _NotALayout
    return size


def _flag(fields: Mapping[str, object], name: str) -> bool:
    value = fields.get(name)
    if not isinstance(value, bool):
        raise _NotALayout
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or len(value) > _MOST_TEXT:
        raise _NotALayout
    # Half an emoji is text in JSON, and can't be saved.
    value.encode("utf-8")
    return value


def _color(value: object) -> str:
    text = _text(value)
    if not _COLOR.match(text):
        raise _NotALayout
    return text


def _maybe_color(value: object) -> str | None:
    return None if value is None else _color(value)
