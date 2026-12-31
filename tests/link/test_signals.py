"""The signal hub: each listener hears what differs from what it holds, once."""

import asyncio
import dataclasses
from collections.abc import Callable, Collection, Coroutine
from dataclasses import dataclass, field
from typing import Any

from lamplighter.app.link import SignalHub
from lamplighter.app.link.live_replies import LiveReply
from lamplighter.app.link.live_thinking import LiveThought
from lamplighter.app.link.signals import SignalParts
from lamplighter.core.link import marked, status_record
from lamplighter.ports import Failure
from lamplighter.ports import owner_records as records
from tests.link.signal_samples import hearing, made_waiting
from tests.link.test_status_record import FACTS

STATUS = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
MADE_UP_FAILURE = Failure(
    kind="unavailable", effect="none", message="made up", source="test"
)
# Every wait for the hub is bounded, so a lost signal fails the test.
WAIT_S = 5.0


@dataclass
class World:
    """What the hub gathers, which a test changes, and what each listener heard."""

    status: records.Status = STATUS
    waiting: tuple[records.WaitingMessage, ...] = ()
    ahead: dict[str, int] = field(default_factory=dict[str, int])
    # The collections with a mark in this world, and each one's mark now.
    revs: dict[records.CollectionName, str] = field(
        default_factory=dict[records.CollectionName, str]
    )
    gathered: int = 0
    # The collections each gathering of marks was asked for.
    marks_asked: list[set[records.CollectionName]] = field(
        default_factory=list[set[records.CollectionName]]
    )
    failing: bool = False
    marks_failing: bool = False
    # Each piece of long work's row now, by its id.
    operations: dict[str, records.Operation] = field(
        default_factory=dict[str, records.Operation]
    )
    operations_failing: bool = False
    # What each session's model has written so far, by session.
    writing: dict[str, LiveReply] = field(default_factory=dict[str, LiveReply])
    thinking: dict[str, LiveThought] = field(default_factory=dict[str, LiveThought])
    comments: dict[str, records.CommentWork] = field(
        default_factory=dict[str, records.CommentWork]
    )

    def parts(self) -> SignalParts:
        return SignalParts(
            status=self._status,
            waiting=self._waiting,
            ahead=self._ahead,
            # A live view: the collections with a mark are the world's own.
            collections=self.revs.keys(),
            marks=self._marks,
            running=self._running,
            operation=self._operation,
            writing=lambda: dict(self.writing),
            thinking=lambda: dict(self.thinking),
            comments=lambda: dict(self.comments),
        )

    def set_marks(self, revs: dict[records.CollectionName, str]) -> None:
        # In place, so the hub's view of the collections follows.
        self.revs.clear()
        self.revs.update(revs)

    async def _marks(
        self, names: Collection[records.CollectionName]
    ) -> dict[str, str] | Failure:
        self.marks_asked.append(set(names))
        await asyncio.sleep(0)
        if self.marks_failing:
            return MADE_UP_FAILURE
        return {name: self.revs[name] for name in names}

    async def _status(self) -> records.Status | Failure:
        # The status is read before the gathering yields, as a store's
        # read would be, so a change during the yield is not in it.
        self.gathered += 1
        status = self.status
        await asyncio.sleep(0)
        return MADE_UP_FAILURE if self.failing else status

    async def _waiting(self) -> tuple[records.WaitingMessage, ...] | Failure:
        await asyncio.sleep(0)
        return self.waiting

    def _ahead(self) -> dict[str, int]:
        return dict(self.ahead)

    def _running(self) -> tuple[str, ...]:
        return tuple(
            operation.id
            for operation in self.operations.values()
            if operation.state == "running"
        )

    async def _operation(self, operation_id: str) -> records.Operation | None | Failure:
        await asyncio.sleep(0)
        if self.operations_failing:
            return MADE_UP_FAILURE
        return self.operations.get(operation_id)


def hubbed(
    test: Callable[[SignalHub, World], Coroutine[Any, Any, None]],
) -> Callable[[], None]:
    """Run a test with a hub whose task runs over a world, then stop the task."""

    def run() -> None:
        async def scene() -> None:
            hub, world = SignalHub(), World()
            running = asyncio.ensure_future(hub.run(world.parts()))
            try:
                await test(hub, world)
            finally:
                running.cancel()
                await asyncio.gather(running, return_exceptions=True)

        asyncio.run(scene())

    run.__name__ = test.__name__
    return run


async def settled() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


@hubbed
async def test_a_listener_that_holds_what_is_true_hears_nothing(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    await settled()
    assert found == []


@hubbed
async def test_a_listener_hears_what_changed_since_its_snapshot(
    hub: SignalHub, world: World
) -> None:
    world.status = dataclasses.replace(STATUS, results_waiting=2)
    world.waiting = (made_waiting("n1"),)
    world.ahead = {"sess-b": 1, "sess-a": 0}
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    await settled()
    # Each place in line is new to it, in session order.
    assert found == [
        records.QueueSignal(session="sess-a", ahead=0),
        records.QueueSignal(session="sess-b", ahead=1),
        records.StatusSignal(status=world.status),
        records.WaitingSignal(messages=world.waiting),
    ]


@hubbed
async def test_each_kind_is_told_only_when_it_differs(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    world.ahead = {"sess-a": 0, "sess-b": 1}
    await settled()
    found.clear()
    # Only the time it was gathered at differs: no change.
    world.status = dataclasses.replace(STATUS, now="2026-12-01T09:30:00.000Z")
    world.ahead = {"sess-a": 0, "sess-b": 2}
    hub.status_changed()
    hub.queue_changed()
    hub.waiting_changed()
    await settled()
    assert found == [records.QueueSignal(session="sess-b", ahead=2)]


@hubbed
async def test_the_waiting_set_comes_whole_each_time_it_changes(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    first, second = made_waiting("n1"), made_waiting("n2")
    for now in ((first,), (first, second), (second,)):
        world.waiting = now
        hub.waiting_changed()
        await settled()
    assert found == [
        records.WaitingSignal(messages=(first,)),
        records.WaitingSignal(messages=(first, second)),
        records.WaitingSignal(messages=(second,)),
    ]


@hubbed
async def test_a_change_of_the_inbox_gathers_the_waiting_set_and_the_attention(
    hub: SignalHub, world: World
) -> None:
    # Safe mode lists each message it keeps as needing you.
    world.set_marks({"settings": "s1", "attention": "a1"})
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {**world.revs})
    await settled()
    world.marks_asked.clear()
    world.waiting = (made_waiting("n1"),)
    world.set_marks({"settings": "s1", "attention": "a2"})
    hub.inbox_changed()
    await settled()
    assert world.marks_asked == [{"attention"}]
    assert found == [
        records.WaitingSignal(messages=(made_waiting("n1"),)),
        records.CollectionSignal(name="attention", rev="a2"),
    ]


@hubbed
async def test_only_the_kind_named_is_gathered(hub: SignalHub, world: World) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    await settled()
    gathered = world.gathered
    world.status = dataclasses.replace(STATUS, results_waiting=3)
    hub.waiting_changed()
    await settled()
    assert (world.gathered, found) == (gathered, [])


@hubbed
async def test_each_listener_hears_what_differs_from_what_it_holds(
    hub: SignalHub, world: World
) -> None:
    older: list[records.Signal] = []
    newer: list[records.Signal] = []
    changed = dataclasses.replace(STATUS, results_waiting=1)
    hub.join(hearing(older), STATUS, (), {})
    hub.join(hearing(newer), changed, (), {})
    world.status = changed
    await settled()
    assert (older, newer) == ([records.StatusSignal(status=changed)], [])


@hubbed
async def test_a_listener_that_left_hears_nothing_more(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    listener = hearing(found)
    hub.join(listener, STATUS, (), {})
    await settled()
    hub.leave(listener)
    hub.leave(listener)
    world.status = dataclasses.replace(STATUS, results_waiting=1)
    hub.status_changed()
    await settled()
    assert found == []


@hubbed
async def test_a_change_while_the_status_is_gathered_is_gathered_again(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    await settled()
    later = dataclasses.replace(STATUS, results_waiting=4)
    hub.status_changed()
    # One yield lets the hub's task begin its gathering, which reads the
    # old status and yields too. The status changes, and its caller says
    # so, while that gathering is still open.
    await asyncio.sleep(0)
    assert world.gathered == 2
    world.status = later
    hub.status_changed()
    await settled()
    assert found[-1:] == [records.StatusSignal(status=later)]


def test_the_hub_ends_on_a_failed_gathering() -> None:
    world = World(failing=True)
    hub = SignalHub()

    async def scene() -> Failure:
        running = asyncio.ensure_future(hub.run(world.parts()))
        hub.join(hearing([]), STATUS, (), {})
        return await asyncio.wait_for(running, WAIT_S)

    assert asyncio.run(scene()) == MADE_UP_FAILURE


def test_nothing_is_gathered_while_no_one_listens() -> None:
    world = World(failing=True)
    hub = SignalHub()

    async def scene() -> bool:
        running = asyncio.ensure_future(hub.run(world.parts()))
        hub.gather_all()
        for _ in range(5):
            await asyncio.sleep(0)
        ended = running.done()
        running.cancel()
        return ended

    assert asyncio.run(scene()) is False
    assert (world.gathered, world.marks_asked) == (0, [])


@hubbed
async def test_a_listener_hears_each_mark_that_differs_from_its_snapshot(
    hub: SignalHub, world: World
) -> None:
    world.set_marks({"settings": "s1", "attention": "a2"})
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {"settings": "s1", "attention": "a1"})
    await settled()
    assert found == [records.CollectionSignal(name="attention", rev="a2")]


@hubbed
async def test_a_mark_is_told_once_until_it_moves_again(
    hub: SignalHub, world: World
) -> None:
    world.set_marks({"settings": "s1"})
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {"settings": "s1"})
    for rev in ("s2", "s2", "s3"):
        world.set_marks({"settings": rev})
        hub.every_collection_changed()
        await settled()
    assert found == [
        records.CollectionSignal(name="settings", rev="s2"),
        records.CollectionSignal(name="settings", rev="s3"),
    ]


@hubbed
async def test_only_the_collections_named_that_have_a_mark_are_gathered(
    hub: SignalHub, world: World
) -> None:
    world.set_marks({"settings": "s1", "attention": "a1", "operations": "o1"})
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {**world.revs})
    await settled()
    world.marks_asked.clear()
    world.set_marks({"settings": "s2", "attention": "a2", "operations": "o1"})
    # The world has no mark for jobs, so it is never asked for.
    hub.collections_changed(["attention", "jobs"])
    await settled()
    assert world.marks_asked == [{"attention"}]
    assert found == [records.CollectionSignal(name="attention", rev="a2")]
    hub.every_collection_changed()
    await settled()
    assert world.marks_asked[-1] == {"attention", "settings", "operations"}
    assert found[-1:] == [records.CollectionSignal(name="settings", rev="s2")]


def test_the_hub_ends_on_a_failed_gathering_of_marks() -> None:
    world = World(marks_failing=True, revs={"settings": "s1"})
    hub = SignalHub()

    async def scene() -> Failure:
        running = asyncio.ensure_future(hub.run(world.parts()))
        hub.join(hearing([]), STATUS, (), {})
        return await asyncio.wait_for(running, WAIT_S)

    assert asyncio.run(scene()) == MADE_UP_FAILURE


@hubbed
async def test_a_signal_a_listener_dropped_is_given_at_the_next_gathering(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    taking = [False]

    def listener(message: records.WatchSignalParams) -> bool:
        if taking[0]:
            found.append(message.signal)
        return taking[0]

    hub.join(listener, STATUS, (), {"settings": "s1"})
    world.status = dataclasses.replace(STATUS, results_waiting=1)
    world.waiting = (made_waiting("n1"),)
    world.ahead = {"sess-a": 0}
    world.set_marks({"settings": "s2"})
    await settled()
    assert found == []
    taking[0] = True
    hub.gather_all()
    await settled()
    assert found == [
        records.QueueSignal(session="sess-a", ahead=0),
        records.StatusSignal(status=world.status),
        records.WaitingSignal(messages=world.waiting),
        records.CollectionSignal(name="settings", rev="s2"),
    ]


@hubbed
async def test_a_session_back_in_line_is_told_its_place_again(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    world.ahead = {"sess-a": 0, "sess-b": 1}
    await settled()
    found.clear()
    # The session leaves the line, which its own state says, and comes
    # back to the same place.
    for line in ({"sess-a": 0}, {"sess-a": 0, "sess-b": 1}):
        world.ahead = line
        hub.queue_changed()
        await settled()
    assert found == [records.QueueSignal(session="sess-b", ahead=1)]


def made_operation(
    operation_id: str, state: records.OperationState = "running", done: int = 0
) -> records.Operation:
    """Give a made-up piece of long work as its row now shows it."""
    return records.Operation(
        id=operation_id,
        started_by="memory.test",
        state=state,
        started_at="2026-12-01T09:00:00.000Z",
        ended_at=None if state == "running" else "2026-12-01T09:05:00.000Z",
        done=done,
        of=4,
    )


def told_operations(found: list[records.Signal]) -> list[records.Operation]:
    return [
        signal.operation
        for signal in found
        if isinstance(signal, records.OperationSignal)
    ]


@hubbed
async def test_work_that_moved_is_told_once_to_every_listener(
    hub: SignalHub, world: World
) -> None:
    first: list[records.Signal] = []
    second: list[records.Signal] = []
    hub.join(hearing(first), STATUS, (), {})
    hub.join(hearing(second), STATUS, (), {})
    await settled()
    world.operations["op-1"] = made_operation("op-1", done=1)
    hub.operation_moved("op-1")
    await settled()
    # Told again with no change since: nothing.
    hub.operation_moved("op-1")
    await settled()
    assert (
        told_operations(first) == told_operations(second) == [world.operations["op-1"]]
    )


@hubbed
async def test_a_listener_that_joins_hears_every_running_piece_of_work(
    hub: SignalHub, world: World
) -> None:
    world.operations["op-1"] = made_operation("op-1", done=2)
    world.operations["op-2"] = made_operation("op-2", state="done")
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    await settled()
    # Ended work is in the list, which its collection's mark covers.
    assert told_operations(found) == [world.operations["op-1"]]


@hubbed
async def test_work_that_ended_is_told_and_then_let_go(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    world.operations["op-1"] = made_operation("op-1")
    hub.operation_moved("op-1")
    await settled()
    world.operations["op-1"] = made_operation("op-1", state="done", done=4)
    hub.operation_moved("op-1")
    await settled()
    assert [op.state for op in told_operations(found)] == ["running", "done"]
    # A gathering of everything, as for a dropped signal, leaves it out.
    found.clear()
    hub.gather_all()
    await settled()
    assert told_operations(found) == []
    # The hub keeps nothing of it: told of it again, it gives it again.
    hub.operation_moved("op-1")
    await settled()
    assert told_operations(found) == [world.operations["op-1"]]


@hubbed
async def test_progress_a_listener_dropped_is_given_at_the_next_gathering(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    taking = [False]

    def listener(message: records.WatchSignalParams) -> bool:
        if taking[0]:
            found.append(message.signal)
        return taking[0]

    hub.join(listener, STATUS, (), {})
    world.operations["op-1"] = made_operation("op-1", done=3)
    hub.operation_moved("op-1")
    await settled()
    taking[0] = True
    hub.gather_all()
    await settled()
    assert told_operations(found) == [world.operations["op-1"]]


@hubbed
async def test_work_whose_row_is_gone_is_told_nothing(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    hub.operation_moved("op-gone")
    await settled()
    assert told_operations(found) == []
    # The hub goes on: the next piece that moves is told.
    world.operations["op-1"] = made_operation("op-1")
    hub.operation_moved("op-1")
    await settled()
    assert told_operations(found) == [world.operations["op-1"]]


def test_the_hub_ends_on_a_failed_read_of_work() -> None:
    world = World(operations_failing=True)
    hub = SignalHub()

    async def scene() -> Failure:
        running = asyncio.ensure_future(hub.run(world.parts()))
        hub.join(hearing([]), STATUS, (), {})
        hub.operation_moved("op-1")
        return await asyncio.wait_for(running, WAIT_S)

    assert asyncio.run(scene()) == MADE_UP_FAILURE


def writing_signal(session_id: str, reply: LiveReply) -> records.WritingSignal:
    return records.WritingSignal(
        session=session_id, run=reply.run, step=reply.step, text=reply.text
    )


def live(run: str, step: int, text: str) -> LiveReply:
    return LiveReply(run=run, step=step, text=marked(text, "model"))


@hubbed
async def test_a_reply_being_written_comes_whole_each_time_it_grows(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    told: list[LiveReply] = []
    for text in ("", "Made", "Made up", "Made up"):
        reply = live("run-a", 2, text)
        world.writing = {"sess-a": reply}
        hub.writing_changed()
        await settled()
        told.append(reply)
    # The same text again is no change.
    assert found == [writing_signal("sess-a", reply) for reply in told[:3]]


@hubbed
async def test_a_session_that_stopped_writing_is_forgotten_and_told_again_later(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    reply = live("run-a", 1, "Made up.")
    world.writing = {"sess-a": reply, "sess-b": reply}
    hub.join(hearing(found), STATUS, (), {})
    await settled()
    assert found == [writing_signal("sess-a", reply), writing_signal("sess-b", reply)]
    found.clear()
    # The client hides the text itself once the run's items are saved, so
    # nothing is sent when a session stops writing.
    world.writing = {"sess-b": reply}
    hub.writing_changed()
    await settled()
    assert found == []
    world.writing = {"sess-a": reply, "sess-b": reply}
    hub.writing_changed()
    await settled()
    assert found == [writing_signal("sess-a", reply)]


@hubbed
async def test_a_writing_signal_a_listener_dropped_is_given_at_the_next_gathering(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    taking = [False]

    def listener(message: records.WatchSignalParams) -> bool:
        if taking[0]:
            found.append(message.signal)
        return taking[0]

    hub.join(listener, STATUS, (), {})
    reply = live("run-a", 1, "Made up.")
    world.writing = {"sess-a": reply}
    hub.writing_changed()
    await settled()
    taking[0] = True
    hub.writing_changed()
    await settled()
    assert found == [writing_signal("sess-a", reply)]


THINKING = records.ThoughtSoFar(
    text=marked("Made up.", "model"), since="2026-12-09T22:15:04Z", until=None
)


@hubbed
async def test_what_a_model_thinks_is_told_before_what_it_writes(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, (), {})
    world.thinking = {"sess-a": LiveThought("run-a", 1, THINKING)}
    world.writing = {"sess-a": live("run-a", 1, "Up")}
    for _ in range(2):
        hub.writing_changed()
        await settled()
    # The same again is no change.
    assert found == [
        records.ThinkingSignal(
            session="sess-a", run="run-a", step=1, thinking=THINKING
        ),
        writing_signal("sess-a", live("run-a", 1, "Up")),
    ]


@hubbed
async def test_the_work_on_a_comment_is_told_and_so_is_its_end(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    taking = [True]

    def listener(message: records.WatchSignalParams) -> bool:
        if taking[0]:
            found.append(message.signal)
        return taking[0]

    hub.join(listener, STATUS, (), {})
    work = records.CommentWork(
        since=THINKING.since, thinking=THINKING, steps=("wrote_change",)
    )
    world.comments = {"c-1": work}
    hub.writing_changed()
    await settled()
    world.comments = {}
    # An end that was dropped is still owed.
    taking[0] = False
    hub.writing_changed()
    await settled()
    taking[0] = True
    for _ in range(2):
        hub.writing_changed()
        await settled()
    assert found == [
        records.CommentWorkSignal(comment="c-1", work=work),
        records.CommentWorkSignal(comment="c-1", work=None),
    ]
