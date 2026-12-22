"""The log a re-run's turn reads and writes: its own session after the first run's past.

A re-run from a step saves only its own events. This log gives its turn
the first run's events before the call and its own as one session, and
saves what the turn appends at the matching places of its own log. Every
other session, and every other call, goes to the log underneath as it is.
"""

from collections.abc import Sequence

from lamplighter.core.from_step import Fork, own_start_seq
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    NewEvent,
    SessionInfo,
    SessionState,
)


class ForkedLog:
    """A re-run's session seen after the first run's past, by `read` and `append`.

    Until the re-run's first message is saved its session is read and
    written as it is, so its start is saved as any run's. From then on its
    reads give the fork, and its appends are made at the places the fork's
    give in its own log, with each cause named as that log keeps it.

    `sessions`, `tail` and `head` look across sessions, so they give the
    log underneath as it is: the first run's events are counted once,
    where they were saved, as the day's spend counts them from `tail`.
    """

    def __init__(
        self,
        log: EventLog,
        session_id: str,
        source_id: str,
        before: Sequence[Event],
    ) -> None:
        """Wrap `log` for the re-run `session_id`, whose call came after `before`."""
        self._log = log
        self._session_id = session_id
        self._source_id = source_id
        self._before = tuple(before)

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        """Save a batch at the end of a session, and give the new last place."""
        if session_id != self._session_id:
            return await self._log.append(session_id, events, expected_seq)
        own = await self._log.read(session_id, 0)
        if isinstance(own, Failure):
            return own
        fork = self._fork(own)
        if fork is None:
            return await self._log.append(session_id, events, expected_seq)
        saved = await self._log.append(
            session_id,
            fork.to_save(events, expected_seq),
            fork.to_own_seq(expected_seq),
        )
        return saved if isinstance(saved, Failure) else fork.to_fork_seq(saved)

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Give every event of a session after `after_seq`, in order."""
        if session_id != self._session_id:
            return await self._log.read(session_id, after_seq)
        own = await self._log.read(session_id, 0)
        if isinstance(own, Failure):
            return own
        fork = self._fork(own)
        if fork is None:
            return tuple(event for event in own if event.seq > after_seq)
        return tuple(event for event in fork.seen(own) if event.seq > after_seq)

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        """Give one summary per session in that state, or all, by session id."""
        return await self._log.sessions(state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        """Give up to `limit` events after `after_pos`, across sessions."""
        return await self._log.tail(after_pos, limit)

    async def head(self) -> int | Failure:
        """Give the newest position the log has given out."""
        return await self._log.head()

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        """Give the session whose `run_started` names the run."""
        return await self._log.session_of_run(run_id)

    def _fork(self, own: Sequence[Event]) -> Fork | None:
        start = own_start_seq(own)
        if start is None:
            return None
        return Fork(self._session_id, self._source_id, self._before, start)
