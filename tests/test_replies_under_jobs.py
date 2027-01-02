"""Your reply under a job's result: a chat's run in the job's session."""

import asyncio
import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass

import pytest

from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.event_types import CHAT_SENT_OUT
from lamplighter.core.job_ending import END_JOB, job_run_spec
from lamplighter.core.job_runs import Repair, job_inbound, repair_inbound
from lamplighter.core.next_move import Idle, StartRun, WakeTest, next_move
from lamplighter.core.routing import session_started, start_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import view_of
from lamplighter.core.session_lanes import BACKGROUND_LANE, CHAT_LANE, Lane
from lamplighter.core.user_message import about_of
from lamplighter.core.whose_run import is_your_run
from lamplighter.ports import (
    RUN_STARTED,
    SHADOW_CHANNEL,
    USER_MESSAGE,
    AboutThing,
    CheckRef,
    Event,
    Failure,
    Inbound,
    NewEvent,
    OccurrenceRow,
    side_log_id,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.run_history import SPEC, inbound, row, stop
from tests.test_job_runs import SESSION, row_of
from tests.test_service_worker import Service
from tests.waiting_clock import JumpingClock

BRIEF = job_inbound(row_of(), None)
REPAIR = repair_inbound(row_of(), Repair(1, 7))
REPLY = inbound("n1", "And the one before?", session=SESSION)
JOB = job_run_spec(SPEC)
YOURS = dataclasses.replace(SPEC, leaves_job_briefs=True)
NOW = "2026-11-26T09:10:00.000Z"


@dataclass
class Jobs(Service):
    """A service whose jobs run on a job's spec, as the real one's do."""

    lanes: tuple[Lane, ...] = (CHAT_LANE, BACKGROUND_LANE)

    def job_spec(self, row: OccurrenceRow, kept_here: bool) -> RunSpec:
        self.job_specs.append((row, kept_here))
        return self.kept_or_not(JOB, kept_here)


def after_the_job(row: OccurrenceRow) -> tuple[Jobs, Sequence[Event]]:
    """Run the occurrence, then reply under its result, and give what was saved."""
    made = Jobs(in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock()))

    async def scenario() -> Sequence[Event]:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(job_inbound(row, None))
        await made.work_until(lambda: len(made.settled) == 1)
        await made.say(REPLY)
        await made.work_until(lambda: len(made.settled) == 2)
        return await made.events(SESSION)

    return made, asyncio.run(scenario())


def starts(events: Sequence[Event]) -> list[Event]:
    return [event for event in events if event.type == RUN_STARTED]


def test_a_reply_under_a_job_s_result_runs_as_a_chat() -> None:
    row = row_of()
    made, events = after_the_job(row)
    first, second = starts(events)
    assert (first.payload["trigger"], second.payload["trigger"]) == ("job", "message")
    assert first.payload["config_id"] == JOB.config_id
    assert second.payload["config_id"] == SPEC.config_id
    # The job's spec was asked for once, for its own run.
    assert made.job_specs == [(row, False)]
    assert made.specs == [False]
    model = made.loop.deps.models["made-up"]
    assert isinstance(model, ModelByRequest)
    tools = [{tool.name for tool in request.tools} for request in model.requests]
    assert END_JOB in tools[0]
    assert END_JOB not in tools[-1]


def test_a_reply_is_about_the_job_whose_session_it_is_in() -> None:
    _, events = after_the_job(row_of())
    said = [event.payload for event in events if event.type == USER_MESSAGE]
    abouts = [about_of(payload) for payload in said]
    assert abouts == [None, AboutThing("job", "morning-notes")]


def test_the_session_s_job_is_known_with_a_run_open_and_with_none() -> None:
    _, events = after_the_job(row_of())
    for until in (starts(events)[-1].seq, events[-1].seq):
        view = view_of(events[:until])
        assert not isinstance(view, Failure)
        assert view.session_job == "morning-notes"


def about_when_started(began: Inbound, first: Inbound) -> AboutThing | None:
    """Give what the message that starts a run is about, once it is saved.

    `began` is the row that began the session, which was used up with no run.
    """

    async def scenario() -> Sequence[Event]:
        loop = in_memory(ModelByRequest(in_order(DONE)), JumpingClock())
        opened = session_started(began, NOW, "auto")
        assert not isinstance(await loop.log.append(SESSION, [opened], 0), Failure)
        view = view_of(await loop.events(SESSION))
        assert not isinstance(view, Failure)
        rows = [row(1, first)]
        assert await start_run(SESSION, view, rows, False, SPEC, loop.deps) is None
        return await loop.events(SESSION)

    saved = asyncio.run(scenario())[-1]
    assert saved.type == USER_MESSAGE
    return about_of(saved.payload)


def test_only_a_reply_in_a_job_s_own_session_gets_the_job() -> None:
    this = AboutThing("job", "morning-notes")
    another = AboutThing("job", "another-job")
    # The brief never ran, so nothing else in the session names the job.
    assert about_when_started(BRIEF, REPLY) == this
    assert about_when_started(BRIEF, BRIEF) is None
    assert about_when_started(REPLY, inbound("n2", session=SESSION)) is None
    rehearsal = dataclasses.replace(BRIEF, channel=SHADOW_CHANNEL)
    assert about_when_started(rehearsal, REPLY) is None
    about_another = dataclasses.replace(REPLY, about=another)
    assert about_when_started(BRIEF, about_another) == another


def test_a_reply_under_a_job_kept_here_is_kept_here() -> None:
    kept = row_of("kept_here = true", 'channel = "terminal"')
    made, events = after_the_job(kept)
    assert made.specs == [True]
    assert [each.payload["kept_here"] for each in starts(events)] == [True, True]


@pytest.mark.parametrize("sent_out", [False, True])
def test_a_reply_under_a_job_that_never_ran_is_kept_until_you_send_it_out(
    sent_out: bool,
) -> None:
    kept = row_of("kept_here = true", 'channel = "terminal"')
    made = Jobs(in_memory(ModelByRequest(in_order(DONE)), JumpingClock()))

    async def scenario() -> None:
        assert await made.ledger.record_tick((kept,), {}, ()) is None
        if sent_out:
            said = NewEvent(CHAT_SENT_OUT, 1, {"session": SESSION}, NOW)
            side = side_log_id(SESSION)
            assert not isinstance(await made.loop.log.append(side, [said], 0), Failure)
        await made.say(REPLY)
        await made.work_until(lambda: bool(made.specs))

    asyncio.run(scenario())
    assert made.specs[0] is not sent_out


@pytest.mark.parametrize(
    ("waiting", "yours"),
    [
        ((), False),
        ((BRIEF,), False),
        ((REPLY,), True),
        ((BRIEF, REPLY), False),
        ((REPLY, REPAIR), True),
        ((stop("s1", SESSION), REPLY), True),
        ((stop("s1", SESSION), REPAIR), False),
    ],
)
def test_the_oldest_message_says_whose_the_next_run_is(
    waiting: tuple[Inbound, ...], yours: bool
) -> None:
    assert is_your_run((), waiting) is yours


@pytest.mark.parametrize(("trigger", "yours"), [("job", False), ("message", True)])
def test_what_started_the_open_run_says_whose_it_is(trigger: str, yours: bool) -> None:
    _, events = after_the_job(row_of())
    opened = next(e for e in events if e.payload.get("trigger") == trigger)
    until_then = [event for event in events if event.seq <= opened.seq]
    # A message that came since joins the open run, and changes nothing.
    assert is_your_run(until_then, (REPLY,)) is yours
    assert is_your_run(until_then, (REPAIR,)) is yours


def moved(first: Inbound, spec: RunSpec) -> object:
    view = view_of(())
    assert not isinstance(view, Failure)
    return next_move(view, [row(1, first)], spec, {}, NOW, NONE_REACHED, frozenset())


def test_a_turn_starts_only_the_runs_its_spec_is_for() -> None:
    # As when the row that was first when the turn was picked is used up.
    assert moved(REPLY, JOB) == Idle()
    assert moved(BRIEF, YOURS) == Idle()
    assert isinstance(moved(BRIEF, JOB), StartRun)
    assert isinstance(moved(REPLY, YOURS), StartRun)


def test_a_job_s_wake_test_is_left_for_the_job_s_own_turn() -> None:
    wake = CheckRef("notes-new", "b" * 64)
    assert isinstance(moved(BRIEF, dataclasses.replace(JOB, wake=wake)), WakeTest)
    assert moved(BRIEF, dataclasses.replace(YOURS, wake=wake)) == Idle()
