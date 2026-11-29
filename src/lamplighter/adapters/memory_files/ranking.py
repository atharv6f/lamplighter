"""Keyword ranking of facts by BM25, written by hand. Pure.

Only a fact's text is ranked, never its type or its quote. The sum over
the query's words is taken in sorted order, so the float result is the
same on every run.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

from lamplighter.ports import MemoryItem

_WORD = re.compile(r"\w+")
# The constants SQLite's FTS5 uses.
_K1 = 1.2
_B = 0.75


def words(text: str) -> list[str]:
    """Give the words of a text, folded so plain variants of a word match.

    NFKC, then case folding, then each run of letters, digits and `_` of any
    script. A word of more than 3 characters that ends in `s` and not `ss`
    loses its last `s`, so `papers` matches `paper` and `glass` stays.
    """
    folded = unicodedata.normalize("NFKC", text).casefold()
    return [_singular(word) for word in _WORD.findall(folded)]


def scores(query: str, items: Sequence[MemoryItem]) -> dict[str, float]:
    """Give the BM25 score of each item that holds a word of the query, by id."""
    counts = {item.id: Counter(words(item.text)) for item in items}
    total = sum(sum(count.values()) for count in counts.values())
    if not items or total == 0:
        return {}
    average = total / len(items)
    found: dict[str, float] = {}
    for word in sorted(set(words(query))):
        holding = [key for key, count in counts.items() if word in count]
        if not holding:
            continue
        idf = math.log(1 + (len(items) - len(holding) + 0.5) / (len(holding) + 0.5))
        for key in holding:
            count = counts[key]
            often = count[word]
            size = sum(count.values())
            shape = often + _K1 * (1 - _B + _B * size / average)
            found[key] = found.get(key, 0.0) + idf * often * (_K1 + 1) / shape
    return found


def rank(query: str, items: Sequence[MemoryItem], k: int) -> tuple[MemoryItem, ...]:
    """Give at most `k` items with a score above 0, highest first, then by id."""
    found = scores(query, items)
    by_id = {item.id: item for item in items}
    ordered = sorted(found, key=lambda key: (-found[key], key))
    return tuple(by_id[key] for key in ordered[:k])


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word
