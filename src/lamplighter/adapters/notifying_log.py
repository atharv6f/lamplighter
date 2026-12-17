"""An event log that tells a listener each time it saved a batch.

The owner link's feed waits on this instead of reading the log over and
over: the listener raises the feed's flag, and the feed reads what is new.
"""

from collections.abc import Callable, Sequence

from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    NewEvent,
    SessionInfo,
    SessionState,
)


class NotifyingLog:
    """Wraps an event log and calls `saved` after each append it saved.

    Every promise of the log it wraps holds unchanged. `saved` is called
    only once the batch is on the drive, and never for an append that was
    refused, so a listener never looks for an event that is not there.
    `saved` must not wait or raise: it is a flag, not work.
    """

    def __init__(self, log: EventLog, saved: Callable[[], None]) -> None:
        """Save through `log`, and call `saved` after each batch it saved."""
        self._log = log
        self._saved = saved

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        """Save a batch at the end of a session, and give the new last place."""
        last = await self._log.append(session_id, events, expected_seq)
        if not isinstance(last, Failure):
            self._saved()
        return last

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Give every event of a session after `after_seq`, in order."""
        return await self._log.read(session_id, after_seq)

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        """Give one summary per session in that state, or all, by session id."""
        return await self._log.sessions(state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        """Give up to `limit` events from all sessions after `after_pos`."""
        return await self._log.tail(after_pos, limit)

    async def head(self) -> int | Failure:
        """Give the newest position given out so far, or 0."""
        return await self._log.head()

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        """Give the session a run started in, or None for a run never saved."""
        return await self._log.session_of_run(run_id)
