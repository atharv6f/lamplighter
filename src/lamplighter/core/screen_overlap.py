"""Whether a carrier overlaps an older one, by lines, a window or its text. Pure."""

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from lamplighter.core.screen_text import (
    LONG_LINE_CHARS,
    folded_form,
    long_lines,
    windows,
)

# The place of a bench carrier: older than every real one, so every real
# carrier is checked against every bench carrier.
BENCH_PLACE = -1
# Put between texts in the joined text, so a match of a text that does not
# hold it lies inside one text.
_BETWEEN = "\x00"


@dataclass(frozen=True, slots=True)
class Placed:
    """A carrier's text and its place in time order, or BENCH_PLACE for a bench one."""

    place: int
    text: str


class Overlap:
    """The long lines, windows and texts of every carrier, in folded form, by place.

    A carrier overlaps when, among the carriers older than it:

    - more than half of its long lines are lines of theirs; or
    - its folded form holds one of their windows whole; or
    - its folded form lies whole inside one of their texts.

    A window shorter than a long line, in folded form, is not compared: an
    empty read or a word such as `ok` would otherwise make every later
    carrier overlap. A short text that is a whole older text is still
    found by the third rule.
    """

    def __init__(self, carriers: Iterable[Placed]) -> None:
        """Index every carrier's lines, windows and text."""
        ordered = sorted(carriers, key=lambda carrier: carrier.place)
        self._line_first: dict[str, int] = {}
        # Each window by its first 40 characters, so a check looks up each
        # place of its text once instead of reading every window. A window
        # shorter than that has no such key and is never found.
        self._windows: defaultdict[str, list[tuple[int, str]]] = defaultdict(list)
        for carrier in ordered:
            self._add(carrier)
        # Every text, oldest first, joined: the texts older than a place
        # are a start of it, so one search reads them all.
        folded = [folded_form(carrier.text) for carrier in ordered]
        self._places = [carrier.place for carrier in ordered]
        self._joined = _BETWEEN.join(folded)
        self._ends: list[int] = []
        end = 0
        for text in folded:
            end += len(text)
            self._ends.append(end)
            end += len(_BETWEEN)
        self._texts = folded

    def overlaps(self, carrier: Placed) -> bool:
        """Say whether the carrier overlaps any carrier older than it."""
        text = folded_form(carrier.text)
        return (
            self._lines_seen(long_lines(carrier.text), carrier.place)
            or self._holds_a_window(text, carrier.place)
            or self._inside_a_text(text, carrier.place)
        )

    def _add(self, carrier: Placed) -> None:
        for line in long_lines(carrier.text):
            first = self._line_first.get(line, carrier.place)
            self._line_first[line] = min(first, carrier.place)
        for window in map(folded_form, windows(carrier.text)):
            self._windows[window[:LONG_LINE_CHARS]].append((carrier.place, window))

    def _lines_seen(self, mine: frozenset[str], place: int) -> bool:
        seen = sum(1 for line in mine if self._line_first.get(line, place) < place)
        return 2 * seen > len(mine) > 0

    def _holds_a_window(self, text: str, place: int) -> bool:
        for start in range(len(text) - LONG_LINE_CHARS + 1):
            found = self._windows.get(text[start : start + LONG_LINE_CHARS], ())
            for older, window in found:
                if older < place and text.startswith(window, start):
                    return True
        return False

    def _inside_a_text(self, text: str, place: int) -> bool:
        count = bisect_left(self._places, place)
        if count == 0:
            return False
        if _BETWEEN in text:
            return any(text in other for other in self._texts[:count])
        return self._joined.find(text, 0, self._ends[count - 1]) != -1
