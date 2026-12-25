"""A PDF reader that knows only the plain PDFs made up for the tests."""

import re

from lamplighter.adapters.fake_images import white_png
from lamplighter.ports import (
    MOST_DRAWN_PAGES,
    MOST_PDF_BYTES,
    DrawnPage,
    Failure,
    FailureKind,
    PdfPages,
    PreparedImage,
)

_PAGE = re.compile(rb"\nstream\n(.*?)\nendstream", re.DOTALL)
_WORDS = re.compile(rb"\((.*?)\) Tj")
_SOURCE = "fake_pdf_reader"


class FakePdfReader:
    """Reads the text a page writes in one plain command. Satisfies PdfReader.

    A page is the drawing between `stream` and `endstream`, not packed. Its
    picture is white, whatever the page holds.
    """

    async def read(self, data: bytes) -> PdfPages | Failure:
        """Find each page's words, and draw the pages that have only a drawing."""
        pages = _pages(data)
        if isinstance(pages, Failure):
            return pages
        texts = tuple(
            "\n".join(words.decode("ascii") for words in _WORDS.findall(page))
            for page in pages
        )
        # `re` draws a rectangle.
        scans = [at for at, page in enumerate(pages, 1) if b" re " in page]
        return PdfPages(texts, tuple(_drawn(at) for at in scans[:MOST_DRAWN_PAGES]))

    async def draw(self, data: bytes, page: int) -> DrawnPage | Failure:
        """Give a white picture for a page the PDF has."""
        pages = _pages(data)
        if isinstance(pages, Failure):
            return pages
        if not 1 <= page <= len(pages):
            return _failure("invalid_input", "This PDF has no such page.")
        return _drawn(page)


def _pages(data: bytes) -> list[bytes] | Failure:
    if len(data) > MOST_PDF_BYTES:
        return _failure("too_large", "This PDF is over 50 MB.")
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data:
        return _failure("invalid_input", "This PDF is damaged and can't be opened.")
    return _PAGE.findall(data)


def _drawn(number: int) -> DrawnPage:
    small, large = ((644, 836), (1652, 2128))
    return DrawnPage(number, _white(*small), _white(*large))


def _white(width: int, height: int) -> PreparedImage:
    return PreparedImage(white_png(width, height), "image/png", width, height, True)


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
