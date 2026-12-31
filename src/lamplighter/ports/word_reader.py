"""The port for the Word reader: the text of a Word file, as parts of a document."""

from dataclasses import dataclass
from typing import Literal, Protocol, get_args

from lamplighter.ports.artifact_form import PartDraft
from lamplighter.ports.failure import Failure

# The largest file taken, the same as for any other file.
MOST_WORD_BYTES = 50_000_000
# The most characters taken from one file, about 700 full pages. The addresses of
# links count too, and each place of a table and change of marks as a few.
MOST_WORD_CHARS = 2_000_000

# A Word file made here has a bookmark on the words of each part, whose name is
# this and the id of the part without its `p-`. Word shows no bookmark whose name
# starts with a low line.
PART_BOOKMARK = "_ll_"

# What a Word file can hold that is no text of it. Each is named when the file
# has it.
type NotText = Literal[
    "charts",
    "comments",
    "deleted words",
    "files inside it",
    "footnotes",
    "formulas",
    "headers and footers",
    "hidden words",
    "lists that start again right under another",
    "numbers of clauses",
    "numbers of headings",
    "pictures",
    "symbols",
    "tables in tables",
    "tables of contents",
    "text boxes",
    "words in an unusual place",
]
NOT_TEXT: tuple[NotText, ...] = get_args(NotText.__value__)


@dataclass(frozen=True, slots=True)
class ReadWordFile:
    """The text of a Word file in reading order, and what it holds beside that.

    `parts` are of the kinds a document has: headings, paragraphs, items of
    lists, tables, notes, quotes, code and lines across the page. A kind of
    text that a document doesn't have is a paragraph.

    `part_ids` has for each of them the id in the bookmark that a file made here
    has there, or None. Anyone can write such a bookmark, so it is a help to tell
    parts apart and no proof of anything.
    """

    parts: tuple[PartDraft, ...]
    part_ids: tuple[str | None, ...]
    left_out: tuple[NotText, ...] = ()


class WordReader(Protocol):
    """Reads a Word file from anywhere, without trusting anything in it.

    Callers can rely on this:

    - `read` gives every word of the file's own text, or a Failure. What it
      leaves out is named in `left_out`, and never left out in silence. A
      change somebody suggested counts as made.
    - It runs no macro, opens no link and changes nothing. The same bytes give
      the same result each time, so a call may be made again after a kill.
    - A link leads to a web page or a mail address of up to 2,000 characters.
      Any other keeps its words and leads nowhere.
    - A Failure is `too_large` for more than 50,000,000 bytes or 2,000,000
      characters, `denied` for a file with a password, `invalid_input` for
      bytes that are no `.docx`, `.docm` or `.dotx` file, a damaged one, or
      one that takes too long, and `unavailable` when the reader itself could
      not run. Only the last is worth trying again.
    - An expected failure is never raised, and a cancelled call leaves nothing
      running.
    """

    async def read(self, data: bytes) -> ReadWordFile | Failure:
        """Give the parts of the text."""
        ...
