"""A slide taken apart into its frame and its boxes, and put together again.

A box is what you press or comment on: a heading, a text, a list, a table or
a chart. The frame is everything round them, such as the grid and the color
blocks, with an empty place where each box goes. So a box can change alone,
and the other boxes stay letter for letter as they were.
"""

import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from itertools import count

from lamplighter.adapters.slides.slide_chart import chart_of
from lamplighter.adapters.slides.slide_css import wrong_in_css
from lamplighter.adapters.slides.slide_pairs import paired
from lamplighter.adapters.slides.slide_tags import (
    CHART,
    NOTES,
    PLACE,
    Tag,
    lines_of,
    words_of,
    written,
)

STYLE = "style"
SLIDE = "slide"
HEADING = "heading"
TEXT = "text"
LIST = "list"
TABLE = "table"
CHART_BOX = "chart"

_KIND_OF = {
    "h1": HEADING, "h2": HEADING, "h3": HEADING, "p": TEXT, "ul": LIST,
    "ol": LIST, "table": TABLE, CHART: CHART_BOX,
}  # fmt: skip
_INLINE = frozenset({"b", "i", "span"})
_BLOCKS = frozenset(_KIND_OF) | {"div", "section"}
_NAME_CHARS = 80
# Far more than anyone can read on a slide. Finding out which box is which,
# and measuring the slide, take longer with each one.
MOST_BOXES = 100
MOST_ELEMENTS = 1_500


@dataclass(frozen=True, slots=True)
class Box:
    """One box: where it goes in the frame, its kind, and its element.

    `part_id` is the id of the part it was read from, or "" for a new one.
    The element itself holds no id.
    """

    place: str
    kind: str
    tag: Tag
    part_id: str = ""


@dataclass(frozen=True, slots=True)
class Slide:
    """One slide: its frame with a place for each box, the boxes, and the notes."""

    frame: Tag
    boxes: tuple[Box, ...]
    notes: str = ""

    @property
    def name(self) -> str:
        """Give the slide's name: its first heading, or its first words."""
        headings = [box for box in self.boxes if box.kind == HEADING]
        first = next(iter((*headings, *self.boxes)), None)
        return one_line(words_of(first.tag)) if first else ""


@dataclass(slots=True)
class _Found:
    boxes: list[Box] = field(default_factory=list[Box])
    notes: list[str] = field(default_factory=list[str])


def take_apart(section: Tag) -> tuple[Slide, tuple[str, ...]]:
    """Give a slide's frame and boxes, and what is wrong with it."""
    found = _Found()
    frame = _around(section, found)
    wrong = [*_wrong_styles(section)]
    if len(found.boxes) > MOST_BOXES or sum(1 for _ in section.every()) > MOST_ELEMENTS:
        wrong.append("The slide holds far too much. Make several slides of it.")
    if not found.boxes:
        wrong.append("The slide shows no words, table or chart.")
    slide = Slide(frame, tuple(found.boxes), "\n".join(found.notes))
    return slide, tuple(dict.fromkeys(wrong))


def matched(after: Slide, before: Slide) -> Slide:
    """Give a changed slide with the ids and places of the boxes it had before.

    A box is the same one when its text gives the same id, when it says the
    same, or when it stands between the same neighbors and is of the same
    sort. Any other box is new.
    """
    same = _same_boxes(after.boxes, before.boxes)
    taken = {box.place for box in same.values()}
    free = (name for n in count(1) if (name := f"b{n}") not in taken)
    used: set[str] = set()
    boxes: list[Box] = []
    for i, box in enumerate(after.boxes):
        old = same.get(i)
        # A box that came from another slide may bring a place that is taken.
        keeps = old is not None and old.place not in used
        place = old.place if old and keeps else next(free)
        used.add(place)
        boxes.append(replace(box, place=place, part_id=old.part_id if old else ""))
    names = {old.place: new.place for old, new in zip(after.boxes, boxes, strict=True)}
    return replace(after, frame=_renamed(after.frame, names), boxes=tuple(boxes))


def box_of(tag: Tag, place: str, part_id: str) -> Box:
    """Give a saved box. Its element says what kind of box it is."""
    return Box(place, _KIND_OF.get(tag.name, TEXT), tag, part_id)


def same_sort(one: str, other: str) -> bool:
    """Say whether a box of one kind can become the other: all but these are words."""
    return one == other or not {one, other} & {TABLE, CHART_BOX}


def put_together(slide: Slide, with_ids: bool) -> Tag:
    """Give the slide as one element again, as the model writes it.

    A box whose place is gone from the frame, or taken by another box, comes
    at the end, so it is never lost without a word. The app does the same.
    """
    free = {each.get("name") for each in slide.frame.every() if each.name == PLACE}
    boxes: dict[str, Tag] = {}
    loose: list[Tag] = []
    for box in slide.boxes:
        tag = box.tag.with_attribute("id", box.part_id if with_ids else "")
        if box.place in free and box.place not in boxes:
            boxes[box.place] = tag
        else:
            loose.append(tag)
    whole = _filled(slide.frame, boxes)
    notes = (_notes(slide.notes),) if slide.notes else ()
    return replace(whole, inside=(*whole.inside, *loose, *notes))


def one_line(text: str) -> str:
    """Give a text as one short line without characters no one can see."""
    shown = (c for c in text if unicodedata.category(c)[0] != "C")
    return "".join(shown)[:_NAME_CHARS].strip()


def _notes(text: str) -> Tag:
    first, *rest = text.split("\n")
    broken = (piece for line in rest for piece in (Tag("br"), line))
    return Tag(NOTES, (), (first, *broken))


def _around(tag: Tag, found: _Found) -> Tag:
    """Give an element with a place where each box in it was."""
    inside: list[Tag | str] = []
    for i, each in enumerate(tag.inside):
        if isinstance(each, str) and not each.strip():
            # The space between two words is one. Between two blocks it shows
            # nothing.
            if all(map(_is_inline, tag.inside[max(i - 1, 0) : i + 2 : 2])):
                inside.append(" ")
            continue
        framed = _framed(each, found)
        if framed is not None:
            inside.append(framed)
    return replace(tag.with_attribute("id", ""), inside=tuple(inside))


def _is_inline(each: Tag | str) -> bool:
    return isinstance(each, str) or each.name in _INLINE


def _framed(each: Tag | str, found: _Found) -> Tag | str | None:
    # What stays in the frame at this spot: the element, a place, or nothing.
    if isinstance(each, str):
        # Words straight in the frame get an element, so they are a box too.
        return _framed(Tag("span", (), (each,)), found)
    if each.name == NOTES:
        found.notes += lines_of(each)
        return None
    kind = _kind(each)
    if kind is None:
        return _around(each, found)
    place = f"b{len(found.boxes) + 1}"
    found.boxes.append(Box(place, kind, without_ids(each), each.get("id")))
    return Tag(PLACE, (("name", place),))


def _kind(tag: Tag) -> str | None:
    # None for what only holds other boxes, or only colors a place.
    if tag.name in (CHART, "table"):
        return _KIND_OF[tag.name]
    if not words_of(tag):
        return None
    if tag.name in _KIND_OF:
        return _KIND_OF[tag.name]
    if tag.name in _INLINE:
        return TEXT
    if any(each.name in _BLOCKS for each in tag.every() if each is not tag):
        return None
    return TEXT


def box_faults(box: Box) -> Iterator[str]:
    """Say what is wrong with a box, however it is laid out."""
    tag = box.tag
    if box.kind == CHART_BOX:
        wrong = chart_of(tag.get("type"), tag.get("data"))[1]
        if wrong:
            yield wrong
    if box.kind == TABLE:
        rows = [each for each in tag.every() if each.name == "tr"]
        if len(rows) < 2 or not all(words_of(row) for row in rows):
            yield "A table needs a first row of names and at least one row under it."
    if box.kind in (TEXT, HEADING, LIST, TABLE) and any(
        each.name in ("table", CHART) for each in tag.every() if each is not tag
    ):
        yield "Put a table or a chart beside other words, not inside them."


def _same_boxes(after: Sequence[Box], before: Sequence[Box]) -> dict[int, Box]:
    def may_be(new: int, old: int) -> bool:
        return same_sort(after[new].kind, before[old].kind)

    places = {box.part_id: at for at, box in enumerate(before)}
    known: dict[int, int] = {}
    for at, box in enumerate(after):
        if box.part_id in places and may_be(at, places[box.part_id]):
            known[at] = places.pop(box.part_id)
    pairs = paired(
        [written(box.tag) for box in after],
        [written(box.tag) for box in before],
        known,
        may_be,
    )
    return {new: before[old] for new, old in pairs.items()}


def _renamed(tag: Tag, names: dict[str, str]) -> Tag:
    if tag.name == PLACE:
        return tag.with_attribute("name", names[tag.get("name")])
    inside = tuple(
        each if isinstance(each, str) else _renamed(each, names) for each in tag.inside
    )
    return replace(tag, inside=inside)


def without_ids(tag: Tag) -> Tag:
    """Give an element with no id on it or in it."""
    inside = tuple(
        each if isinstance(each, str) else without_ids(each) for each in tag.inside
    )
    return replace(tag.with_attribute("id", ""), inside=inside)


def _filled(tag: Tag, boxes: dict[str, Tag]) -> Tag:
    inside: list[Tag | str] = []
    for each in tag.inside:
        if isinstance(each, str):
            inside.append(each)
        elif each.name != PLACE:
            inside.append(_filled(each, boxes))
        elif each.get("name") in boxes:
            inside.append(boxes[each.get("name")])
    return replace(tag, inside=tuple(inside))


def _wrong_styles(section: Tag) -> Iterator[str]:
    for each in section.every():
        if style := each.get("style"):
            if "/*" in style:
                # Quotes round it would hide an address from the check, and
                # not from a browser.
                yield "Leave comments out of a style attribute."
            yield from wrong_in_css(style)
