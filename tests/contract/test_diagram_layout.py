"""The places of diagrams are taken only when every value is of its kind."""

import base64
import copy
import io
import json
from collections.abc import Mapping
from typing import Any

import pytest
from PIL import Image

from lamplighter.adapters import AppDiagramLayout
from lamplighter.ports import DrawnArrow, DrawnBox, Failure, LaidOutDiagram
from tests.artifact_kit import ARTIFACT, part_id
from tests.sqlite.helpers import run

MEASURED: dict[str, Any] = {
    part_id(2): {
        "width": 300, "height": 80.5,
        "items": [
            {
                "x": 0, "y": 10, "width": 90, "height": 40, "corner": 6,
                "fill": "ffffff", "edge": None, "lines": ["Send it", "back"],
                "color": "1a2b3c", "size": 14, "at_left": False,
            },
            {"points": [[90, 30], [120, 30.5]], "color": "6b6e70", "dotted": True},
        ],
    }
}  # fmt: skip


def read(measured: object) -> Mapping[str, LaidOutDiagram] | Failure:
    async def answer(artifact_id: str, version: int, tab: str | None) -> str:
        assert (artifact_id, version) == (ARTIFACT, 3)
        return measured if isinstance(measured, str) else json.dumps(measured)

    return run(AppDiagramLayout(answer).lay_out(ARTIFACT, 3, None))


def test_a_box_and_an_arrow_are_read() -> None:
    lines = ("Send it", "back")
    box = DrawnBox(0, 10, 90, 40, 6, "ffffff", None, lines, "1a2b3c", 14, False)
    arrow = DrawnArrow(((90, 30), (120, 30.5)), "6b6e70", True)
    assert read(MEASURED) == {part_id(2): LaidOutDiagram(300, 80.5, (box, arrow))}


@pytest.mark.parametrize(
    ("place", "value"),
    [
        (("width",), 0),
        (("height",), "80"),
        (("items",), {}),
        (("items",), ["x"] * 1_001),
        (("items", 0, "x"), True),
        (("items", 0, "x"), 100_001),
        (("items", 0, "width"), -1),
        (("items", 0, "fill"), '"/><evil'),
        (("items", 0, "color"), None),
        (("items", 0, "lines"), [7]),
        (("items", 0, "lines"), ["\ud83d"]),
        (("items", 0, "lines"), ["a" * 1_001]),
        (("items", 0, "at_left"), 1),
        (("items", 1, "points"), [[1, 2]]),
        (("items", 1, "points"), [[1, 2], [3]]),
        (("items", 1, "color"), "red"),
        (("picture",), 7),
        (("picture",), "no base64"),
        (("picture",), base64.b64encode(b"<svg/>").decode()),
    ],
)
def test_a_value_of_another_kind_makes_the_whole_no_layout(
    place: tuple[str | int, ...], value: object
) -> None:
    broken = copy.deepcopy(MEASURED)
    held: Any = broken[part_id(2)]
    for name in place[:-1]:
        held = held[name]
    held[place[-1]] = value
    refused = read(broken)
    assert isinstance(refused, Failure)
    assert refused.kind == "invalid_input"


def test_the_picture_of_a_diagram_comes_with_it() -> None:
    out = io.BytesIO()
    Image.new("RGB", (4, 2)).save(out, "PNG")
    sent = copy.deepcopy(MEASURED)
    held: Any = sent[part_id(2)]
    held["picture"] = base64.b64encode(out.getvalue()).decode()
    found = read(sent)
    assert not isinstance(found, Failure)
    assert found[part_id(2)].picture == out.getvalue()


@pytest.mark.parametrize(
    "whole", ["no json", "[" * 100_000, "[]", '{"p-1": {}}', "NaN"]
)
def test_what_is_no_layout_at_all_is_refused(whole: str) -> None:
    assert isinstance(read(whole), Failure)


def test_why_there_is_none_is_passed_on() -> None:
    closed = Failure("unavailable", "none", "Closed.", "made_up")

    async def no_answer(artifact_id: str, version: int, tab: str | None) -> Failure:
        return closed

    assert run(AppDiagramLayout(no_answer).lay_out(ARTIFACT, 3, None)) == closed
