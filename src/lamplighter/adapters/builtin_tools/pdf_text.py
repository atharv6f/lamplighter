"""The text of a PDF, read by a program of its own that can be stopped."""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.own_process import run_own
from lamplighter.ports import Failure

PROGRAM = Path(__file__).with_name("pdf_program.py")


@dataclass(frozen=True, slots=True)
class PdfText:
    """A PDF's title, or an empty text, its pages' text, and whether that was cut."""

    title: str
    text: str
    cut: bool


async def pdf_text(
    body: bytes, most: int, seconds: float, wall: tuple[str, ...]
) -> PdfText | Failure:
    """Give at most `most` characters of the PDF's text, each page under its number.

    A PDF that takes longer than `seconds`, is broken, or needs a password
    is a failure. The text is empty when the pages are only pictures. `wall`
    goes before the command, and holds in a PDF made to take the program over.
    """
    # -I keeps Python from reading settings or modules out of the folder the
    # agent was started in.
    ended = await run_own(
        [*wall, sys.executable, "-I", str(PROGRAM), str(most)],
        {},
        seconds,
        "Reading the PDF",
        source="pdf_text",
        stdin=body,
    )
    if isinstance(ended, Failure):
        return ended
    if ended.code != 0:
        return Failure(
            kind="invalid_input",
            effect="none",
            message="The PDF could not be read. It may be broken, or need a password.",
            source="pdf_text",
        )
    told = json.loads(ended.out)
    return PdfText(" ".join(told["title"].split()), told["text"], told["cut"])
