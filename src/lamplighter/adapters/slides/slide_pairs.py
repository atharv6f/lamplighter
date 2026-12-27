"""Finds which old slide or box each new one is, so what stays keeps its id.

A comment, a link and Earlier versions all hang on a part's id. A model that
writes a deck anew may leave the ids out, so the words say which is which.
"""

from collections import Counter, defaultdict, deque
from collections.abc import Callable, Sequence

# Two texts less alike than this are two things, not one that was changed.
_LEAST_ALIKE = 0.4


def paired(
    after: Sequence[str],
    before: Sequence[str],
    known: dict[int, int],
    may_be: Callable[[int, int], bool],
) -> dict[int, int]:
    """Give the place of the old text each new one is, by the new one's place.

    `known` are the pairs their ids settled. Then come the ones that say the
    same, wherever they stand, then one alone between two that are settled,
    then the ones most alike. `may_be` says whether a new one can be that old one.
    """
    pairs = dict(known)
    left = [at for at in range(len(before)) if at not in set(pairs.values())]
    same: defaultdict[str, deque[int]] = defaultdict(deque)
    for at in left:
        same[before[at]].append(at)
    for at, text in enumerate(after):
        if at not in pairs and same[text]:
            pairs[at] = same[text].popleft()
    pairs |= _alone_between(len(after), len(before), pairs, may_be)
    return pairs | _most_alike(after, before, pairs, may_be)


def _alone_between(
    news: int, olds: int, pairs: dict[int, int], may_be: Callable[[int, int], bool]
) -> dict[int, int]:
    ends = {-1: -1, **pairs, news: olds}
    used = set(pairs.values())
    found: dict[int, int] = {}
    for at in range(news):
        if at in pairs or at - 1 not in ends or at + 1 not in ends:
            continue
        old = ends[at - 1] + 1
        if ends[at + 1] == old + 1 and old not in used and may_be(at, old):
            found[at] = old
    return found


def _most_alike(
    after: Sequence[str],
    before: Sequence[str],
    pairs: dict[int, int],
    may_be: Callable[[int, int], bool],
) -> dict[int, int]:
    used = set(pairs.values())
    now = {at: Counter(x.split()) for at, x in enumerate(after) if at not in pairs}
    was = {at: Counter(x.split()) for at, x in enumerate(before) if at not in used}
    likely = sorted(
        (-_likeness(words, others), new, old)
        for new, words in now.items()
        for old, others in was.items()
        if may_be(new, old)
    )
    found: dict[int, int] = {}
    for unlike, new, old in likely:
        if -unlike >= _LEAST_ALIKE and new not in found and old not in found.values():
            found[new] = old
    return found


def _likeness(one: Counter[str], other: Counter[str]) -> float:
    # The share of the words that both have.
    both = (one & other).total()
    return 2 * both / ((one.total() + other.total()) or 1)
