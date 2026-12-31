"""Keeps a job's reply from telling the same result twice. Pure.

A job's model often writes its whole result beside a call, such as the one that says
how the job went, and is then asked for the reply. It writes the result once more, in
nearly the same words.
"""

import re
from collections.abc import Sequence

# A text of fewer words is a remark. Its words stand in many a long text that says
# something else, so only the same words again count for it.
_FEWEST_WORDS = 12
# A result a model on this Mac wrote again held 74 to 97 of 100 of its first words.
_MOST_OF_THEM = 0.7
_WORD = re.compile(r"[^\W\d_]{4,}|\d+")


def without_what_comes_again(said: Sequence[str], last: str) -> tuple[str, ...]:
    """Give the texts of `said` that no later one tells again, oldest first.

    `last` is the text after them all, and is always told. So a whole result stays
    when only "Done." or a short form of it comes after it.
    """
    kept: list[str] = []
    later = [last]
    for text in reversed(said):
        if not is_told_again(text, "\n\n".join(later)):
            kept.append(text)
            later.insert(0, text)
    return tuple(reversed(kept))


def is_told_again(text: str, later: str) -> bool:
    """Say whether `later` holds the text, or most of the words it is made of."""
    if f"\n\n{text.strip()}\n\n" in f"\n\n{later.strip()}\n\n":
        return True
    words = _words(text)
    if len(words) < _FEWEST_WORDS:
        return False
    return len(words & _words(later)) >= _MOST_OF_THEM * len(words)


def _words(text: str) -> set[str]:
    # Short words, such as "the", stand in every text and tell nothing.
    return set(_WORD.findall(text.casefold()))
