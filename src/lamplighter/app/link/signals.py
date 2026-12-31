"""The signal hub: tells every watch of a change of state that no saved event carries.

The status, each waiting session's place in line, the set of waiting
messages, each collection's mark, each piece of long work and the text
the model is writing change with no event in the log that says so. The
parts of the service that change them call the hub's method for that
kind, which only notes it and raises a flag, since a caller may be a
lane in the middle of a turn. The hub's own task then gathers that kind
as it now is and gives each listener what differs from what it last
sent.

Every change calls its method after it happened, so a gathering begun
after the call sees it. A gathering that raced a change is followed by
another, since the flag is raised again.
"""

import dataclasses
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass, field

from lamplighter.app.link.live_replies import LiveReply
from lamplighter.app.link.live_thinking import LiveThought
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
    ones it is asked for, as they are now. `running` gives the id of each
    piece of long work running now, and `operation` gives one as it is
    now, or None once its row is gone. `writing` gives, for each session
    whose model is writing a reply now, what it has written so far, and
    `thinking` what it thinks. `comments` gives what is being done for each
    comment that is worked on now.
    """

    status: Callable[[], Awaitable[records.Status | Failure]]
    waiting: Callable[[], Awaitable[tuple[records.WaitingMessage, ...] | Failure]]
    ahead: Callable[[], Mapping[str, int]]
    collections: Collection[records.CollectionName]
    marks: Callable[
        [Collection[records.CollectionName]],
        Awaitable[Mapping[str, records.Rev] | Failure],
    ]
    running: Callable[[], Collection[str]]
    operation: Callable[[str], Awaitable[records.Operation | None | Failure]]
    writing: Callable[[], Mapping[str, LiveReply]] = dict[str, LiveReply]
    thinking: Callable[[], Mapping[str, LiveThought]] = dict[str, LiveThought]
    comments: Callable[[], Mapping[str, records.CommentWork]] = dict[
        str, records.CommentWork
    ]


@dataclass
class _Held:
    # What one listener holds of each kind, as it was last given to it.
    status: records.Status
    waiting: tuple[records.WaitingMessage, ...]
    revs: dict[str, records.Rev]
    ahead: dict[str, int] = field(default_factory=dict[str, int])
    # Only running work: an ended piece changes no more, so it is let go.
    operations: dict[str, records.Operation] = field(
        default_factory=dict[str, records.Operation]
    )
    # Only sessions whose model is writing now: a client hides a reply's
    # live text by itself once the run's saved items arrive.
    writing: dict[str, LiveReply] = field(default_factory=dict[str, LiveReply])
    thinking: dict[str, LiveThought] = field(default_factory=dict[str, LiveThought])
    comments: dict[str, records.CommentWork] = field(
        default_factory=dict[str, records.CommentWork]
    )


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
        # The pieces of long work that moved, and whether every running one
        # is to be gathered.
        self._operations: set[str] = set()
        self._every_operation = False
        self._writing_changed = False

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
        holds no place in line and no running work yet, so it is given
        every one.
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
        self._every_operation = True
        self.writing_changed()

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

    def inbox_changed(self) -> None:
        """Note that a message started or stopped waiting in the inbox.

        The waiting set changes, and so may the attention list, which has
        an entry for each message safe mode keeps.
        """
        self.waiting_changed()
        self.collections_changed(("attention",))

    def collections_changed(self, names: Collection[records.CollectionName]) -> None:
        """Note that the marks of the collections `names` may have moved."""
        self._collections.update(names)
        self._flag.wake()

    def every_collection_changed(self) -> None:
        """Note that the mark of any collection may have moved."""
        self._every_collection = True
        self._flag.wake()

    def operation_moved(self, operation_id: str) -> None:
        """Note that a piece of long work started, moved on or ended."""
        self._operations.add(operation_id)
        self._flag.wake()

    def writing_changed(self) -> None:
        """Note that what a model writes, thinks or does for a comment moved."""
        self._writing_changed = True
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
            self._every_operation = self._writing_changed = False
            self._collections.clear()
            self._operations.clear()
            return None
        if self._writing_changed:
            self._writing_changed = False
            # The thinking first: it comes before the text it led to.
            self._tell_thinking(parts.thinking())
            self._tell_writing(parts.writing())
            self._tell_comments(parts.comments())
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
        failed = await self._tell_collections(parts)
        if failed is not None:
            return failed
        return await self._tell_operations(parts)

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

    async def _tell_operations(self, parts: SignalParts) -> Failure | None:
        moved = set(self._operations)
        if self._every_operation:
            moved.update(parts.running())
        self._operations.clear()
        self._every_operation = False
        for operation_id in sorted(moved):
            operation = await parts.operation(operation_id)
            if isinstance(operation, Failure):
                return operation
            if operation is not None:
                self._tell_operation(operation)
        return None

    def _tell_operation(self, operation: records.Operation) -> None:
        for listener, held in tuple(self._held.items()):
            if held.operations.get(operation.id) == operation:
                continue
            if not _given(listener, records.OperationSignal(operation=operation)):
                continue
            if operation.state == "running":
                held.operations[operation.id] = operation
            else:
                held.operations.pop(operation.id, None)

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

    def _tell_thinking(self, thinking: Mapping[str, LiveThought]) -> None:
        # As with the text: what is saved takes its place at the client.
        for listener, held in tuple(self._held.items()):
            kept = {
                session_id: thought
                for session_id, thought in held.thinking.items()
                if session_id in thinking
            }
            for session_id, thought in sorted(thinking.items()):
                if kept.get(session_id) == thought:
                    continue
                signal = records.ThinkingSignal(
                    session=session_id,
                    run=thought.run,
                    step=thought.step,
                    thinking=thought.thinking,
                )
                if _given(listener, signal):
                    kept[session_id] = thought
            held.thinking = kept

    def _tell_comments(self, comments: Mapping[str, records.CommentWork]) -> None:
        # A comment that waits for its turn has nothing saved that says so, so
        # the end of the work is told too.
        for listener, held in tuple(self._held.items()):
            for comment_id in sorted({*held.comments, *comments}):
                work = comments.get(comment_id)
                if held.comments.get(comment_id) == work:
                    continue
                signal = records.CommentWorkSignal(comment=comment_id, work=work)
                if not _given(listener, signal):
                    continue
                if work is None:
                    del held.comments[comment_id]
                else:
                    held.comments[comment_id] = work

    def _tell_writing(self, writing: Mapping[str, LiveReply]) -> None:
        # A session whose model stopped writing is not told: its saved
        # steps or reply take the text's place at the client.
        for listener, held in tuple(self._held.items()):
            kept = {
                session_id: reply
                for session_id, reply in held.writing.items()
                if session_id in writing
            }
            for session_id, reply in sorted(writing.items()):
                if kept.get(session_id) == reply:
                    continue
                signal = records.WritingSignal(
                    session=session_id,
                    run=reply.run,
                    step=reply.step,
                    text=reply.text,
                )
                if _given(listener, signal):
                    kept[session_id] = reply
            held.writing = kept

    def _tell_waiting(self, waiting: tuple[records.WaitingMessage, ...]) -> None:
        for listener, held in tuple(self._held.items()):
            if held.waiting == waiting:
                continue
            if _given(listener, records.WaitingSignal(messages=waiting)):
                held.waiting = waiting


def _given(listener: SignalListener, signal: records.Signal) -> bool:
    # Whether the listener took it. One it dropped stays owed to it.
    return listener(records.WatchSignalParams(signal=signal))
