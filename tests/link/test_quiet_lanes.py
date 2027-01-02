"""Tests of the wait for quiet lanes: work runs with every lane held, or is refused."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.link.quiet_lanes import (
    GOING_ON,
    JUST_ENDED,
    NO_NAME,
    QUIET_WAIT_S,
    THIS_CHAT,
    QuietLanes,
)
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import Worker
from lamplighter.core.event_types import (
    READ_VERSION,
    RUN_STARTED,
    SESSION_NAMED,
    USER_MESSAGE,
)
from lamplighter.ports import (
    Failure,
    JsonObject,
    NewEvent,
    inbound_event_id,
    side_log_id,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.chat_kit import ChatBench, chat_bench, run

NAMED = "a" * 64
UNNAMED = "b" * 64


class Lane:
    """One lane's turn lock, as a worker holds it for each turn."""

    def __init__(self) -> None:
        self.turn = asyncio.Lock()

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        async with self.turn:
            return await work()


class WaitingClock(FakeClock):
    """A clock whose sleep lasts until the test says the time is up."""

    def __init__(self) -> None:
        super().__init__()
        self.up = asyncio.Event()

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        await self.up.wait()


class Lanes:
    """The three lanes, the quiet-lanes part on them, and what the work saw."""

    def __init__(self, bench: ChatBench, clock: FakeClock, working: tuple[str, ...]):
        self.bench = bench
        self.chat = Lane()
        self.code = Lane()
        self.background = Lane()
        workers = WorkerLanes(
            {
                "chat": cast(Worker, self.chat),
                "code": cast(Worker, self.code),
                "background": cast(Worker, self.background),
            }
        )
        self.quiet = QuietLanes(
            workers=lambda: workers, working=lambda: working, clock=clock
        )
        self.held_in_work: list[tuple[bool, ...]] = []

    async def work(self) -> str:
        lanes = (self.chat, self.code, self.background)
        self.held_in_work.append(tuple(lane.turn.locked() for lane in lanes))
        await asyncio.sleep(0)
        return "done"

    async def held(self, asked_about: str | None = None) -> str | Refusal | Failure:
        return await self.quiet.held(self.bench.context, self.work, asked_about)

    async def refused_beside_a_turn(self, asked_about: str | None) -> str:
        """Give what the work is told while the chat lane's turn goes on."""
        while await self.bench.context.feed.step() is True:
            pass
        async with self.chat.turn:
            refused = await self.held(asked_about)
        assert isinstance(refused, Refusal), refused
        return refused.message.text


def _lanes(
    tmp_path: Path, clock: FakeClock | None = None, working: tuple[str, ...] = ()
) -> Lanes:
    return Lanes(chat_bench(tmp_path), clock or FakeClock(), working)


def _named(bench: ChatBench, session_id: str, name: str) -> None:
    bench.started(session_id)
    at = utc_text(bench.clock.now())
    payload = {"session": session_id, "name": name}
    event = NewEvent(SESSION_NAMED, READ_VERSION[SESSION_NAMED], payload, at)
    saved = run(bench.log.append(side_log_id(session_id), [event], 0))
    assert not isinstance(saved, Failure), saved


def test_with_no_lanes_the_work_runs_at_once(tmp_path: Path) -> None:
    bench = chat_bench(tmp_path)
    clock = FakeClock()
    quiet = QuietLanes(workers=lambda: None, working=tuple, clock=clock)

    async def work() -> str:
        return "done"

    assert run(quiet.held(bench.context, work, None)) == "done"
    assert clock.slept == []


def test_the_work_runs_with_every_lane_held_then_lets_them_go(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path)

    async def scene() -> tuple[object, ...]:
        done = await lanes.held()
        each = (lanes.chat, lanes.code, lanes.background)
        return done, *(lane.turn.locked() for lane in each)

    assert run(scene()) == ("done", False, False, False)
    assert lanes.held_in_work == [(True, True, True)]


def test_a_turn_that_goes_on_too_long_refuses_and_names_the_chats(
    tmp_path: Path,
) -> None:
    # The wait is over at once on this clock, with the coding lane's turn
    # still going on.
    lanes = _lanes(tmp_path, working=(NAMED, UNNAMED))
    _named(lanes.bench, NAMED, "Made-up plan")
    lanes.bench.started(UNNAMED)

    async def scene() -> tuple[str | Refusal | Failure, bool, bool]:
        # The chats are named as the stream has them.
        while await lanes.bench.context.feed.step() is True:
            pass
        async with lanes.code.turn:
            refused = await lanes.held()
            chat_held = lanes.chat.turn.locked()
        # Let go by the turn, the lane is free for the next work.
        return refused, chat_held, await lanes.held() == "done"

    refused, chat_held, then_done = run(scene())
    assert isinstance(refused, Refusal), refused
    assert (refused.reason, refused.effect) == ("work_going_on", "none")
    chats = f'"Made-up plan", {NO_NAME}'
    assert refused.message.text == GOING_ON.format(chats=chats)
    assert lanes.held_in_work == [(True, True, True)]
    assert (chat_held, then_done) == (False, True)


def test_work_waits_for_a_job_s_turn_with_the_chats_going_on(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path)

    async def scene() -> bool:
        async with lanes.background.turn:
            refused = await lanes.held()
            assert isinstance(refused, Refusal), refused
            return lanes.chat.turn.locked()

    assert run(scene()) is False
    assert lanes.held_in_work == []


@pytest.mark.parametrize("name", [None, "Made-up plan"])
def test_the_chat_asked_about_is_this_chat(tmp_path: Path, name: str | None) -> None:
    lanes = _lanes(tmp_path, working=(NAMED,))
    if name is None:
        lanes.bench.started(NAMED)
    else:
        _named(lanes.bench, NAMED, name)
    told = run(lanes.refused_beside_a_turn(NAMED))
    assert told == GOING_ON.format(chats=THIS_CHAT)


@pytest.mark.parametrize(
    ("kept_here", "called"),
    [(False, "the job garden-notes"), (True, "a job kept on this Mac")],
)
def test_a_job_s_run_is_named_by_its_job_unless_it_is_kept_here(
    tmp_path: Path, kept_here: bool, called: str
) -> None:
    lanes = _lanes(tmp_path, working=(UNNAMED,))
    lanes.bench.started(UNNAMED)
    brief: JsonObject = {
        "text": "Made up.",
        "message_id": "m-1",
        "job_id": "garden-notes",
    }
    lanes.bench.save(
        UNNAMED, USER_MESSAGE, brief, event_id=inbound_event_id("jobs", "m-1")
    )
    lanes.bench.save(UNNAMED, RUN_STARTED, {"kept_here": kept_here}, run_id="run-1")
    told = run(lanes.refused_beside_a_turn(NAMED))
    assert told == GOING_ON.format(chats=called)


def test_a_turn_that_ends_as_the_wait_runs_out_names_no_chat(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path)

    async def scene() -> str | Refusal | Failure:
        async with lanes.chat.turn:
            return await lanes.held()

    refused = run(scene())
    assert isinstance(refused, Refusal), refused
    assert (refused.reason, refused.message.text) == ("work_going_on", JUST_ENDED)
    assert lanes.held_in_work == []


def test_a_turn_that_ends_within_the_wait_lets_the_work_run(tmp_path: Path) -> None:
    clock = WaitingClock()
    lanes = _lanes(tmp_path, clock)

    async def scene() -> str | Refusal | Failure:
        await lanes.chat.turn.acquire()
        waiting = asyncio.ensure_future(lanes.held())
        for _ in range(5):
            await asyncio.sleep(0)
        assert lanes.held_in_work == []
        lanes.chat.turn.release()
        return await waiting

    assert run(scene()) == "done"
    assert clock.slept == [QUIET_WAIT_S]
    assert lanes.held_in_work == [(True, True, True)]


def test_a_caller_that_goes_while_waiting_never_runs_the_work(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path, WaitingClock())

    async def scene() -> tuple[bool, bool]:
        await lanes.code.turn.acquire()
        waiting = asyncio.ensure_future(lanes.held())
        for _ in range(5):
            await asyncio.sleep(0)
        waiting.cancel()
        await asyncio.wait((waiting,))
        lanes.code.turn.release()
        for _ in range(5):
            await asyncio.sleep(0)
        return waiting.cancelled(), lanes.code.turn.locked() or lanes.chat.turn.locked()

    assert run(scene()) == (True, False)
    assert lanes.held_in_work == []


def test_a_bug_in_the_work_is_raised_and_the_lanes_let_go(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path)

    async def broken() -> str:
        raise ValueError("made-up bug")

    async def scene() -> tuple[str, bool]:
        try:
            await lanes.quiet.held(lanes.bench.context, broken, None)
        except ValueError as raised:
            return str(raised), lanes.chat.turn.locked() or lanes.code.turn.locked()
        raise AssertionError("the bug was hidden")

    assert run(scene()) == ("made-up bug", False)


class BrokenLane(Lane):
    """A lane with a bug that raises before it ever runs the work."""

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        raise ValueError("made-up bug in a lane")


def test_a_bug_in_the_lanes_is_raised_not_waited_out(tmp_path: Path) -> None:
    # The wait would never run out on this clock: the bug ends it.
    lanes = _lanes(tmp_path, WaitingClock())
    lanes.code = BrokenLane()
    workers = WorkerLanes(
        {"chat": cast(Worker, lanes.chat), "code": cast(Worker, lanes.code)}
    )
    lanes.quiet = dataclasses.replace(lanes.quiet, workers=lambda: workers)

    async def scene() -> str:
        try:
            await asyncio.wait_for(lanes.held(), timeout=5)
        except ValueError as raised:
            return str(raised)
        raise AssertionError("the bug was hidden")

    assert run(scene()) == "made-up bug in a lane"
    assert lanes.held_in_work == []
