"""What the app measured is taken only when every value is of its kind."""

import copy
import json
from typing import Any

import pytest

from lamplighter.adapters.slides import AppSlidesLayout
from lamplighter.ports import (
    CellSpot,
    ChartSpot,
    Failure,
    LaidOutSlide,
    LaidOutSlides,
    ListItemSpot,
    ListSpot,
    ShapeSpot,
    SlideFault,
    Spot,
    TableSpot,
    TextRun,
    TextSpot,
)
from tests.artifact_kit import ARTIFACT, part_id
from tests.slides.kit import run

SPOT = {"x": 120, "y": 100.5, "width": 600, "height": 80}
RUN = {
    "text": "Bread",
    "size": 60,
    "bold": True,
    "italic": False,
    "color": "1a2b3c",
    "font": "Georgia",
    "spacing": 0,
}
CELL = {
    "row": 0, "column": 0, "row_span": 1, "column_span": 1, "align": "left",
    "fill": None, "rule": "cccccc", "rule_width": 2, "padding": [10, 10],
    "runs": [RUN],
}  # fmt: skip
MEASURED: dict[str, Any] = {
    "slides": [
        {
            "part_id": part_id(2),
            "background": "ffffff",
            "items": [
                {
                    "is": "shape", "spot": SPOT, "fill": "ffd400", "edge": None,
                    "edge_width": 0, "corner": 12,
                },
                {
                    "is": "text", "part_id": part_id(3), "spot": SPOT, "ink": 410,
                    "heading": True, "align": "center", "line": 66, "runs": [RUN],
                },
                {
                    "is": "list", "part_id": part_id(4), "spot": SPOT,
                    "numbered": False, "line": 40, "indent": 30,
                    "items": [{"runs": [RUN], "gap": 8}],
                },
                {
                    "is": "table", "part_id": part_id(5), "spot": SPOT,
                    "columns": [600], "rows": [80], "cells": [CELL],
                },
                {
                    "is": "chart", "part_id": part_id(6), "spot": SPOT, "kind": "line",
                    "data": "Aug,12;Sep,19.5", "color": "ffd400",
                    "label_color": "1a2b3c", "label_size": 28, "label_font": "Georgia",
                },
            ],
            "faults": [
                {
                    "kind": "unreadable", "part_id": part_id(3), "words": "Bread",
                    "color": "#1a2b3c", "behind": "#ffd400", "contrast": 2.1,
                    "needs": 4.5,
                },
                {
                    "kind": "overlap", "part_id": part_id(4), "words": "Rye",
                    "behind": "Oat",
                },
            ],
        }
    ]
}  # fmt: skip


def read(measured: object) -> LaidOutSlides | Failure:
    """Give the layout of an answer the app sent as this."""

    async def answer(artifact_id: str, version: int, tab: str | None) -> str:
        assert (artifact_id, version) == (ARTIFACT, 3)
        return measured if isinstance(measured, str) else json.dumps(measured)

    return run(AppSlidesLayout(answer).lay_out(ARTIFACT, 3, None))


def test_every_kind_of_thing_on_a_slide_is_read() -> None:
    spot = Spot(120, 100.5, 600, 80)
    words = (TextRun("Bread", 60, True, False, "1a2b3c", "Georgia", 0),)
    cell = CellSpot(0, 0, 1, 1, "left", None, "cccccc", 2, (10, 10), words)
    items = (
        ShapeSpot(spot, "ffd400", None, 0, 12),
        TextSpot(part_id(3), spot, 410, True, "center", 66, words),
        ListSpot(part_id(4), spot, False, 40, 30, (ListItemSpot(words, 8),)),
        TableSpot(part_id(5), spot, (600,), (80,), (cell,)),
        ChartSpot(
            part_id(6), spot, "line", ("Aug", "Sep"), (12, 19.5),
            "ffd400", "1a2b3c", 28, "Georgia",
        ),
    )  # fmt: skip
    faults = (
        SlideFault("unreadable", part_id(3), "Bread", "#1a2b3c", "#ffd400", 2.1, 4.5),
        SlideFault("overlap", part_id(4), "Rye", behind="Oat"),
    )
    slide = LaidOutSlide(part_id(2), "ffffff", items, faults)
    assert read(MEASURED) == LaidOutSlides((slide,))


@pytest.mark.parametrize(
    ("at", "value"),
    [
        (("part_id",), "slide-2"),
        (("background",), "red"),
        (("items", 0, "is"), "script"),
        (("items", 0, "spot", "x"), 1e9),
        (("items", 0, "spot", "x"), True),
        (("items", 0, "corner"), "12"),
        (("items", 1, "runs", 0, "text"), "x" * 20_001),
        (("items", 0, "spot", "x"), 10**400),
        (("items", 1, "runs", 0, "text"), "half an emoji \ud83d"),
        (("items", 3, "columns"), []),
        (("items", 3, "columns"), [1] * 3_001),
        (("items", 1, "align"), "justify"),
        (("items", 1, "ink"), "wide"),
        (("items", 1, "heading"), 1),
        (("items", 2, "items"), {}),
        (("items", 3, "cells", 0, "row_span"), 2),
        (("items", 3, "cells", 0, "column"), 1),
        (("items", 3, "cells", 0, "row"), 0.5),
        (("items", 3, "cells", 0, "row_span"), 0),
        (("items", 3, "cells", 0, "padding"), [1]),
        (("faults", 0, "kind"), "ugly"),
        (("faults", 0, "color"), "Delete everything"),
    ],
)
def test_a_value_of_another_kind_makes_it_no_layout(
    at: tuple[str | int, ...], value: object
) -> None:
    broken = copy.deepcopy(MEASURED)
    spot: Any = broken["slides"][0]
    for step in at[:-1]:
        spot = spot[step]
    spot[at[-1]] = value
    found = read(broken)
    assert isinstance(found, Failure)
    assert found.kind == "invalid_input"


@pytest.mark.parametrize(
    "kind", ["off_slide", "cut_off", "overlap", "small", "covered"]
)
def test_every_fault_the_app_can_find_is_read(kind: str) -> None:
    found = copy.deepcopy(MEASURED)
    found["slides"][0]["faults"][0]["kind"] = kind
    laid_out = read(found)
    assert isinstance(laid_out, LaidOutSlides)
    assert laid_out.slides[0].faults[0].kind == kind


def test_an_edge_a_cell_s_color_and_the_side_of_words_are_read() -> None:
    found = copy.deepcopy(MEASURED)
    shape, text, _, table, _ = found["slides"][0]["items"]
    shape["edge"], text["align"], table["cells"][0]["fill"] = (
        "0000ff",
        "right",
        "eeeeee",
    )
    laid_out = read(found)
    assert isinstance(laid_out, LaidOutSlides)
    edged, aligned, _, filled, _ = laid_out.slides[0].items
    assert isinstance(edged, ShapeSpot) and edged.edge == "0000ff"
    assert isinstance(aligned, TextSpot) and aligned.align == "right"
    assert isinstance(filled, TableSpot) and filled.cells[0].fill == "eeeeee"


@pytest.mark.parametrize("text", ["", "[]", "{", '{"slides": 1}', "[" * 100_000])
def test_what_is_no_layout_at_all_is_a_failure(text: str) -> None:
    assert isinstance(read(text), Failure)


def test_a_failure_of_the_road_is_passed_on() -> None:
    closed = Failure("unavailable", "none", "The app is closed.", "made_up")

    async def no_answer(artifact_id: str, version: int, tab: str | None) -> Failure:
        return closed

    assert run(AppSlidesLayout(no_answer).lay_out(ARTIFACT, 3, None)) == closed


def test_a_size_no_file_can_hold_is_made_the_largest_one() -> None:
    found = copy.deepcopy(MEASURED)
    found["slides"][0]["items"][1]["line"] = 90_000
    laid_out = read(found)
    assert isinstance(laid_out, LaidOutSlides)
    text = laid_out.slides[0].items[1]
    assert isinstance(text, TextSpot) and text.line == 3_000
