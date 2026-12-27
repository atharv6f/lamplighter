"""A slide taken apart into its frame and its boxes, and put together again.

A box is what you press or comment on: a heading, a text, a list, a table or
a chart. The frame is everything round them, such as the grid and the color
blocks, with an empty place where each box goes. So a box can change alone,
and the other boxes stay letter for letter as they were.
"""

import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from itertools import count

from lamplighter.adapters.slides.slide_chart import chart_of
from lamplighter.adapters.slides.slide_css import clean_css, wrong_in_css
from lamplighter.adapters.slides.slide_tags import (
    CHART,
    NOTES,
    PLACE,
    Tag,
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
    inside = tuple(_framed(each, found) for each in section.inside)
    frame = replace(
        section.with_attribute("id", ""),
        inside=tuple(each for each in inside if each is not None),
    )
    wrong = [*_wrong_styles(section)]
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
    boxes = tuple(
        replace(box, place=same[i].place, part_id=same[i].part_id)
        if i in same
        else replace(box, place=next(free), part_id="")
        for i, box in enumerate(after.boxes)
    )
    names = {old.place: new.place for old, new in zip(after.boxes, boxes, strict=True)}
    return replace(after, frame=_renamed(after.frame, names), boxes=boxes)


def box_of(tag: Tag, place: str, part_id: str) -> Box:
    """Give a saved box. Its element says what kind of box it is."""
    return Box(place, _KIND_OF.get(tag.name, TEXT), tag, part_id)


def same_sort(one: str, other: str) -> bool:
    """Say whether a box of one kind can become the other: all but these are words."""
    return one == other or not {one, other} & {TABLE, CHART_BOX}


def put_together(slide: Slide, with_ids: bool) -> Tag:
    """Give the slide as one element again, as the model writes it.

    A box whose place is gone from the frame comes at the end, so it is
    never lost without a word.
    """
    boxes = {
        box.place: box.tag.with_attribute("id", box.part_id if with_ids else "")
        for box in slide.boxes
    }
    placed = {each.get("name") for each in slide.frame.every() if each.name == PLACE}
    whole = _filled(slide.frame, boxes)
    loose = tuple(tag for place, tag in boxes.items() if place not in placed)
    notes = (Tag(NOTES, (), (slide.notes,)),) if slide.notes else ()
    return replace(whole, inside=(*whole.inside, *loose, *notes))


def one_line(text: str) -> str:
    """Give a text as one short line without characters no one can see."""
    shown = (c for c in text if unicodedata.category(c)[0] != "C")
    return "".join(shown)[:_NAME_CHARS].strip()


def _framed(each: Tag | str, found: _Found) -> Tag | str | None:
    # What stays in the frame at this spot: the element, a place, or nothing.
    if isinstance(each, str):
        # Words straight in the frame get an element, so they are a box too.
        return _framed(Tag("span", (), (each,)), found) if each.strip() else None
    if each.name == NOTES:
        found.notes.append(words_of(each))
        return None
    if each.name == "br":
        return None
    kind = _kind(each)
    if kind is None:
        inside = (_framed(one, found) for one in each.inside)
        return replace(
            each.with_attribute("id", ""),
            inside=tuple(one for one in inside if one is not None),
        )
    place = f"b{len(found.boxes) + 1}"
    found.boxes.append(Box(place, kind, _without_ids(each), each.get("id")))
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
    has_words = any(isinstance(each, str) and each.strip() for each in tag.inside)
    return TEXT if has_words else None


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
    # By the ids first, then by the words, then by the order between them.
    known = {box.part_id: box for box in before if box.part_id}
    same: dict[int, Box] = {}
    for i, box in enumerate(after):
        if old := known.pop(box.part_id, None):
            same[i] = old
    left_after = [i for i in range(len(after)) if i not in same]
    left_before = list(known.values())
    steps = SequenceMatcher(
        None,
        [written(after[i].tag) for i in left_after],
        [written(box.tag) for box in left_before],
        autojunk=False,
    ).get_opcodes()
    for _, a_from, a_to, b_from, b_to in steps:
        for i, old in zip(
            left_after[a_from:a_to], left_before[b_from:b_to], strict=False
        ):
            if same_sort(after[i].kind, old.kind):
                same[i] = old
    return same


def _renamed(tag: Tag, names: dict[str, str]) -> Tag:
    if tag.name == PLACE:
        return tag.with_attribute("name", names[tag.get("name")])
    inside = tuple(
        each if isinstance(each, str) else _renamed(each, names) for each in tag.inside
    )
    return replace(tag, inside=inside)


def _without_ids(tag: Tag) -> Tag:
    inside = tuple(
        each if isinstance(each, str) else _without_ids(each) for each in tag.inside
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
            yield from wrong_in_css(clean_css(style))
