"""HTML read into a small tree, as forgiving of a broken page as a browser is.

Python's parser gives the tags as they stand. This file adds what a reader
of the page needs beside them: which element holds which, and which parts
are never shown.
"""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

# What is inside these is never text a reader sees, or is only a control.
_NEVER_SHOWN = frozenset(
    {
        "script", "style", "noscript", "template", "svg", "iframe", "object",
        "canvas", "audio", "video", "select", "textarea", "datalist", "dialog",
    }
)  # fmt: skip
_NO_END = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "source", "track", "wbr",
    }
)  # fmt: skip
# The elements a start tag closes when their own end tag was left out, as
# HTML lets a page do.
_CLOSES = {
    "li": ("li",),
    "dt": ("dt", "dd"),
    "dd": ("dt", "dd"),
    "tr": ("tr", "td", "th"),
    "td": ("td", "th"),
    "th": ("td", "th"),
    **dict.fromkeys(
        (
            "address", "article", "aside", "blockquote", "div", "dl", "fieldset",
            "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
            "header", "hr", "main", "nav", "ol", "p", "pre", "section", "table",
            "ul",
        ),
        ("p",),
    ),
}  # fmt: skip
# An open element beyond these is another list's or table's, and stays open.
_WALLS = frozenset({"ul", "ol", "dl", "table", "body", "html"})
# Deeper than any page a person wrote. A hostile page nested deeper is read
# as if its deeper elements were side by side, so no walk of the tree can
# run out of stack.
MOST_DEPTH = 200


@dataclass(slots=True)
class Element:
    """One element: its tag, its attributes, and what it holds in order."""

    tag: str
    attrs: dict[str, str]
    children: "list[Element | str]" = field(default_factory=list["Element | str"])

    def elements(self) -> "Iterator[Element]":
        """Give this element and every one inside it, in the page's order."""
        waiting: list[Element] = [self]
        while waiting:
            each = waiting.pop()
            yield each
            inside = [child for child in each.children if isinstance(child, Element)]
            waiting.extend(reversed(inside))


def read_html(html: str) -> Element:
    """Give the page as one element that holds everything shown on it.

    It takes time in line with the page's length, which on a large page is
    seconds, so it runs in a worker thread.
    """
    reader = _Reader()
    reader.feed(html)
    reader.close()
    return reader.root


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Element("html", {})
        self._open = [self.root]
        # How many elements of each tag are open, so an end tag with no start
        # costs no walk up the page.
        self._count: Counter[str] = Counter()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._close_before(tag)
        made = Element(tag, {name: value or "" for name, value in attrs})
        hidden = tag in _NEVER_SHOWN or _is_hidden(made)
        if not hidden:
            self._open[-1].children.append(made)
        # A hidden element is opened like any other, and its parent does not
        # hold it. So what is inside goes with it, and the parent's end ends
        # it when its own end tag is missing. Its room is its own, or a page
        # nested to the limit would show what it hides.
        most = MOST_DEPTH * 2 if hidden else MOST_DEPTH
        if tag not in _NO_END and len(self._open) < most:
            self._open.append(made)
            self._count[tag] += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # In HTML the slash means nothing: "<div/>" starts a div.
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if not self._count[tag]:
            return
        for place in range(len(self._open) - 1, 0, -1):
            if self._open[place].tag == tag:
                self._close_from(place)
                return

    def handle_data(self, data: str) -> None:
        self._open[-1].children.append(data)

    def _close_before(self, tag: str) -> None:
        closing = _CLOSES.get(tag, ())
        if not any(self._count[held] for held in closing):
            return
        for place in range(len(self._open) - 1, 0, -1):
            held = self._open[place].tag
            if held in closing:
                self._close_from(place)
            elif held in _WALLS:
                return

    def _close_from(self, place: int) -> None:
        self._count.subtract(each.tag for each in self._open[place:])
        del self._open[place:]


def _is_hidden(made: Element) -> bool:
    # Text a person cannot see is often a menu not opened yet, and is where
    # a page's author would put words meant for an agent alone. Some pages
    # hide their body until a script has run, so the body always counts as
    # shown. An image hidden from screen readers may still hold a formula.
    if made.tag in ("html", "body"):
        return False
    style = made.attrs.get("style", "").replace(" ", "").lower()
    return (
        "hidden" in made.attrs
        or "display:none" in style
        or "visibility:hidden" in style
        or (made.tag != "img" and made.attrs.get("aria-hidden") == "true")
    )
