"""The signal hub: tells every watch of a change of state that no saved event carries.

The status, each waiting session's place in line, the set of waiting
messages and each collection's mark change with no event in the log that
says so. The parts of the service that change them call the hub's method
for that kind, which only notes it and raises a flag, since a caller may
be a lane in the middle of a turn. The hub's own task then gathers that
kind as it now is and gives each listener what differs from what it last
sent.

Every change calls its method after it happened, so a gathering begun
after the call sees it. A gathering that raced a change is followed by
another, since the flag is raised again.
"""

import dataclasses
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass, field

from lamplighter.core.chat_session import Wake
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records

# A watch's way to take one signal. It is called in the hub's step, so it
# must not wait or raise: it puts the signal in the watch's own queue, and
# says whether it did. One it dropped is still owed to it.
type SignalListener = Callable[[records.WatchSignalParams], bool]


@dataclass(frozen=True)
class SignalParts:
    """Where the hub gathers each kind of signal from.

    `status` gives the status as it is now. `waiting` gives every message
    that waits for a worker now. `ahead` gives, for each session in a
    lane's line, how many sessions are ahead of it. `collections` names
    every collection that has a mark, and `marks` gives the marks of the
    ones it is asked for, as they are now.
    """

    status: Callable[[], Awaitable[records.Status | Failure]]
    waiting: Callable[[], Awaitable[tuple[records.WaitingMessage, ...] | Failure]]
    ahead: Callable[[], Mapping[str, int]]
    collections: Collection[records.CollectionName]
    marks: Callable[
        [Collection[records.CollectionName]],
        Awaitable[Mapping[str, records.Rev] | Failure],
    ]


@dataclass
class _Held:
    # What one listener holds of each kind, as it was last given to it.
    status: records.Status
    waiting: tuple[records.WaitingMessage, ...]
    revs: dict[str, records.Rev]
    ahead: dict[str, int] = field(default_factory=dict[str, int])


class SignalHub:
    """Notes which kinds of state changed, and tells every listener of each."""

    def __init__(self) -> None:
        """Start with no listener and nothing to tell."""
        self._flag = Wake()
        self._held: dict[SignalListener, _Held] = {}
        self._status_changed = False
        self._queue_changed = False
        self._waiting_changed = False
        # The collections whose marks may have moved, or every one.
        self._collections: set[records.CollectionName] = set()
        self._every_collection = False

    @property
    def listeners(self) -> int:
        """How many listeners hear the hub now."""
        return len(self._held)

    def join(
        self,
        listener: SignalListener,
        status: records.Status,
        waiting: tuple[records.WaitingMessage, ...],
        revs: Mapping[str, records.Rev],
    ) -> None:
        """Give `listener` every signal that differs from what it holds.

        `status`, `waiting` and `revs` are what the listener holds now,
        from its snapshot. It may have missed signals since, so each kind
        is gathered again, and the listener is given what differs. It
        holds no place in line yet, so it is given every one.
        """
        self._held[listener] = _Held(status, waiting, dict(revs))
        self.gather_all()

    def gather_all(self) -> None:
        """Gather every kind again, as a listener that dropped a signal needs.

        What a listener dropped is still owed to it, so it is given then.
        A listener that holds a kind already is given nothing of it.
        """
        self.status_changed()
        self.queue_changed()
        self.waiting_changed()
        self.every_collection_changed()

    def leave(self, listener: SignalListener) -> None:
        """Stop giving `listener` signals. Leaving twice does nothing."""
        self._held.pop(listener, None)

    def status_changed(self) -> None:
        """Note that the status may have changed."""
        self._status_changed = True
        self._flag.wake()

    def queue_changed(self) -> None:
        """Note that a lane's line may have moved."""
        self._queue_changed = True
        self._flag.wake()

    def waiting_changed(self) -> None:
        """Note that the set of waiting messages may have changed."""
        self._waiting_changed = True
        self._flag.wake()

    def collections_changed(self, names: Collection[records.CollectionName]) -> None:
        """Note that the marks of the collections `names` may have moved."""
        self._collections.update(names)
        self._flag.wake()

    def every_collection_changed(self) -> None:
        """Note that the mark of any collection may have moved."""
        self._every_collection = True
        self._flag.wake()

    async def run(self, parts: SignalParts) -> Failure:
        """Tell listeners of each change until a store fails, and give its failure."""
        while True:
            await self._flag.wait()
            self._flag.clear()
            failed = await self._tell(parts)
            if failed is not None:
                return failed

    async def _tell(self, parts: SignalParts) -> Failure | None:
        # Each mark goes down before its gathering, so a change during the
        # gathering raises it again, and the next turn gathers once more.
        # With no listener nothing is gathered: one that joins is given
        # everything as it is then.
        if not self._held:
            self._queue_changed = self._status_changed = False
            self._waiting_changed = self._every_collection = False
            self._collections.clear()
            return None
        if self._queue_changed:
            self._queue_changed = False
            self._tell_ahead(parts.ahead())
        if self._status_changed:
            self._status_changed = False
            status = await parts.status()
            if isinstance(status, Failure):
                return status
            self._tell_status(status)
        if self._waiting_changed:
            self._waiting_changed = False
            waiting = await parts.waiting()
            if isinstance(waiting, Failure):
                return waiting
            self._tell_waiting(waiting)
        return await self._tell_collections(parts)

    async def _tell_collections(self, parts: SignalParts) -> Failure | None:
        # Only collections with a mark are gathered: one whose capability is
        # not built yet has none, and raises no signal.
        names: list[records.CollectionName] = [
            name
            for name in parts.collections
            if self._every_collection or name in self._collections
        ]
        self._every_collection = False
        self._collections.clear()
        if not names:
            return None
        revs = await parts.marks(names)
        if isinstance(revs, Failure):
            return revs
        for listener, held in tuple(self._held.items()):
            for name in names:
                rev = revs[name]
                if held.revs.get(name) == rev:
                    continue
                signal = records.CollectionSignal(name=name, rev=rev)
                if _given(listener, signal):
                    held.revs[name] = rev
        return None

    def _tell_ahead(self, ahead: Mapping[str, int]) -> None:
        # A session that left the line is not told: the stream carries its
        # session's new state, which says it no longer waits.
        for listener, held in tuple(self._held.items()):
            kept = {
                session_id: count
                for session_id, count in held.ahead.items()
                if session_id in ahead
            }
            for session_id, count in sorted(ahead.items()):
                if kept.get(session_id) == count:
                    continue
                signal = records.QueueSignal(session=session_id, ahead=count)
                if _given(listener, signal):
                    kept[session_id] = count
            held.ahead = kept

    def _tell_status(self, status: records.Status) -> None:
        # The time it was gathered at differs every time, and alone is no
        # change worth a signal.
        for listener, held in tuple(self._held.items()):
            if dataclasses.replace(held.status, now=status.now) == status:
                continue
            if _given(listener, records.StatusSignal(status=status)):
                held.status = status

    def _tell_waiting(self, waiting: tuple[records.WaitingMessage, ...]) -> None:
        for listener, held in tuple(self._held.items()):
            if held.waiting == waiting:
                continue
            if _given(listener, records.WaitingSignal(messages=waiting)):
                held.waiting = waiting


def _given(listener: SignalListener, signal: records.Signal) -> bool:
    # Whether the listener took it. One it dropped stays owed to it.
    return listener(records.WatchSignalParams(signal=signal))
