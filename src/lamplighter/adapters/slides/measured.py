"""What the app measured on each slide, read from its JSON.

It comes from a page that shows words from anywhere, so nothing in it is
taken on trust: a value of another kind or size makes the whole of it no
layout.
"""

import json
import re
from collections.abc import Callable
from typing import cast

from lamplighter.adapters.slides.slide_chart import chart_of
from lamplighter.ports import (
    Align,
    CellSpot,
    ChartSpot,
    Failure,
    LaidOutSlide,
    LaidOutSlides,
    ListItemSpot,
    ListSpot,
    ShapeSpot,
    SlideFault,
    SlideFaultKind,
    SlideItem,
    Spot,
    TableSpot,
    TextRun,
    TextSpot,
    is_part_id,
)

_COLOR = re.compile(r"[0-9a-f]{6}\Z")
_FAULT_COLOR = re.compile(r"#[0-9a-f]{6}\Z")
_ALIGNS: dict[str, Align] = {"left": "left", "center": "center", "right": "right"}
_FAULTS: dict[str, SlideFaultKind] = {
    "off_slide": "off_slide",
    "cut_off": "cut_off",
    "overlap": "overlap",
    "unreadable": "unreadable",
    "small": "small",
    "covered": "covered",
}
# Far more than a slide can show, and small enough to hold in memory.
_MOST_ENTRIES = 5_000
_MOST_TEXT = 20_000
_FARTHEST = 100_000.0
_LARGEST = 3_000.0
# A file's table takes time with each place in it, filled or not.
_MOST_PLACES = 3_000


def layout_of(measured: str) -> LaidOutSlides | Failure:
    """Give the layout, or a Failure when the text is not one."""
    try:
        whole = _Fields(json.loads(measured))
        return LaidOutSlides(whole.every("slides", _slide))
    except (_NotALayout, ValueError, RecursionError):
        return Failure(
            kind="invalid_input",
            effect="none",
            message="The app gave no usable layout of the slides.",
            source="slides_layout",
        )


class _NotALayout(Exception):
    pass


class _Fields:
    # One JSON object, whose fields are read by the kind they must have.

    def __init__(self, value: object) -> None:
        if not isinstance(value, dict):
            raise _NotALayout
        self._held = cast("dict[str, object]", value)

    def text(self, name: str) -> str:
        value = self._held.get(name)
        if not isinstance(value, str) or len(value) > _MOST_TEXT:
            raise _NotALayout
        # Half an emoji is text in JSON, and can't be saved.
        value.encode("utf-8")
        return value

    def number(self, name: str) -> float:
        return _number(self._held.get(name))

    def size(self, name: str) -> float:
        # More than this fills no slide, and no file can hold it.
        return min(max(self.number(name), 0), _LARGEST)

    def count(self, name: str) -> int:
        value = self.number(name)
        if value != int(value) or not 0 <= value <= _MOST_ENTRIES:
            raise _NotALayout
        return int(value)

    def flag(self, name: str) -> bool:
        value = self._held.get(name)
        if not isinstance(value, bool):
            raise _NotALayout
        return value

    def color(self, name: str, written: re.Pattern[str] = _COLOR) -> str:
        value = self.text(name)
        if not written.match(value):
            raise _NotALayout
        return value

    def maybe_color(self, name: str) -> str | None:
        return None if self._held.get(name) is None else self.color(name)

    def part(self) -> str:
        value = self.text("part_id")
        if not is_part_id(value):
            raise _NotALayout
        return value

    def align(self) -> Align:
        if (value := _ALIGNS.get(self.text("align"))) is None:
            raise _NotALayout
        return value

    def spot(self) -> Spot:
        spot = _Fields(self._held.get("spot"))
        return Spot(*(spot.number(each) for each in ("x", "y", "width", "height")))

    def numbers(self, name: str) -> tuple[float, ...]:
        return tuple(_number(each) for each in self._list(name))

    def every[T](self, name: str, read: "Callable[[_Fields], T]") -> tuple[T, ...]:
        return tuple(read(_Fields(each)) for each in self._list(name))

    def _list(self, name: str) -> list[object]:
        value = self._held.get(name)
        if not isinstance(value, list):
            raise _NotALayout
        entries = cast("list[object]", value)
        if len(entries) > _MOST_ENTRIES:
            raise _NotALayout
        return entries


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _NotALayout
    # What is no number fails this too, and a whole number too long to turn
    # into another kind does no harm.
    if not abs(value) <= _FARTHEST:
        raise _NotALayout
    return float(value)


def _slide(slide: _Fields) -> LaidOutSlide:
    return LaidOutSlide(
        part_id=slide.part(),
        background=slide.color("background"),
        items=slide.every("items", _item),
        faults=slide.every("faults", _fault),
    )


def _item(item: _Fields) -> SlideItem:
    read = _ITEMS.get(item.text("is"))
    if read is None:
        raise _NotALayout
    return read(item)


def _shape(item: _Fields) -> SlideItem:
    return ShapeSpot(
        spot=item.spot(),
        fill=item.maybe_color("fill"),
        edge=item.maybe_color("edge"),
        edge_width=item.size("edge_width"),
        corner=item.number("corner"),
    )


def _text(item: _Fields) -> SlideItem:
    return TextSpot(
        part_id=item.part(),
        spot=item.spot(),
        ink=item.size("ink"),
        heading=item.flag("heading"),
        align=item.align(),
        line=item.size("line"),
        runs=item.every("runs", _run),
    )


def _list(item: _Fields) -> SlideItem:
    return ListSpot(
        part_id=item.part(),
        spot=item.spot(),
        numbered=item.flag("numbered"),
        line=item.size("line"),
        indent=item.size("indent"),
        items=item.every(
            "items",
            lambda each: ListItemSpot(each.every("runs", _run), each.size("gap")),
        ),
    )


def _table(item: _Fields) -> SlideItem:
    table = TableSpot(
        part_id=item.part(),
        spot=item.spot(),
        columns=item.numbers("columns"),
        rows=item.numbers("rows"),
        cells=item.every("cells", _cell),
    )
    # No place at all, or a cell outside them, would stop the file from being made.
    if not 0 < len(table.rows) * len(table.columns) <= _MOST_PLACES:
        raise _NotALayout
    for cell in table.cells:
        if (
            cell.row + cell.row_span > len(table.rows)
            or cell.column + cell.column_span > len(table.columns)
            or not (cell.row_span and cell.column_span)
        ):
            raise _NotALayout
    return table


def _cell(cell: _Fields) -> CellSpot:
    padding = cell.numbers("padding")
    if len(padding) != 2:
        raise _NotALayout
    return CellSpot(
        row=cell.count("row"),
        column=cell.count("column"),
        row_span=cell.count("row_span"),
        column_span=cell.count("column_span"),
        align=cell.align(),
        fill=cell.maybe_color("fill"),
        rule=cell.maybe_color("rule"),
        rule_width=cell.size("rule_width"),
        padding=(padding[0], padding[1]),
        runs=cell.every("runs", _run),
    )


def _chart(item: _Fields) -> SlideItem:
    chart, _ = chart_of(item.text("kind"), item.text("data"))
    # A chart whose numbers can't be read is a fault of its own, told from
    # the part. Here it is a chart that shows nothing.
    return ChartSpot(
        part_id=item.part(),
        spot=item.spot(),
        kind=chart.kind if chart else "bar",
        names=chart.names if chart else (),
        values=chart.values if chart else (),
        color=item.color("color"),
        label_color=item.color("label_color"),
        label_size=item.size("label_size"),
        label_font=item.text("label_font"),
    )


def _run(run: _Fields) -> TextRun:
    return TextRun(
        text=run.text("text"),
        size=run.size("size"),
        bold=run.flag("bold"),
        italic=run.flag("italic"),
        color=run.color("color"),
        font=run.text("font"),
        spacing=run.number("spacing"),
    )


def _fault(fault: _Fields) -> SlideFault:
    kind = _FAULTS.get(fault.text("kind"))
    if kind is None:
        raise _NotALayout
    basic = SlideFault(kind, fault.part(), fault.text("words"))
    if kind == "overlap":
        return SlideFault(kind, basic.part_id, basic.words, behind=fault.text("behind"))
    if kind == "unreadable":
        return SlideFault(
            kind,
            basic.part_id,
            basic.words,
            color=fault.color("color", _FAULT_COLOR),
            behind=fault.color("behind", _FAULT_COLOR),
            contrast=fault.number("contrast"),
            needs=fault.number("needs"),
        )
    return basic


_ITEMS: dict[str, Callable[[_Fields], SlideItem]] = {
    "shape": _shape,
    "text": _text,
    "list": _list,
    "table": _table,
    "chart": _chart,
}
