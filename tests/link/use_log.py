"""A log that gives made-up events to the count of your own use."""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core.event_types import READ_VERSION
from lamplighter.ports import Event, Failure


class ReadOnlyLog:
    """A log that gives made-up events, or fails. The count only reads its tail."""

    def __init__(self, events: Sequence[Event], failure: Failure | None = None) -> None:
        self.events = [replace(e, v=READ_VERSION[e.type]) for e in events]
        self.failure = failure

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        if self.failure is not None:
            return self.failure
        return tuple(e for e in self.events if e.pos > after_pos)[:limit]
