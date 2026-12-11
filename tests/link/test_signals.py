"""The signal hub: each listener hears what differs from what it holds, once."""

import asyncio
import dataclasses
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from lamplighter.app.link import SignalHub
from lamplighter.app.link.signals import SignalParts
from lamplighter.core.link import status_record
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
    gathered: int = 0
    failing: bool = False

    def parts(self) -> SignalParts:
        return SignalParts(
            status=self._status, waiting=self._waiting, ahead=self._ahead
        )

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
    hub.join(hearing(found), STATUS, ())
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
    hub.join(hearing(found), STATUS, ())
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
    hub.join(hearing(found), STATUS, ())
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
    hub.join(hearing(found), STATUS, ())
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
async def test_only_the_kind_named_is_gathered(hub: SignalHub, world: World) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, ())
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
    hub.join(hearing(older), STATUS, ())
    hub.join(hearing(newer), changed, ())
    world.status = changed
    await settled()
    assert (older, newer) == ([records.StatusSignal(status=changed)], [])


@hubbed
async def test_a_listener_that_left_hears_nothing_more(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    listener = hearing(found)
    hub.join(listener, STATUS, ())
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
    hub.join(hearing(found), STATUS, ())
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
        hub.join(hearing([]), STATUS, ())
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
    assert world.gathered == 0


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

    hub.join(listener, STATUS, ())
    world.status = dataclasses.replace(STATUS, results_waiting=1)
    world.waiting = (made_waiting("n1"),)
    world.ahead = {"sess-a": 0}
    await settled()
    assert found == []
    taking[0] = True
    hub.gather_all()
    await settled()
    assert found == [
        records.QueueSignal(session="sess-a", ahead=0),
        records.StatusSignal(status=world.status),
        records.WaitingSignal(messages=world.waiting),
    ]


@hubbed
async def test_a_session_back_in_line_is_told_its_place_again(
    hub: SignalHub, world: World
) -> None:
    found: list[records.Signal] = []
    hub.join(hearing(found), STATUS, ())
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
