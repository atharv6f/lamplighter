"""Says whether a piece of HTML can be put at the end of a page as it is."""

from html.parser import HTMLParser

# Each of these is whole without an end tag.
_ALONE = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    ]
)
# What a page has once. A text with one of these is a page of its own.
_OF_A_PAGE = frozenset({"html", "head", "title", "body"})
_MARK = "end-of-the-page"


def is_whole_piece(html: str) -> bool:
    """Say whether a text is elements alone, each of them closed.

    Words beside them may be meant for somebody else, and what is left open would
    take in all that comes after it.
    """
    reader = _Piece()
    reader.feed(html)
    reader.close()
    return reader.elements > 0 and not reader.open and not reader.wrong


def can_be_added_to(html: str) -> bool:
    """Say whether what comes after this page's text is seen as a part of it."""
    reader = _Seen()
    reader.feed(f"{html}<{_MARK}>")
    return reader.seen


class _Piece(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.open: list[str] = []
        self.elements = 0
        self.wrong = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements += 1
        self.wrong |= tag in _OF_A_PAGE
        if tag not in _ALONE:
            self.open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        # A browser reads <div/> as left open. In a drawing it is closed.
        if tag not in _ALONE and "svg" in self.open[:-1]:
            self.open.pop()

    def handle_endtag(self, tag: str) -> None:
        if self.open and self.open[-1] == tag:
            self.open.pop()
        else:
            self.wrong = True

    def handle_data(self, data: str) -> None:
        self.wrong |= not self.open and bool(data.strip())

    def handle_entityref(self, name: str) -> None:
        self.wrong |= not self.open

    def handle_comment(self, data: str) -> None:
        # One left open is told here as if it were closed.
        self.wrong = True

    def handle_decl(self, decl: str) -> None:
        self.wrong = True

    def unknown_decl(self, data: str) -> None:
        self.wrong = True

    def handle_pi(self, data: str) -> None:
        self.wrong = True


class _Seen(HTMLParser):
    seen = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.seen |= tag == _MARK
