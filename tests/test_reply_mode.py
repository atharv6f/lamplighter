"""Your reply under a job's result asks before changes when your chats do."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator, Sequence

import pytest

from lamplighter.core.event_types import (
    MODE_CHANGED,
    READ_VERSION,
    SESSION_NAMED,
    SESSION_STARTED,
)
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound
from lamplighter.core.mode_in_force import mode_changed
from lamplighter.core.reply_mode import ask_as_your_chats
from lamplighter.core.routing import start_run
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    RUN_STARTED,
    Event,
    Failure,
    Inbound,
    ModelEvent,
    ModelRequest,
    NewEvent,
    side_log_id,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import PermissionMode
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.run_history import AT, SPEC, inbound, row
from tests.test_job_runs import SESSION, row_of
from tests.test_replies_under_jobs import Jobs
from tests.waiting_clock import JumpingClock

SIDE = side_log_id(SESSION)
REPLY = inbound("n1", "And the one before?", session=SESSION)
BRIEF = job_inbound(row_of(), None)


def _loop(yours: PermissionMode, model: ModelByRequest | None = None) -> Loop:
    model = model or ModelByRequest(in_order(*[DONE] * 10))
    loop = in_memory(model, JumpingClock())
    return dataclasses.replace(loop, default_mode=lambda: yours)


async def _append(loop: Loop, stream: str, event: NewEvent) -> None:
    seq = len(await loop.events(stream))
    assert not isinstance(await loop.log.append(stream, (event,), seq), Failure)


async def _began(loop: Loop, channel: str, mode: PermissionMode) -> None:
    payload: JsonObject = {"channel": channel, "conversation": SESSION, "mode": mode}
    await _append(
        loop,
        SESSION,
        NewEvent(SESSION_STARTED, READ_VERSION[SESSION_STARTED], payload, AT),
    )


def _moves(events: Sequence[Event]) -> list[tuple[object, object, object]]:
    return [
        (event.payload["was"], event.payload["to"], event.payload["client"])
        for event in events
        if event.type == MODE_CHANGED
    ]


def _moved(
    channel: str, mode: PermissionMode, yours: PermissionMode
) -> list[tuple[object, object, object]]:
    """Start a session in `mode`, and give its moves once your reply starts a run."""
    loop = _loop(yours)

    async def scenario() -> Sequence[Event]:
        await _began(loop, channel, mode)
        # Twice, as when a kill came before the run was saved.
        assert await ask_as_your_chats(SESSION, REPLY, loop.deps) is None
        assert await ask_as_your_chats(SESSION, REPLY, loop.deps) is None
        return await loop.events(SIDE)

    return _moves(asyncio.run(scenario()))


@pytest.mark.parametrize(
    ("job", "yours", "moves"),
    [
        ("auto", "ask", [("auto", "ask", "terminal")]),
        ("ask", "read_only", [("ask", "read_only", "terminal")]),
        ("ask", "ask", []),
        ("ask", "auto", []),
        ("read_only", "ask", []),
    ],
)
def test_a_job_s_session_only_gets_tighter(
    job: PermissionMode, yours: PermissionMode, moves: list[object]
) -> None:
    assert _moved("jobs", job, yours) == moves


def test_a_chat_keeps_the_mode_it_began_in() -> None:
    assert _moved("terminal", "auto", "ask") == []


def test_a_mode_you_set_for_the_session_stays() -> None:
    loop = _loop("ask")

    async def scenario() -> Sequence[Event]:
        await _began(loop, "jobs", "auto")
        await _append(loop, SIDE, mode_changed(SESSION, "auto", "auto", "app", AT))
        assert await ask_as_your_chats(SESSION, REPLY, loop.deps) is None
        return await loop.events(SIDE)

    assert _moves(asyncio.run(scenario())) == [("auto", "auto", "app")]


class _SavedBetween:
    """A log in which `other` is saved to the side log just before the first save."""

    def __init__(self, loop: Loop, other: NewEvent) -> None:
        self._loop = loop
        self._other = other
        self.waits = True

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if self.waits:
            self.waits = False
            await _append(self._loop, SIDE, self._other)
        return await self._loop.log.append(session_id, events, expected_seq)

    def __getattr__(self, name: str) -> object:
        return getattr(self._loop.log, name)


@pytest.mark.parametrize(
    ("other", "moves"),
    [
        (
            mode_changed(SESSION, "auto", "read_only", "app", AT),
            [("auto", "read_only", "app")],
        ),
        (
            NewEvent(SESSION_NAMED, 1, {"session": SESSION, "name": "Notes"}, AT),
            [("auto", "ask", "terminal")],
        ),
    ],
)
def test_what_is_saved_as_the_run_starts_is_read_before_the_mode_moves(
    other: NewEvent, moves: list[object]
) -> None:
    loop = _loop("ask")
    log = _SavedBetween(loop, other)
    deps = dataclasses.replace(loop.deps, log=log)

    async def scenario() -> Sequence[Event]:
        await _began(loop, "jobs", "auto")
        assert await ask_as_your_chats(SESSION, REPLY, deps) is None
        return await loop.events(SIDE)

    assert _moves(asyncio.run(scenario())) == moves
    assert not log.waits


class _SaysDuring(ModelByRequest):
    """A model during whose second call, the job's last, you send a message.

    Its first is asked again, since it did not say how the job went.
    """

    service: Jobs | None = None

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        async for event in super().stream(request):
            yield event
        if self.service is not None and len(self.requests) == 2:
            await self.service.say(REPLY)


def _in_order(first: Sequence[Inbound], during: bool, runs: int) -> list[object]:
    """Run the job's session with these rows waiting, until `runs` runs have ended.

    Gives what started each run, and the mode where the session's moved.
    """
    model = _SaysDuring(in_order(*[DONE] * 10))
    made = Jobs(_loop("ask", model))
    model.service = made if during else None

    async def scenario() -> tuple[Sequence[Event], Sequence[Event]]:
        assert await made.ledger.record_tick((row_of(),), {}, ()) is None
        await made.say(*first)
        await made.work_until(lambda: len(made.settled) == runs)
        return await made.events(SESSION), await made.events(SIDE)

    own, side = asyncio.run(scenario())
    return [
        event.payload["trigger" if event.type == RUN_STARTED else "to"]
        for event in sorted((*own, *side), key=lambda event: event.pos)
        if event.type in (RUN_STARTED, MODE_CHANGED)
    ]


def test_a_message_sent_while_the_job_ends_starts_a_run_that_asks() -> None:
    assert _in_order((BRIEF,), during=True, runs=2) == ["job", "ask", "message"]


def test_a_message_sent_before_the_job_began_leaves_its_run_in_its_own_mode() -> None:
    assert _in_order((BRIEF, REPLY), during=False, runs=1) == ["job"]


@pytest.mark.parametrize(
    ("first", "moves"),
    [
        (repair_inbound(row_of(), Repair(1, 7)), []),
        (REPLY, [("auto", "ask", "terminal")]),
    ],
)
def test_a_repair_of_the_job_keeps_the_job_s_mode(
    first: Inbound, moves: list[object]
) -> None:
    loop = _loop("ask")

    async def scenario() -> Sequence[Event]:
        await _began(loop, "jobs", "auto")
        view = view_of(await loop.events(SESSION))
        assert not isinstance(view, Failure)
        rows = [row(1, first)]
        assert await start_run(SESSION, view, rows, False, SPEC, loop.deps) is None
        return await loop.events(SIDE)

    assert _moves(asyncio.run(scenario())) == moves
