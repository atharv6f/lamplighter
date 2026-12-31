"""Keeps a job's reply from telling the same result twice. Pure.

A job's model often writes its whole result beside a call, such as the one that says
how the job went, and is then asked for the reply. It writes the result once more, in
nearly the same words.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

# A line a model on this Mac wrote again held at least two thirds of its first words.
# Its numbers and names must all be there: a line without one says something else.
_MOST_OF_THEM = 0.6
_MARK = re.compile(r"^\W*(?:\d+[.)]\s)?\W*")
_LINE_END = re.compile(r"\n+|(?<=[^\d][.!?])\s+")
_WORD = re.compile(r"\w+")
_NOT = frozenset({"not", "no", "never", "nothing", "none", "t", "cannot", "without"})
# Words that have a capital at the start of a sentence and name nobody.
_NO_NAMES = frozenset(
    ("a", "an", "the", "and", "but", "or", "so", "i", "it", "he", "she", "we", "you")
    + ("they", "your", "my", "there", "here", "this", "that")
)
# Of a longer word the start, as "ships" and "shipping" say the same.
_STEM = 4
_SHORT = 3


@dataclass(frozen=True, slots=True)
class _Line:
    counted: frozenset[str]
    # Its numbers and names, and "not" for a line that denies something.
    must: frozenset[str]
    words: frozenset[str]


def without_what_comes_again(said: Sequence[str], last: str) -> tuple[str, ...]:
    """Give the texts of `said` that no later one tells again, oldest first.

    `last` is the text after them all, and is always told. A text is left out only
    when a later one tells each of its lines, so a whole result stays when only
    "Done." or a short form comes after it, and so does one with a line of its own.
    """
    kept: list[str] = []
    later = _whole_lines(last)
    for text in reversed(said):
        if not _is_told(text, later):
            kept.append(text)
            later += _whole_lines(text)
    return tuple(reversed(kept))


def _is_told(text: str, later: Sequence[_Line]) -> bool:
    sentences = [_read(piece) for piece in _LINE_END.split(text)]
    return all(
        any(_holds(line, one) for line in later) for one in sentences if one.words
    )


def _whole_lines(text: str) -> list[_Line]:
    # Whole ones, since two sentences may be one when they are written again.
    return [_read(line) for line in text.splitlines()]


def _holds(line: _Line, one: _Line) -> bool:
    held = len(one.counted & line.counted)
    return one.must <= line.words and held >= _MOST_OF_THEM * len(one.counted)


def _read(line: str) -> _Line:
    written = _WORD.findall(_MARK.sub("", line))
    lower = {word.casefold() for word in written}
    must = {word for word in lower if word[0].isdigit()}
    must |= {word.casefold() for word in written if word[0].isupper()} - _NO_NAMES
    if _NOT & lower:
        must.add("not")
    # Short words stand in every line. One made of nothing else counts them all.
    counted = {word[:_STEM] for word in lower if len(word) >= _SHORT} or lower
    return _Line(frozenset(counted), frozenset(must), frozenset(lower | must))
