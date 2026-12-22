"""HTML turned into Markdown: the words of the page, without its menus and controls."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from lamplighter.adapters.builtin_tools.html_tree import Element, read_html

_HEADINGS = {f"h{level}": "#" * level for level in range(1, 7)}
# These start and end a line of their own. Any other element is part of the
# line it stands in.
_BLOCKS = frozenset(
    {
        "address", "article", "aside", "body", "caption", "center", "dd",
        "details", "div", "dl", "dt", "fieldset", "figcaption", "figure",
        "footer", "form", "header", "hr", "legend", "main", "nav", "p",
        "section", "summary", "tbody", "td", "tfoot", "th", "thead", "tr",
    }
)  # fmt: skip
_APART = _BLOCKS | _HEADINGS.keys() | {"br", "li", "ol", "pre", "table", "ul"}
_CODE = frozenset({"code", "kbd", "samp", "tt"})
# A site's own menus, the same on each of its pages.
_MENUS = frozenset({"nav", "footer"})
_MENU_ROLES = frozenset({"navigation", "contentinfo", "search", "menu", "menubar"})
# The title has a line of its own, and a button's words are the page's own
# controls, such as "Copy".
_LEFT_OUT = frozenset({"title", "button"})
# The mark a heading carries as a link to itself.
_ANCHOR_MARKS = frozenset({"#", "¶", "§", "🔗"})
# A main part shorter than this is a page that names the wrong part, or
# that a script would have filled in.
_LEAST_MAIN_CHARS = 200
_MOST_LINK_CHARS = 1_000
# How many lists or quotes inside one another set their lines further in. Each
# level adds to every line in it, so with no limit a small hostile page could
# be written out as hundreds of megabytes.
_MOST_LEVELS = 6
_SPACES = re.compile(r"[ \t\r\n\f\v\xa0]+")


@dataclass(frozen=True, slots=True)
class PageWords:
    """A page's title and its words as Markdown, each empty when it has none.

    `other_copy` is the address where the page says its site keeps the same
    page written as Markdown, or None.
    """

    title: str
    markdown: str
    other_copy: str | None = None


def page_words(html: str, url: str) -> PageWords:
    """Give the title and the words of the page at `url`.

    The page's main part is used when it names one, and menus and footers
    are left out. A page that is almost nothing else is given whole. A link
    is `[text](address)`, and an address on the same site is given from the
    site's root, as `/about`. It can take seconds on a large hostile page,
    so it runs in a worker thread.
    """
    root = read_html(html)
    titles = (_plain(each) for each in root.elements() if each.tag == "title")
    title = next(titles, "")
    for part, menus in ((_main_part(root), False), (root, False), (root, True)):
        words = "" if part is None else _Writer(url, menus).markdown(part)
        if len(words) >= _LEAST_MAIN_CHARS:
            break
    return PageWords(title, words, _other_copy(root, url))


def _other_copy(root: Element, url: str) -> str | None:
    for each in root.elements():
        if each.tag == "link" and each.attrs.get("type", "").lower() == "text/markdown":
            try:
                return urljoin(url, each.attrs.get("href", ""))
            except ValueError:
                return None
    return None


def _main_part(root: Element) -> Element | None:
    found = list(root.elements())
    for named in (
        [each for each in found if each.tag == "main" or _role(each) == "main"],
        [each for each in found if each.tag == "article"],
    ):
        # Several articles are a list of posts, and no one of them is the page.
        if len(named) == 1:
            return named[0]
    return None


def _role(element: Element) -> str:
    return element.attrs.get("role", "").lower()


class _Writer:
    """Writes one part of a page as Markdown blocks, with a blank line between."""

    def __init__(self, url: str, menus: bool) -> None:
        """Read each link beside `url`, and keep the menus only when told to."""
        self._url = url
        self._menus = menus
        self._level = 0
        self._own: dict[str, Callable[[Element], list[str]]] = {
            **dict.fromkeys(_HEADINGS, self._heading),
            "ul": self._list,
            "ol": self._list,
            "pre": _code_block,
            "blockquote": self._quote,
            "table": self._table,
        }

    def markdown(self, part: Element) -> str:
        """Give the part's blocks as one text."""
        return "\n\n".join(self._blocks(part))

    def _blocks(self, element: Element) -> list[str]:
        """Give the blocks inside an element, loose words between two as one more."""
        blocks: list[str] = []
        line: list[str] = []
        self._walk(element, blocks, line)
        _end_line(blocks, line)
        return blocks

    def _walk(self, element: Element, blocks: list[str], line: list[str]) -> None:
        for child in element.children:
            if isinstance(child, str):
                line.append(_SPACES.sub(" ", child))
            elif child.tag in _LEFT_OUT or self._is_menu(child):
                continue
            elif child.tag in self._own:
                _end_line(blocks, line)
                blocks.extend(self._own[child.tag](child))
            elif child.tag in _BLOCKS:
                _end_line(blocks, line)
                blocks.extend(self._blocks(child))
            else:
                words = self._words(child)
                if words is None:
                    self._walk(child, blocks, line)
                else:
                    line.append(words)

    def _is_menu(self, element: Element) -> bool:
        named = element.tag in _MENUS or _role(element) in _MENU_ROLES
        return named and not self._menus

    def _words(self, element: Element) -> str | None:
        """Give an element that reads as words in a line, or None for any other."""
        tag = element.tag
        if tag == "br":
            return "\n"
        if tag == "a":
            return self._link(element)
        if tag in _CODE:
            text = _plain(element)
            return f"`{text}`" if text else ""
        if tag == "img":
            return _SPACES.sub(" ", element.attrs.get("alt", ""))
        if tag == "math":
            return _formula(element)
        if tag == "sup":
            text = _plain(element)
            # 10 to the 6th must not read as 106.
            return f"^{text}" if text.lstrip("-+\N{MINUS SIGN}").isdigit() else text
        return None

    def _link(self, element: Element) -> str:
        words = "".join(_pieces(element))
        text = " ".join(words.split())
        address = self._address(element.attrs.get("href", ""))
        if address is None:
            return "" if text in _ANCHOR_MARKS else words
        if not text:
            return ""
        # A space at an end stands between the link and the words beside it.
        before, after = words[0].isspace() * " ", words[-1].isspace() * " "
        return f"{before}[{text}]({address}){after}"

    def _address(self, href: str) -> str | None:
        """Give where a link leads, or None when it leads nowhere worth reading."""
        href = href.strip()
        if not href or href.startswith("#"):
            return None
        try:
            whole = urljoin(self._url, href)
            there, here = urlsplit(whole), urlsplit(self._url)
        except ValueError:
            return None
        if there.scheme not in ("http", "https", "mailto") or " " in whole:
            return None
        if len(whole) > _MOST_LINK_CHARS:
            return None
        whole = whole.partition("#")[0]
        if (there.scheme, there.netloc) == (here.scheme, here.netloc):
            return whole[len(f"{there.scheme}://{there.netloc}") :] or "/"
        return whole

    def _set_in(self, element: Element) -> list[str]:
        """Give the blocks of an element whose lines are set further in."""
        self._level += 1
        blocks = self._blocks(element)
        self._level -= 1
        return blocks

    def _heading(self, element: Element) -> list[str]:
        # A button that is a heading's only words is a part that opens.
        text = _cell(self._blocks(element)) or _plain(element)
        return [f"{_HEADINGS[element.tag]} {text}"] if text else []

    def _quote(self, element: Element) -> list[str]:
        blocks = self._set_in(element)
        if self._level >= _MOST_LEVELS or not blocks:
            return blocks
        lines = "\n\n".join(blocks).split("\n")
        return ["\n".join(f"> {line}".rstrip() for line in lines)]

    def _list(self, element: Element) -> list[str]:
        items: list[str] = []
        for child in element.children:
            if isinstance(child, str):
                # Words straight in a list are a slip a browser still shows.
                blocks = [" ".join(child.split())] if child.strip() else []
            else:
                blocks = self._set_in(child)
            if not blocks:
                continue
            mark = f"{len(items) + 1}. " if element.tag == "ol" else "- "
            inside = "\n".join(blocks).split("\n")
            indent = " " * len(mark) if self._level < _MOST_LEVELS else ""
            items.append(
                "\n".join([mark + inside[0], *(indent + x for x in inside[1:])])
            )
        return ["\n".join(items)] if items else []

    def _table(self, element: Element) -> list[str]:
        """Give a table's rows, or its cells one after another when it only lays out."""
        inside = list(element.elements())
        # Looked for first: writing the cells of a table in a table before
        # knowing it would write the innermost one twice for each level.
        if sum(each.tag == "table" for each in inside) > 1:
            return self._blocks(element)
        cells = [
            [
                self._blocks(cell)
                for cell in row.children
                if isinstance(cell, Element) and cell.tag in ("td", "th")
            ]
            for row in inside
            if row.tag == "tr"
        ]
        if any(len(cell) > 1 for row in cells for cell in row):
            return self._blocks(element)
        lines = [
            "| " + " | ".join(_cell(cell).replace("|", "\\|") for cell in row) + " |"
            for row in cells
            if any(row)
        ]
        return ["\n".join(lines)] if lines else []


def _end_line(blocks: list[str], line: list[str]) -> None:
    """Make a block of the words gathered so far, if there are any."""
    text = "\n".join(
        " ".join(part.split()) for part in "".join(line).strip().split("\n")
    ).strip()
    if text:
        blocks.append(text)
    line.clear()


def _cell(blocks: list[str]) -> str:
    return " ".join(blocks).replace("\n", " ")


def _code_block(element: Element) -> list[str]:
    text = _as_typed(element).strip("\n").rstrip()
    if not text:
        return []
    # A longer fence, so a fence inside the code does not end it.
    fence = "````" if "```" in text else "```"
    return [f"{fence}\n{text}\n{fence}"]


def _as_typed(element: Element) -> str:
    # In code the spaces and the line ends are the page's own.
    pieces: list[str] = []
    for child in element.children:
        if isinstance(child, str):
            pieces.append(child)
        else:
            pieces.append("\n" if child.tag == "br" else _as_typed(child))
    return "".join(pieces)


def _formula(element: Element) -> str:
    # A formula drawn as a tree of signs also carries its source, which is
    # the one form that reads right as a line of text.
    source = element.attrs.get("alttext", "")
    for each in element.elements():
        if each.tag == "annotation" and "tex" in each.attrs.get("encoding", ""):
            source = source or _plain(each)
    return f" ${' '.join(source.split())}$ " if source else _plain(element)


def _plain(element: Element) -> str:
    """Give an element's words as one line, with nothing marked."""
    return " ".join("".join(_pieces(element)).split())


def _pieces(element: Element) -> list[str]:
    """Give the words inside in order, those of two blocks kept apart by a space."""
    pieces: list[str] = []
    for child in element.children:
        if isinstance(child, str):
            pieces.append(child)
        elif child.tag == "img":
            pieces.append(child.attrs.get("alt", ""))
        elif child.tag in _APART:
            pieces.extend((" ", *_pieces(child), " "))
        else:
            pieces.extend(_pieces(child))
    return pieces
