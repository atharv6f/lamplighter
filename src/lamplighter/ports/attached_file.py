"""A file you added to a message: what was read of it, and what the message shows."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.blob_store import BlobHandle
from lamplighter.ports.failure import Failure
from lamplighter.ports.model import ImagePart

# The largest file taken, and the most text of one.
MOST_FILE_BYTES = 50_000_000
MOST_FILE_CHARS = 10_000_000
# The most files one message holds.
MOST_MESSAGE_FILES = 10
# The longest name a Mac gives a file.
MOST_FILE_NAME = 255


@dataclass(frozen=True, slots=True)
class PagePicture:
    """One page of a PDF as an image. `page` counts from 1."""

    page: int
    image: ImagePart


@dataclass(frozen=True, slots=True)
class PageStart:
    """Where a page's text starts in the text of the whole file, in characters."""

    page: int
    offset: int


@dataclass(frozen=True, slots=True)
class AttachedFile:
    """A file as it was read once, when it was added.

    `original` is the file as it came, and `text` all the text in it, of
    `characters`. A `workbook` is an Excel file, and a `word` a Word file. The
    rest is for a PDF only: how many `pages` it has, where some of them start
    in the text, evenly spread over a long one, and `pictures` of those that
    show something but hold next to no text.
    """

    name: str
    kind: Literal["pdf", "text", "workbook", "word"]
    original: BlobHandle
    text: BlobHandle
    characters: int
    pages: int | None = None
    starts: tuple[PageStart, ...] = ()
    pictures: tuple[PagePicture, ...] = ()


@dataclass(frozen=True, slots=True)
class SentFile:
    """A file in a message, and how much of it the message itself shows.

    `shown` is the start of its text, and `pictured` how many of its
    `pictures` are shown, from the first. They are saved with the message, so
    it reads the same in every later request.
    """

    file: AttachedFile
    shown: str
    pictured: int = 0


# Gives one page of a PDF you added as an image, once the image is kept.
type KeepPage = Callable[[AttachedFile, int], Awaitable[ImagePart | Failure]]
