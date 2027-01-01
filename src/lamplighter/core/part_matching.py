"""Finds which part of a file each part of an older one is. Pure.

The words decide. A hidden mark on a part, which some apps lose and others put
somewhere else, helps only where the words leave a doubt: of two parts that say
the same, and for one whose words were all written anew.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

# How much of their words two parts share, from 0 to 1, to be the same one.
_LIKE_ENOUGH = 0.5
# What the same mark counts for beside that.
_SAME_MARK = 0.25
# A word in more parts than this says nothing of which part it is, and going
# through them all would take minutes in a long file.
_MOST_HOLDING = 50
# A word is what stands between spaces and signs. Chinese and Japanese put no
# spaces, so there each sign is one.
_WORD = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]|[^\W\u3040-\u30ff\u3400-\u9fff]+")


@dataclass(frozen=True, slots=True)
class Sample:
    """What a part is known by: what sort it is, its words, and its mark if any.

    Only parts of the same sort can be the same one, such as two tables.
    """

    sort: str
    words: str
    mark: str | None


def matches(old: Sequence[Sample], new: Sequence[Sample]) -> list[int | None]:
    """Give for each new part the place of the old one it is, or None for a new one.

    No old part is given twice.
    """
    return _Matching(old, new).found


class _Matching:
    """The pairs found so far, the surest first."""

    def __init__(self, old: Sequence[Sample], new: Sequence[Sample]) -> None:
        self._old, self._new = old, new
        self.found: list[int | None] = [None] * len(new)
        self._free = set(range(len(old)))
        self._same_words()
        self._like_words()
        self._same_place()

    def _pair(self, old: int, new: int) -> None:
        if old in self._free and self.found[new] is None:
            self._free.discard(old)
            self.found[new] = old

    def _same_words(self) -> None:
        """Pair those that say the same: by the mark first, then in their order."""
        saying: dict[tuple[str, str], list[int]] = defaultdict(list)
        for at, each in enumerate(self._old):
            saying[each.sort, each.words].append(at)
        for new, each in enumerate(self._new):
            for old in saying[each.sort, each.words]:
                if each.mark is not None and each.mark == self._old[old].mark:
                    self._pair(old, new)
        for new, each in enumerate(self._new):
            for old in saying[each.sort, each.words]:
                self._pair(old, new)

    def _like_words(self) -> None:
        """Pair those that share most of their words, or have the same mark."""
        words = {at: _words(self._old[at].words) for at in self._free}
        holding: dict[str, list[int]] = defaultdict(list)
        marked: dict[str, int] = {}
        for at in sorted(self._free):
            for word in words[at]:
                holding[word].append(at)
            if (mark := self._old[at].mark) is not None:
                marked.setdefault(mark, at)
        likely: list[tuple[float, int, int]] = []
        for new in self._left():
            each = self._new[new]
            said = _words(each.words)
            by_mark = None if each.mark is None else marked.get(each.mark)
            near = {} if by_mark is None else {by_mark: None}
            for word in said:
                if len(places := holding.get(word, ())) <= _MOST_HOLDING:
                    near |= dict.fromkeys(places)
            for at in near:
                like = _likeness(said, words[at])
                same_sort = self._old[at].sort == each.sort
                if same_sort and (at == by_mark or like >= _LIKE_ENOUGH):
                    likely.append((like + _SAME_MARK * (at == by_mark), at, new))
        # Of two that are as likely, the ones that stand closer together.
        for _, old, new in sorted(likely, key=lambda it: (-it[0], abs(it[1] - it[2]))):
            self._pair(old, new)

    def _same_place(self) -> None:
        """Pair a table no words settle, when it stands between the same parts.

        A table loses its mark in some apps, and one of numbers shares few words
        once they changed.
        """
        for new in self._left():
            if self._new[new].sort != "table":
                continue
            before = self.found[new - 1] if new else -1
            if before is None:
                continue
            at = before + 1
            if at in self._free and self._old[at].sort == "table":
                self._pair(at, new)

    def _left(self) -> list[int]:
        return [at for at, old in enumerate(self.found) if old is None]


def _words(text: str) -> Counter[str]:
    return Counter(_WORD.findall(text.casefold()))


def _likeness(one: Counter[str], other: Counter[str]) -> float:
    both = one.total() + other.total()
    return 2 * (one & other).total() / both if both else 0


def out_of_order(found: Sequence[int | None]) -> set[int]:
    """Give the new places of the parts that were moved: the fewest that explain it."""
    places = [(new, old) for new, old in enumerate(found) if old is not None]
    # The longest run of old places that still rises is what stayed put.
    ends: list[int] = []
    before: list[int | None] = [None] * len(places)
    for at, (_, old) in enumerate(places):
        low, high = 0, len(ends)
        while low < high:
            middle = (low + high) // 2
            if places[ends[middle]][1] < old:
                low = middle + 1
            else:
                high = middle
        before[at] = ends[low - 1] if low else None
        ends[low : low + 1] = [at]
    stayed: set[int] = set()
    at = ends[-1] if ends else None
    while at is not None:
        stayed.add(places[at][0])
        at = before[at]
    return {new for new, _ in places} - stayed
