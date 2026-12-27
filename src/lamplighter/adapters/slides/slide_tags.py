"""The small part of HTML a slide is written in, read into a tree and written back.

Only what is listed here is ever kept, and every text and attribute is
written back escaped. So a slide holds no script, no address and nothing a
file could not show, whatever the model or a website put in it.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from html import escape
from html.parser import HTMLParser

# Where a box goes in its slide's frame. It never comes from the model.
PLACE = "x-place"
CHART = "x-chart"
NOTES = "aside"
_WORDS = frozenset({"h1", "h2", "h3", "p", "b", "i", "span", "br"})
_LISTS = frozenset({"ul", "ol", "li"})
_TABLES = frozenset({"table", "thead", "tbody", "tr", "th", "td"})
ALLOWED = _WORDS | _LISTS | _TABLES | {"section", "div", CHART, NOTES}
# The same thing under another name. A model that writes one of these meant
# no harm, and writing a deck again for it would take minutes.
_SAME = {
    "strong": "b",
    "em": "i",
    **dict.fromkeys(("h4", "h5", "h6"), "h3"),
    **dict.fromkeys(("a", "code", "mark", "small", "sub", "sup", "u"), "span"),
    **dict.fromkeys(
        ("article", "figure", "footer", "header", "hr", "main", "nav"), "div"
    ),
    **dict.fromkeys(("blockquote", "figcaption"), "p"),
}
_ATTRIBUTES = frozenset({"class", "style", "id"})
_OWN_ATTRIBUTES = {
    CHART: frozenset({"type", "data"}),
    PLACE: frozenset({"name"}),
    "td": frozenset({"colspan", "rowspan"}),
    "th": frozenset({"colspan", "rowspan"}),
}
# What a start tag ends when the end tag before it was left out.
_ENDS = {
    "li": frozenset({"li"}),
    "tr": frozenset({"tr", "td", "th"}),
    "td": frozenset({"td", "th"}),
    "th": frozenset({"td", "th"}),
    **dict.fromkeys(
        ("h1", "h2", "h3", "p", "div", "ul", "ol", "table", CHART, NOTES),
        frozenset({"p"}),
    ),
}
# An element left open beyond one of these belongs to what is around it.
_HOLDERS = frozenset({"ul", "ol", "table", "section"})
_NO_WORDS = re.compile(r"\bp-[0-9a-f]{12}\b|```(html|css)?")
_SPANS = frozenset({"colspan", "rowspan"})
_MOST_SPAN = 50
# Deeper than any slide needs, and well under what a part may nest.
MOST_DEPTH = 24


@dataclass(frozen=True, slots=True)
class Tag:
    """One element: its name, its attributes in order, and what it holds."""

    name: str
    attributes: tuple[tuple[str, str], ...] = ()
    inside: "tuple[Tag | str, ...]" = ()

    def get(self, attribute: str) -> str:
        """Give an attribute's value, or an empty text."""
        return dict(self.attributes).get(attribute, "")

    def with_attribute(self, attribute: str, value: str) -> "Tag":
        """Give the element with this attribute set, or taken off when empty."""
        kept = tuple(pair for pair in self.attributes if pair[0] != attribute)
        return replace(self, attributes=(*kept, (attribute, value)) if value else kept)

    def every(self) -> "Iterator[Tag]":
        """Give this element and every one in it, in reading order."""
        yield self
        for each in self.inside:
            if isinstance(each, Tag):
                yield from each.every()


@dataclass(frozen=True, slots=True)
class SlidesText:
    """What was read: the styles joined, the elements beside them, and what's wrong.

    `wrong` is told to the model, so each line says what to do instead.
    """

    css: str
    tags: tuple[Tag, ...]
    wrong: tuple[str, ...]


def read_tags(text: str) -> SlidesText:
    """Read slides, or a piece of one, as the model wrote them."""
    return _read(text, ALLOWED)


def read_saved(text: str) -> Tag:
    """Read back one element this code wrote, which may hold places for boxes."""
    (tag,) = _read(text, ALLOWED | {PLACE}).tags
    return tag


def _read(text: str, allowed: frozenset[str]) -> SlidesText:
    reader = _Reader(allowed)
    reader.feed(text)
    reader.close()
    return reader.result()


def written(tag: Tag | str) -> str:
    """Write an element, or a text, as HTML."""
    if isinstance(tag, str):
        return escape(tag, quote=False)
    attributes = "".join(f' {name}="{escape(value)}"' for name, value in tag.attributes)
    if tag.name == "br":
        return "<br>"
    inside = "".join(written(each) for each in tag.inside)
    return f"<{tag.name}{attributes}>{inside}</{tag.name}>"


def words_of(tag: Tag | str) -> str:
    """Give the words an element shows, with a space between its blocks."""
    return " ".join("".join(_pieces(tag)).split())


def lines_of(tag: Tag) -> list[str]:
    """Give the words an element shows, each block and each line by itself."""
    lines = "".join(_pieces(tag, "\n")).split("\n")
    return [words for line in lines if (words := " ".join(line.split()))]


def _pieces(tag: Tag | str, between: str = " ") -> Iterator[str]:
    if isinstance(tag, str):
        # A line that ends in the text itself is only a space on the page.
        yield tag.replace("\n", " ")
        return
    inline = tag.name in {"b", "i", "span"}
    if not inline:
        yield between
    if tag.name == CHART:
        yield tag.get("data").replace(";", " ").replace(",", " ")
    for each in tag.inside:
        yield from _pieces(each, between)
    if not inline:
        yield between


@dataclass(slots=True)
class _Open:
    name: str
    attributes: tuple[tuple[str, str], ...]
    inside: list[Tag | str] = field(default_factory=list[Tag | str])

    def closed(self) -> Tag:
        return Tag(self.name, self.attributes, tuple(self.inside))


class _Reader(HTMLParser):
    # Python's parser gives the tags as they stand. This keeps the allowed
    # ones, in a tree, and notes the rest.

    def __init__(self, allowed: frozenset[str]) -> None:
        super().__init__(convert_charrefs=True)
        self._allowed = allowed
        self._open = [_Open("", ())]
        self._css: list[str] = []
        self._wrong: dict[str, None] = {}
        self._in_style = False
        # The refused element being skipped, and how many of its name are open.
        self._skipped = ""
        self._skipped_depth = 0

    def result(self) -> SlidesText:
        while len(self._open) > 1:
            self._close()
        tags = tuple(each for each in self._open[0].inside if isinstance(each, Tag))
        # `shown` puts a slide's id before it, and a model may fence its answer.
        outside = (each for each in self._open[0].inside if isinstance(each, str))
        if loose := _NO_WORDS.sub("", " ".join(outside)).strip():
            line = f'"{loose[:40]}" stands outside every element. Put it inside one.'
            self._wrong[line] = None
        return SlidesText("\n".join(self._css).strip(), tags, tuple(self._wrong))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = _SAME.get(tag, tag)
        if self._skipped:
            self._skipped_depth += name == self._skipped
            return
        if name == "style":
            self._in_style = True
            return
        if name not in self._allowed:
            self._refuse(name)
            return
        if len(self._open) > MOST_DEPTH:
            self._wrong["The boxes are nested too deep. Use fewer divs."] = None
            return
        self._end_what_is_over(name)
        opened = _Open(name, _kept(name, attrs))
        for key, value in opened.attributes:
            if key in _SPANS and not _is_span(value):
                line = f"Write {key} as a number from 1 to {_MOST_SPAN}."
                self._wrong[line] = None
        if tag in ("br", "hr"):
            self._open[-1].inside.append(opened.closed())
        else:
            self._open.append(opened)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # A browser takes `<div/>` as an open tag. A chart or a break holds
        # nothing, so there the short form means what it says.
        self.handle_starttag(tag, attrs)
        if tag == CHART and self._open[-1].name == CHART:
            self._close()

    def handle_endtag(self, tag: str) -> None:
        name = _SAME.get(tag, tag)
        if self._skipped:
            self._skipped_depth -= name == self._skipped
            if self._skipped_depth == 0:
                self._skipped = ""
            return
        if name == "style":
            self._in_style = False
            return
        if name in {each.name for each in self._open[1:]}:
            while self._open[-1].name != name:
                self._close()
            self._close()

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._css.append(data)
        elif not self._skipped:
            self._open[-1].inside.append(data)

    def _refuse(self, name: str) -> None:
        self._wrong[
            f"<{name}> can't be on a slide. Use only "
            + ", ".join(sorted(ALLOWED - {"section"}))
            + "."
        ] = None
        # An element that holds nothing has no end to wait for.
        if name not in {"img", "input", "link", "meta", "source", "wbr"}:
            self._skipped, self._skipped_depth = name, 1

    def _end_what_is_over(self, name: str) -> None:
        ends = _ENDS.get(name, frozenset[str]())
        for place in range(len(self._open) - 1, 0, -1):
            if self._open[place].name in _HOLDERS:
                return
            if self._open[place].name in ends:
                while len(self._open) > place:
                    self._close()

    def _close(self) -> None:
        tag = self._open.pop().closed()
        self._open[-1].inside.append(tag)


def _kept(
    name: str, attrs: list[tuple[str, str | None]]
) -> tuple[tuple[str, str], ...]:
    known = _ATTRIBUTES | _OWN_ATTRIBUTES.get(name, frozenset[str]())
    return tuple((key, value) for key, value in attrs if key in known and value)


def _is_span(value: str) -> bool:
    return value.isascii() and value.isdigit() and 1 <= int(value) <= _MOST_SPAN
