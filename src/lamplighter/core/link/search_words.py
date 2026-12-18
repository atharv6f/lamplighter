"""The words of a search, and the line of text a hit shows them in."""

from dataclasses import replace

from lamplighter.core.link.marked_text import marked
from lamplighter.ports import owner_records as records

# How much of a found text a hit shows, and how much of it comes before
# the first word, so the word is seen with what led up to it.
LINE_CHARS = 160
BEFORE_CHARS = 50


def words_of(typed: str) -> tuple[str, ...]:
    """Give the words to look for, folded to one case, each once, in order typed."""
    return tuple(dict.fromkeys(typed.casefold().split()))


def line_around(text: str, word: str, source: records.TextSource) -> records.MarkedText:
    """Give the part of `text` around the first place `word` is, marked cut if cut.

    `word` is folded. When folding changes the text's length, as it does
    for a letter such as "ß", the place is not known in the text as
    written, so the line starts at its beginning.
    """
    folded = text.casefold()
    found = folded.find(word) if len(folded) == len(text) else 0
    start = max(0, found - BEFORE_CHARS)
    line = text[start : start + LINE_CHARS]
    cut = start > 0 or start + LINE_CHARS < len(text)
    return replace(marked(line, source), cut=cut)
