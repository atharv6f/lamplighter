"""The feed: one task that reads each newly saved event once, folds it, and fans it out.

Every open watch hears the same messages from here, so no watch reads the
log on its own once it has caught up. The feed keeps each session's fold
between events, built from the log the first time it meets the session.

The feed moves its place, puts its folds and hands a batch's messages to
the watches in one step with no `await` in it. A watch that looks at the
place and then joins in the same step therefore misses nothing and gets
nothing twice: what it read before joining ends at the place, and what it
hears after joining starts past it.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.app.link.folding import (
    FoldedBatch,
    OutsideLookup,
    built_fold,
    fold_batch,
)
from lamplighter.core.chat_session import Wake
from lamplighter.core.link import ServiceNow, SessionFold, as_sent, now_of
from lamplighter.ports import Clock, Event, EventLog, Failure
from lamplighter.ports import owner_records as records

# How many events one read of the log takes. A longer run of new events
# is read in turns, with no wait between them.
BATCH = 200
# The feed sends nothing for an event that changes nothing a client holds.
# So that a client's place still keeps up, it sends a message with no
# changes at its place, at most this often.
KEEP_UP_S = 5.0
_log = logging.getLogger(__name__)

# A watch's way to take one message. It is called in the feed's step, so
# it must not wait or raise: it puts the message in the watch's own queue.
type Listener = Callable[[records.WatchChangesParams], None]


@dataclass(frozen=True)
class FeedParts:
    """What the feed reads, and what it asks the service.

    `wake` is the flag raised after each save, and at each of the service's
    ticks, so an event another program saved is read within a tick and no
    timer of the feed's own wakes the service each second. `outside` looks up what a
    session's own log does not say, given the session and its own events,
    once for each session. `service_now` gives what the records sent are
    filled from, as it is now. `folded` is called after each batch of
    events, since a saved event can move a collection's mark.
    """

    log: EventLog
    wake: Wake
    clock: Clock
    outside: OutsideLookup
    service_now: Callable[[], Awaitable[ServiceNow | Failure]]
    folded: Callable[[], None]


@dataclass(frozen=True)
class _Waiter:
    done: Callable[[SessionFold], bool]
    found: asyncio.Future[None]


class Feed:
    """Reads the log from a place on, and gives every listener each event's changes."""

    def __init__(self, parts: FeedParts, place: int) -> None:
        """Start after `place`, the newest `pos` the service read at its start."""
        self._parts = parts
        self._place = place
        self._place_at: str | None = None
        self._sent_place = place
        self._sent_at = parts.clock.monotonic()
        self._folds: dict[str, SessionFold] = {}
        self._listeners: list[Listener] = []
        self._waiters: dict[str, list[_Waiter]] = {}

    @property
    def parts(self) -> FeedParts:
        """What the feed reads and asks, which a watch catching up reads too."""
        return self._parts

    @property
    def place(self) -> int:
        """The `pos` of the newest event the feed has handed to its listeners."""
        return self._place

    @property
    def listeners(self) -> int:
        """How many listeners hear the feed now."""
        return len(self._listeners)

    def join(self, listener: Listener) -> None:
        """Give `listener` every message from the next batch on."""
        self._listeners.append(listener)

    def leave(self, listener: Listener) -> None:
        """Stop giving `listener` messages. Leaving twice does nothing."""
        if listener in self._listeners:
            self._listeners.remove(listener)

    async def run(self) -> Failure:
        """Feed until the log fails, and give its failure."""
        while True:
            more = await self.step()
            if isinstance(more, Failure):
                return more
            if not more:
                await self._parts.wake.wait()

    async def step(self) -> bool | Failure:
        """Read, fold and hand on one batch, and say whether more may wait.

        The flag goes down before the read, so a save during the step
        raises it again and is read at the next.
        """
        self._parts.wake.clear()
        events = await self._parts.log.tail(self._place, BATCH)
        if isinstance(events, Failure):
            return events
        if not events and self._keep_up() is None:
            return False
        parts = self._parts
        batch = await fold_batch(events, self._folds, parts.log, parts.outside)
        if isinstance(batch, Failure):
            return batch
        service = await parts.service_now()
        if isinstance(service, Failure):
            return service
        self._hand_on(events, batch, service)
        return len(events) == BATCH

    async def fold_of(self, session_id: str) -> SessionFold | Failure:
        """Give a session's fold as of the feed's place, built from the log if new."""
        while (kept := self._folds.get(session_id)) is None:
            place = self._place
            parts = self._parts
            built = await built_fold(parts.log, parts.outside, session_id, place + 1)
            if isinstance(built, Failure):
                return built
            # A step that ended while the fold was read may have left it
            # behind the place, so it is kept only if the place stayed.
            if self._place == place and session_id not in self._folds:
                self._folds[session_id] = built
        return kept

    def held(self, session_id: str) -> SessionFold | None:
        """Give the session's fold the feed holds, or None, building none.

        The feed holds each session it has met, and keeps it up to date
        event by event, so a caller that reads many sessions folds again
        only those the feed does not hold.
        """
        return self._folds.get(session_id)

    async def wait_for(
        self, session_id: str, done: Callable[[SessionFold], bool], at_most: float
    ) -> bool:
        """Wait until the session's fold, as the feed hands it on, makes `done` hold.

        Says whether it did within `at_most` seconds. A fold the feed
        already holds is looked at first, so `done` must not hold before
        the caller's own change is folded. A session the feed has not met
        yet has no fold to look at, and waits for its next event.
        """
        kept = self._folds.get(session_id)
        if kept is not None and done(kept):
            return True
        waiter = _Waiter(done, asyncio.get_running_loop().create_future())
        self._waiters.setdefault(session_id, []).append(waiter)
        timer = asyncio.ensure_future(self._parts.clock.sleep(at_most))
        try:
            await asyncio.wait(
                (waiter.found, timer), return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            timer.cancel()
            self._forget(session_id, waiter)
        return waiter.found.done()

    def _hand_on(
        self, events: Sequence[Event], batch: FoldedBatch, service: ServiceNow
    ) -> None:
        # One step with no `await`: the folds, the place and every message
        # move together, as the file's docstring says.
        for event in batch.unplaced:
            _unplaced(event)
        folds = batch.folds
        now = now_of(service, folds.values())
        self._folds.update(folds)
        # A deleted session's rows are gone from the log, so its fold is
        # dropped too: it holds the session's words, and a later read of
        # that id finds nothing.
        for session_id in batch.deleted:
            self._folds.pop(session_id, None)
        if events:
            self._place, self._place_at = events[-1].pos, events[-1].at
        for message in batch.messages:
            changes = tuple(as_sent(change, now) for change in message.changes)
            self._send(
                records.WatchChangesParams(
                    pos=message.pos, at=message.at, changes=changes
                )
            )
        keep_up = self._keep_up()
        if keep_up is not None:
            self._send(keep_up)
        for session_id, state in folds.items():
            self._tell_waiters(session_id, state)
        if events:
            self._parts.folded()

    def _keep_up(self) -> records.WatchChangesParams | None:
        # A place the feed passed with no change to send reaches the client
        # in a message with no changes, at most every KEEP_UP_S seconds.
        at = self._place_at
        if at is None or self._sent_place == self._place:
            return None
        if self._parts.clock.monotonic() - self._sent_at < KEEP_UP_S:
            return None
        return records.WatchChangesParams(pos=self._place, at=at, changes=())

    def _send(self, message: records.WatchChangesParams) -> None:
        for listener in tuple(self._listeners):
            listener(message)
        self._sent_place = message.pos
        self._sent_at = self._parts.clock.monotonic()

    def _tell_waiters(self, session_id: str, state: SessionFold) -> None:
        for waiter in self._waiters.get(session_id, ()):
            if not waiter.found.done() and waiter.done(state):
                waiter.found.set_result(None)

    def _forget(self, session_id: str, waiter: _Waiter) -> None:
        waiting = self._waiters.get(session_id, [])
        if waiter in waiting:
            waiting.remove(waiter)
        if not waiting:
            self._waiters.pop(session_id, None)


def _unplaced(event: Event) -> None:
    # The fold changes nothing for an event it cannot place: a type or
    # version newer code wrote, or an event in the wrong stream. The
    # client never hears of it, so the service's log notes it.
    _log.warning(
        "The feed could not place event %s of type %s at version %d.",
        event.event_id,
        event.type,
        event.v,
    )
