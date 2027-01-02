"""Tests of the wait for turns to end: work runs with them held off, or is refused."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.link.quiet_lanes import (
    FIRST_WORDS_SHOWN,
    GOING_ON,
    JUST_ENDED,
    NO_NAME,
    QUIET_WAIT_S,
    THIS_CHAT,
    EveryTurn,
    QuietLanes,
    TurnsOfItsSession,
)
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core import Lane as LaneName
from lamplighter.core import SessionLanes, Worker
from lamplighter.core.chat_session import Wake
from lamplighter.core.event_types import (
    CHAT_SENT_OUT,
    READ_VERSION,
    RUN_STARTED,
    SESSION_NAMED,
    USER_MESSAGE,
)
from lamplighter.core.job_sessions import JobSessions
from lamplighter.ports import (
    HANDED_CHANNEL,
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
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest

NAMED = "a" * 64
UNNAMED = "b" * 64


class Lane:
    """One lane's turn lock, as a worker holds it for each turn."""

    def __init__(self) -> None:
        self.turn = asyncio.Lock()
        self.wake = Wake()

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        async with self.turn:
            return await work()


def lanes_of(**by_lane: Lane) -> WorkerLanes:
    """Give the service's lanes, with these for their workers."""
    log = in_memory(ModelByRequest(in_order())).log
    sessions = SessionLanes(log, JobSessions(InMemoryJobLedger()))
    workers: dict[LaneName, Worker] = {
        cast(LaneName, name): cast(Worker, lane) for name, lane in by_lane.items()
    }
    return WorkerLanes(workers, sessions)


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
        workers = lanes_of(chat=self.chat, code=self.code, background=self.background)
        self.workers = workers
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
        return await self.quiet.held(
            self.bench.context, self.work, EveryTurn(), asked_about
        )

    async def held_for(self, session_id: str) -> str | Refusal | Failure:
        """Do the work with only this session's turns held off."""
        return await self.quiet.held(
            self.bench.context, self.work, TurnsOfItsSession(), session_id
        )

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

    assert run(quiet.held(bench.context, work, EveryTurn(), None)) == "done"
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


def _said(
    bench: ChatBench, text: str, outside: bool = False, channel: str = "mac"
) -> None:
    bench.started(UNNAMED, channel)
    said: JsonObject = {"text": text, "message_id": "m-1", "outside": outside}
    bench.save(UNNAMED, USER_MESSAGE, said, event_id=inbound_event_id(channel, "m-1"))


@pytest.mark.parametrize(
    ("text", "called"),
    [
        ("Plan the\n  made-up trip", '"Plan the made-up trip"'),
        ("w" * FIRST_WORDS_SHOWN, f'"{"w" * FIRST_WORDS_SHOWN}"'),
        ("w" * (FIRST_WORDS_SHOWN + 1), f'"{"w" * FIRST_WORDS_SHOWN}…"'),
        ("short" + " " * 200 + "end", '"short…"'),
    ],
)
def test_a_chat_with_no_name_is_called_by_how_your_first_message_begins(
    tmp_path: Path, text: str, called: str
) -> None:
    lanes = _lanes(tmp_path, working=(UNNAMED,))
    _said(lanes.bench, text)
    told = run(lanes.refused_beside_a_turn(None))
    assert told == GOING_ON.format(chats=called)


def test_a_chat_that_began_with_words_from_outside_is_not_called_by_them(
    tmp_path: Path,
) -> None:
    lanes = _lanes(tmp_path, working=(UNNAMED,))
    _said(lanes.bench, "Made-up words of a stranger", outside=True)
    told = run(lanes.refused_beside_a_turn(None))
    assert told == GOING_ON.format(chats=NO_NAME)


def test_a_call_the_app_hands_over_is_not_called_by_the_words_it_carries(
    tmp_path: Path,
) -> None:
    # Its text names a thing, such as a document whose title came from outside.
    lanes = _lanes(tmp_path, working=(UNNAMED,))
    _said(lanes.bench, "Put a copy of made-up words in Drive", channel=HANDED_CHANNEL)
    told = run(lanes.refused_beside_a_turn(None))
    assert told == GOING_ON.format(chats=NO_NAME)


def test_words_with_a_character_that_does_not_show_are_not_repeated(
    tmp_path: Path,
) -> None:
    lanes = _lanes(tmp_path, working=(UNNAMED,))
    _said(lanes.bench, "Plan \u202eeht pirt")
    told = run(lanes.refused_beside_a_turn(None))
    assert told == GOING_ON.format(chats=NO_NAME)


@pytest.mark.parametrize("sent_out", [False, True])
def test_a_chat_ever_kept_on_this_mac_is_not_called_by_its_words(
    tmp_path: Path, sent_out: bool
) -> None:
    lanes = _lanes(tmp_path, working=(UNNAMED,))
    _said(lanes.bench, "Made-up words that stay here")
    began: JsonObject = {
        "trigger": "message",
        "attempt": 1,
        "config_id": "c" * 64,
        "code_revision": "unknown",
        "check": {"name": "made_up_check"},
        "kept_here": True,
    }
    lanes.bench.save(UNNAMED, RUN_STARTED, began, run_id="run-1")
    if sent_out:
        yes: JsonObject = {"session": UNNAMED, "client": "made-up client"}
        lanes.bench.save(side_log_id(UNNAMED), CHAT_SENT_OUT, yes)
    told = run(lanes.refused_beside_a_turn(None))
    assert told == GOING_ON.format(chats=NO_NAME)


def test_the_reason_an_act_waits_for_every_turn_comes_first(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path, working=(NAMED,))

    async def scene() -> str | Refusal | Failure:
        async with lanes.chat.turn:
            return await lanes.quiet.held(
                lanes.bench.context, lanes.work, EveryTurn("Made-up reason."), NAMED
            )

    refused = run(scene())
    assert isinstance(refused, Refusal), refused
    going_on = GOING_ON.format(chats=THIS_CHAT)
    assert refused.message.text == f"Made-up reason. {going_on}"


def test_work_for_one_session_goes_on_beside_the_turns_of_others(
    tmp_path: Path,
) -> None:
    lanes = _lanes(tmp_path, WaitingClock())

    async def scene() -> str | Refusal | Failure:
        lanes.workers.sessions.claim(UNNAMED)
        async with lanes.chat.turn, lanes.background.turn:
            return await asyncio.wait_for(lanes.held_for(NAMED), timeout=5)

    assert run(scene()) == "done"
    # Neither turn was waited for: both still went on as the work was done.
    assert lanes.held_in_work == [(True, False, True)]


def test_work_for_one_session_keeps_every_lane_off_it_then_wakes_them(
    tmp_path: Path,
) -> None:
    lanes = _lanes(tmp_path)
    sessions = lanes.workers.sessions
    carried: list[bool] = []

    async def work() -> None:
        await asyncio.sleep(0)
        carried.append(sessions.is_carried(NAMED))

    asked = lanes.quiet.held(lanes.bench.context, work, TurnsOfItsSession(), NAMED)
    assert run(asked) is None

    assert (carried, sessions.is_carried(NAMED)) == ([True], False)
    each = (lanes.chat, lanes.code, lanes.background)
    assert all(lane.wake.raised for lane in each)


def test_work_for_one_session_is_refused_while_its_own_turn_goes_on(
    tmp_path: Path,
) -> None:
    lanes = _lanes(tmp_path, working=(UNNAMED, NAMED))
    _said(lanes.bench, "Another made-up chat")
    lanes.workers.sessions.claim(NAMED)

    refused = run(lanes.held_for(NAMED))

    assert isinstance(refused, Refusal), refused
    assert refused.reason == "work_going_on"
    # The other chat is not in its way, so it isn't named.
    assert refused.message.text == GOING_ON.format(chats=THIS_CHAT)
    assert lanes.held_in_work == []
    # The turn still has its session: the wait took nothing from it.
    assert lanes.workers.sessions.is_carried(NAMED)


def test_work_for_one_session_runs_once_its_own_turn_ends(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path, WaitingClock())
    sessions = lanes.workers.sessions

    async def scene() -> str | Refusal | Failure:
        sessions.claim(NAMED)
        sessions.claim(UNNAMED)
        waiting = asyncio.ensure_future(lanes.held_for(NAMED))
        # Another session's turn that ends is not the one waited for.
        for ended in (UNNAMED, NAMED):
            for _ in range(5):
                await asyncio.sleep(0)
            assert lanes.held_in_work == []
            sessions.release(ended)
        return await asyncio.wait_for(waiting, timeout=5)

    assert run(scene()) == "done"
    assert len(lanes.held_in_work) == 1


def test_a_bug_in_work_for_one_session_lets_the_session_go(tmp_path: Path) -> None:
    lanes = _lanes(tmp_path)

    async def broken() -> str:
        raise ValueError("made-up bug")

    asked = lanes.quiet.held(lanes.bench.context, broken, TurnsOfItsSession(), NAMED)
    with pytest.raises(ValueError, match="made-up bug"):
        run(asked)
    assert not lanes.workers.sessions.is_carried(NAMED)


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
            await lanes.quiet.held(lanes.bench.context, broken, EveryTurn(), None)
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
    workers = lanes_of(chat=lanes.chat, code=lanes.code)
    lanes.quiet = dataclasses.replace(lanes.quiet, workers=lambda: workers)

    async def scene() -> str:
        try:
            await asyncio.wait_for(lanes.held(), timeout=5)
        except ValueError as raised:
            return str(raised)
        raise AssertionError("the bug was hidden")

    assert run(scene()) == "made-up bug in a lane"
    assert lanes.held_in_work == []
