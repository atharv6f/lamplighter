"""The port for the PDF reader: the text of each page, and pictures of pages."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.image_preparer import PreparedImage

# The largest file taken, the same as for an image.
MOST_PDF_BYTES = 50_000_000
# The most text taken from one PDF, about 3,000 full pages.
MOST_PDF_CHARS = 10_000_000
# The most pages drawn in one read, since each takes a tenth of a second.
MOST_DRAWN_PAGES = 10
# A page is drawn to cover at most this many squares of 28 pixels, which is what
# Claude takes for one (https://platform.claude.com/docs/en/build-with-claude/pdf-support,
# read on 25 December 2026). On an A4 page, print of 10 points is then about 15
# pixels high.
MOST_PAGE_SQUARES = 1568


@dataclass(frozen=True, slots=True)
class DrawnPage:
    """One page as a picture. `number` counts from 1.

    `image` is for a model to look at. `large` is the same page at the size of
    the largest image a model takes, to cut a closer look out of.
    """

    number: int
    image: PreparedImage
    large: PreparedImage


@dataclass(frozen=True, slots=True)
class PdfPages:
    """What a PDF holds: the text of every page in order, and some pages drawn.

    A page with no text it can give has "". `drawn` are the first of the
    pages that show something but hold next to no text, such as a scan.
    """

    texts: tuple[str, ...]
    drawn: tuple[DrawnPage, ...]


class PdfReader(Protocol):
    """Reads a PDF from anywhere, without trusting anything in it.

    Callers can rely on this:

    - `read` gives the text of every page, or a Failure. It never leaves a
      page out in silence: a page it finds no text on has "".
    - No text holds a form feed, a zero byte or half a character.
    - A page is drawn as a PNG or a JPEG within the sizes `ImagePreparer`
      promises, and `image` covers at most 1,568 squares of 28 pixels.
    - At most ten pages are drawn by one `read`, the first ones in the file.
    - The same bytes give the same result each time, so a call may be made
      again after a kill. It changes nothing.
    - A Failure is `too_large` for more than 50,000,000 bytes or 10,000,000
      characters of text, `denied` for a PDF that needs a password,
      `invalid_input` for bytes that are no PDF, a damaged one, one that takes
      too long, or a page it does not have, and `unavailable` when the reader
      itself could not run. Only the last is worth trying again.
    - An expected failure is never raised, and a cancelled call leaves nothing
      running.
    """

    async def read(self, data: bytes) -> PdfPages | Failure:
        """Give the text of every page, and pictures of the pages without any."""
        ...

    async def draw(self, data: bytes, page: int) -> DrawnPage | Failure:
        """Draw one page, whatever it holds. The first is 1."""
        ...
