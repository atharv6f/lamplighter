"""One client's watch: its queue, its place, and its catch-up to the feed.

A watch starts at a place in the log. Until it reaches the feed's place
it reads the log itself, folds what it reads with folds of its own, and
queues each event's changes. When a look finds it at or past the feed's
place, it joins the feed in that same step, with no `await` between the
look and the join, and from then on it only hears the feed. The feed
hands a batch on whole between its own waits, so no message falls
between the two, and the watch drops any it hears at or before its own
place, so none comes twice.

The watch joins the signal hub in the same step. A signal says how the
service stands now, not what was saved, so it has no place to keep. A
client that reads too slowly loses signals and not changes: a signal
that finds the queue full is dropped, and once the client has read all
it was behind on the watch says so with one `dropped` signal, and the
hub gives again what was dropped.
"""

import asyncio
import collections
from collections.abc import Callable

from lamplighter.app.link.feed import BATCH, Feed
from lamplighter.app.link.folding import fold_batch
from lamplighter.app.link.signals import SignalHub
from lamplighter.core.link import SessionFold, as_sent, now_of
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import StreamMessage

# How many messages a watch holds for a client that has not read them.
# While catching up, the watch waits for the client to read. Once joined,
# a client this far behind the feed is too slow: its watch ends, and it
# opens a new one from the newest place it applied, missing nothing. A
# signal that finds the queue this full is dropped instead. Signals take
# room too, so a client that does not read them ends sooner.
WATCH_QUEUE = 1_000


class LinkWatch:
    """A watch's stream. Satisfies WatchStream."""

    def __init__(
        self,
        feed: Feed,
        signals: SignalHub,
        snapshot: records.WatchOpenReturns,
        place: int,
        fault: Callable[[Failure | Exception], None],
    ) -> None:
        """Start after `place`, and hear `signals` once caught up.

        `snapshot` is what the client was given at the open: the hub tells
        the watch what differs from it.

        `fault` takes a failed read of a store, or an exception, met while
        catching up: the service ends on it, and the stream ends.
        """
        self._feed = feed
        self._signals = signals
        self._snapshot = snapshot
        self._place = place
        self._fault = fault
        self._queue: collections.deque[StreamMessage] = collections.deque()
        self._arrived = asyncio.Event()
        # Set when the client takes a message, which makes room.
        self._taken = asyncio.Event()
        self._ended = False
        self._joined = False
        # Set when a signal was dropped and the client is not told yet.
        self._dropped = False
        self._catching_up: asyncio.Task[None] | None = None

    @property
    def ended(self) -> bool:
        """Whether the stream has ended, for good."""
        return self._ended

    def start(self) -> None:
        """Begin the catch-up, once the snapshot is on its way to the client."""
        self._catching_up = asyncio.ensure_future(self._catch_up_or_fail())

    async def next(self) -> StreamMessage | None:
        """Give the next message, waiting for one, or None once the stream ended."""
        while not self._queue and not self._ended:
            self._arrived.clear()
            await self._arrived.wait()
        if self._ended:
            return None
        self._taken.set()
        message = self._queue.popleft()
        if self._dropped and not self._queue:
            # The client has read all it was behind on. Told then, it has
            # room for what the hub gives again, which a fuller queue might
            # drop once more.
            self._dropped = False
            self._queue.append(
                records.WatchSignalParams(signal=records.DroppedSignal())
            )
            # The hub then gives again what the watch dropped, after it.
            self._signals.gather_all()
        return message

    async def close(self) -> None:
        """End the stream, and stop hearing the feed. Closing twice does nothing."""
        self._end()
        catching_up = self._catching_up
        if catching_up is not None and catching_up is not asyncio.current_task():
            catching_up.cancel()
            # A cancel of the caller itself still reaches it here.
            await asyncio.gather(catching_up, return_exceptions=True)

    async def _catch_up_or_fail(self) -> None:
        try:
            await self._catch_up()
        except Exception as fault:
            self._failed(fault)

    async def _catch_up(self) -> None:
        folds: dict[str, SessionFold] = {}
        feed = self._feed
        parts = feed.parts
        while not self._ended:
            # Room first, so the caught-up message fits when the watch joins.
            await self._room()
            if self._place >= feed.place:
                # The look and the join are one step: see the file's docstring.
                self._join()
                return
            events = await parts.log.tail(self._place, BATCH)
            if isinstance(events, Failure):
                return self._failed(events)
            batch = await fold_batch(events, folds, parts.log, parts.outside)
            if isinstance(batch, Failure):
                return self._failed(batch)
            service = await parts.service_now()
            if isinstance(service, Failure):
                return self._failed(service)
            folds.update(batch.folds)
            now = now_of(service, batch.folds.values())
            for message in batch.messages:
                changes = tuple(as_sent(change, now) for change in message.changes)
                await self._room()
                self._put(
                    records.WatchChangesParams(
                        pos=message.pos, at=message.at, changes=changes
                    )
                )
            # An empty read behind the feed's place means the events up to
            # it were removed with a deleted session: none is left to send.
            self._place = events[-1].pos if events else feed.place

    async def _room(self) -> None:
        # A client that has not read yet is waited for while catching up,
        # however far behind it opened, so the catch-up always ends.
        while len(self._queue) >= WATCH_QUEUE and not self._ended:
            self._taken.clear()
            await self._taken.wait()

    def _join(self) -> None:
        self._feed.join(self._hear)
        snapshot = self._snapshot
        self._signals.join(
            self._signal, snapshot.status, snapshot.waiting, snapshot.revs
        )
        self._joined = True
        self._put(records.WatchCaughtUpParams(pos=self._place))

    def _hear(self, message: records.WatchChangesParams) -> None:
        # Called in the feed's step: it must not wait or raise.
        if message.pos <= self._place:
            return
        self._place = message.pos
        self._put(message)

    def _signal(self, message: records.WatchSignalParams) -> bool:
        # Called in the hub's step: it must not wait or raise. A signal for
        # a stream that ended counts as taken, since none is owed to it.
        if self._ended:
            return True
        if len(self._queue) >= WATCH_QUEUE:
            self._dropped = True
            return False
        self._queue.append(message)
        self._arrived.set()
        return True

    def _put(self, message: StreamMessage) -> None:
        if self._ended:
            return
        if len(self._queue) >= WATCH_QUEUE:
            # A change is never dropped: the stream ends instead.
            self._end()
            return
        self._queue.append(message)
        self._arrived.set()

    def _failed(self, failure: Failure | Exception) -> None:
        self._end()
        self._fault(failure)

    def _end(self) -> None:
        if self._joined:
            self._feed.leave(self._hear)
            self._signals.leave(self._signal)
        self._ended = True
        self._queue.clear()
        self._arrived.set()
        self._taken.set()
