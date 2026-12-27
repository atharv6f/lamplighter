"""Keeps a count over every session's events up to date as events are saved.

A deleted session's events are not in the log, and they are back in their own
places once you bring it back. So a count that has read past those places is
made again from the start of the log then.
"""

from collections.abc import Callable, Sequence
from typing import Protocol

from lamplighter.core.event_types import SESSION_BROUGHT_BACK, SESSION_DELETED
from lamplighter.ports import Event, EventLog, Failure

# How many events one read of the log gives while a tally catches up.
_PAGE = 1_000


class Tally(Protocol):
    """A fold over events, given in the log's order."""

    def add(self, events: Sequence[Event]) -> None:
        """Count what these events show."""
        ...


class LogTally[T: Tally]:
    """A tally of the whole log, which reads what was saved since the last call.

    A `Failure` from the log is returned as it is, and the next call reads
    from where the last whole page ended.
    """

    __slots__ = ("_after", "_log", "_made_at", "_new", "_tally")

    def __init__(self, log: EventLog, new: Callable[[], T]) -> None:
        """Count from the start of the log, at the first call, into `new()`."""
        self._log = log
        self._new = new
        self._tally = new()
        self._after = 0
        # The log's newest place when the tally was last made anew.
        self._made_at = 0

    async def caught_up(self) -> T | Failure:
        """Give the tally, after reading what was saved since the last call."""
        while True:
            events = await self._log.tail(self._after, _PAGE)
            if isinstance(events, Failure):
                return events
            if not events:
                return self._tally
            if any(self._is_news(each, SESSION_BROUGHT_BACK) for each in events):
                self._tally, self._after = self._new(), 0
                self._made_at = events[-1].pos
                continue
            self._tally.add([each for each in events if self._counts(each)])
            self._after = events[-1].pos

    def _is_news(self, event: Event, kind: str) -> bool:
        return event.type == kind and event.pos > self._made_at

    def _counts(self, event: Event) -> bool:
        # A delete from before the tally was made anew has nothing to take
        # out of it. What the log holds of that session is there because it
        # was brought back.
        return event.type != SESSION_DELETED or self._is_news(event, SESSION_DELETED)
