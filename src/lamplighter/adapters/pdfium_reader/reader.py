"""Runs the PDF program for each PDF, and checks what it gives back."""

import asyncio
import json
import signal
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    parse_object,
    text_in,
    whole_in,
)
from lamplighter.ports import (
    IMAGE_SQUARE,
    MOST_DRAWN_PAGES,
    MOST_IMAGE_SIDE,
    MOST_IMAGE_SQUARES,
    MOST_PAGE_SQUARES,
    MOST_PDF_BYTES,
    MOST_PDF_CHARS,
    MOST_PREPARED_BYTES,
    DrawnPage,
    Failure,
    FailureKind,
    PdfPages,
    PreparedImage,
    image_squares,
)

CHILD = Path(__file__).with_name("child.py")

# 1,500 full pages took 1.5 seconds to read, and ten scans about 4 to draw. The
# program ends itself after the first, whatever PDFium is doing. The second is
# for a program that never got that far.
_PDF_SECONDS = 60
_PROGRAM_SECONDS = 70
# Each can hold a large file and a page's picture at once.
_AT_A_TIME = 2
# How PDFium ends the program when a PDF breaks it, as it will each time.
# Any other signal came from outside, such as a Mac short of memory.
_CRASHES = {signal.SIGSEGV, signal.SIGBUS, signal.SIGABRT, signal.SIGILL, signal.SIGFPE}
_REASON_CHARACTERS = 200
# A character takes at most twelve bytes in the program's JSON.
_MOST_OUT = 12 * MOST_PDF_CHARS + 2 * MOST_DRAWN_PAGES * MOST_PREPARED_BYTES
_SOURCE = "pdfium_reader"

_MESSAGES: dict[str, tuple[FailureKind, str]] = {
    "too_many_bytes": ("too_large", "This PDF is over 50 MB."),
    "too_much_text": ("too_large", "This PDF holds too much text to open."),
    "locked": ("denied", "This PDF needs a password."),
    "not_a_pdf": ("invalid_input", "This PDF is damaged and can't be opened."),
    "damaged": ("invalid_input", "This PDF is damaged and can't be opened."),
    "no_such_page": ("invalid_input", "This PDF has no such page."),
    "too_slow": ("invalid_input", "This PDF took too long to open."),
}


class PdfiumReader:
    """Reads each PDF in a program of its own. Satisfies PdfReader.

    `wall` is the words that go before the program's command to run it where
    it reaches no network and writes no file. The program gets nothing of this
    process's environment, so there is no key in it to take.
    """

    def __init__(self, wall: Sequence[str]) -> None:
        """Take the wall's words. An empty wall is for tests off a Mac."""
        limits = {
            "seconds": _PDF_SECONDS,
            "chars": MOST_PDF_CHARS,
            "drawn": MOST_DRAWN_PAGES,
            "side": MOST_IMAGE_SIDE,
            "squares": MOST_IMAGE_SQUARES,
            "page_squares": MOST_PAGE_SQUARES,
            "square": IMAGE_SQUARE,
        }
        # `-I` keeps the program from importing anything from the folder it is
        # started in or from the owner's own packages.
        self._argv = [*wall, sys.executable, "-I", str(CHILD), json.dumps(limits)]
        self._turns = asyncio.Semaphore(_AT_A_TIME)

    async def read(self, data: bytes) -> PdfPages | Failure:
        """Run the program on the whole PDF, and give what it found."""
        return await self._run(data, ())

    async def draw(self, data: bytes, page: int) -> DrawnPage | Failure:
        """Run the program for one page, and give its picture."""
        found = await self._run(data, (str(page),))
        if isinstance(found, Failure):
            return found
        if [drawn.number for drawn in found.drawn] != [page]:
            return _broken("not the page asked for")
        return found.drawn[0]

    async def _run(self, data: bytes, page: Sequence[str]) -> PdfPages | Failure:
        if len(data) > MOST_PDF_BYTES:
            return _refused("too_many_bytes")
        async with self._turns:
            ended = await run_own(
                [*self._argv, *page],
                {},
                _PROGRAM_SECONDS,
                "The PDF program",
                source=_SOURCE,
                stdin=data,
                # The wall may close the folder the service itself stands in.
                cwd="/",
                most_out=_MOST_OUT,
            )
        return ended if isinstance(ended, Failure) else _read(ended)


def _read(ended: ProcessEnd) -> PdfPages | Failure:
    """Give the pages or the problem in what the program wrote."""
    if ended.code == -signal.SIGALRM:
        return _refused("too_slow")
    if -ended.code in _CRASHES:
        return _refused("damaged")
    if ended.code != 0:
        return _broken(ended.error_line())
    line, _, pictures = ended.out.partition(b"\n")
    try:
        header = parse_object(line.decode("utf-8", "replace"))
        if "problem" in header:
            return _refused(text_in(header, "problem"))
        return PdfPages(_texts(header), _drawn(header, pictures))
    # The program opened bytes from outside, so what it says is not taken on
    # trust. `Unreadable` is a ValueError, and JSON made to nest without end
    # ends the parser with the last.
    except (ValueError, KeyError, RecursionError) as problem:
        return _broken(str(problem))


def _texts(header: dict[str, Any]) -> tuple[str, ...]:
    texts = list_or_empty(header.get("texts"))
    if not all(isinstance(text, str) for text in texts):
        raise Unreadable("a page's text that is no text")
    if any("\f" in text or "\0" in text for text in texts):
        raise Unreadable("a page's text that holds a form feed or a zero byte")
    if sum(len(text) for text in texts) > MOST_PDF_CHARS:
        raise Unreadable("more text than was asked for")
    for text in texts:
        # Raises for half a character, which no log can hold.
        text.encode()
    return tuple(texts)


def _drawn(header: dict[str, Any], pictures: bytes) -> tuple[DrawnPage, ...]:
    pages: list[DrawnPage] = []
    for told in map(as_object, list_or_empty(header.get("pictures"))):
        small, large = map(as_object, list_or_empty(told.get("sizes")))
        size = whole_in(small, "bytes")
        both = size + whole_in(large, "bytes")
        image = _checked(small, pictures[:size], MOST_PAGE_SQUARES)
        full = _checked(large, pictures[size:both], MOST_IMAGE_SQUARES)
        pictures = pictures[both:]
        pages.append(DrawnPage(whole_in(told, "page"), image, full))
    if len(pages) > MOST_DRAWN_PAGES:
        raise Unreadable(f"{len(pages)} pictures")
    return tuple(pages)


def _checked(told: dict[str, Any], image: bytes, squares: int) -> PreparedImage:
    """Give the picture once it holds to the port's sizes."""
    width, height = whole_in(told, "width"), whole_in(told, "height")
    sides_fit = all(IMAGE_SQUARE <= side <= MOST_IMAGE_SIDE for side in (width, height))
    if not sides_fit or image_squares(width, height) > squares:
        raise Unreadable(f"a picture of {width} by {height} pixels")
    if len(image) > MOST_PREPARED_BYTES:
        raise Unreadable(f"a picture of {len(image)} bytes")
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return PreparedImage(image, "image/png", width, height, shrunk=True)
    if image.startswith(b"\xff\xd8\xff"):
        return PreparedImage(image, "image/jpeg", width, height, shrunk=True)
    raise Unreadable("bytes that are neither a PNG nor a JPEG")


def _refused(problem: str) -> Failure:
    kind, message = _MESSAGES[problem]
    return Failure(kind, "none", message, _SOURCE, detail={"problem": problem})


def _broken(reason: str) -> Failure:
    return Failure(
        "unavailable",
        "none",
        "The PDF couldn't be opened, because the PDF program failed.",
        _SOURCE,
        detail={"problem": "program_failed", "reason": reason[:_REASON_CHARACTERS]},
    )
