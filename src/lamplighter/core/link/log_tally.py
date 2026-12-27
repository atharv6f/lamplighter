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

    __slots__ = ("_after", "_back_at", "_log", "_new", "_tally")

    def __init__(self, log: EventLog, new: Callable[[], T]) -> None:
        """Count from the start of the log, at the first call, into `new()`."""
        self._log = log
        self._new = new
        self._tally = new()
        self._after = 0
        # Each session brought back, and the place in the log that says so.
        self._back_at: dict[str, int] = {}

    async def caught_up(self) -> T | Failure:
        """Give the tally, after reading what was saved since the last call."""
        while True:
            events = await self._log.tail(self._after, _PAGE)
            if isinstance(events, Failure):
                return events
            if not events:
                return self._tally
            if self._brings_back(events):
                self._tally, self._after = self._new(), 0
                continue
            self._tally.add([each for each in events if self._counts(each)])
            self._after = events[-1].pos

    def _brings_back(self, events: Sequence[Event]) -> bool:
        # Whether these say that a session is back, which was not known yet.
        found = {
            str(each.payload["session"]): each.pos
            for each in events
            if each.type == SESSION_BROUGHT_BACK
        }
        news = any(pos > self._back_at.get(each, 0) for each, pos in found.items())
        if news:
            self._back_at |= found
        return news

    def _counts(self, event: Event) -> bool:
        # A delete that was taken back is passed over, since the log holds the
        # session's events again. Any other is counted, as a helper the
        # session started has events of its own that stay in the log.
        if event.type != SESSION_DELETED:
            return True
        return event.pos > self._back_at.get(str(event.payload["session"]), 0)
