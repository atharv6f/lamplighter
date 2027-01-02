"""A chat goes first on the models of this Mac: other runs stop half way for it."""

import asyncio
import dataclasses
from collections.abc import Callable, Sequence

import pytest

from lamplighter.core.event_types import MODEL_GAVE_WAY, MODEL_REQUEST, MODEL_RESPONSE
from lamplighter.core.job_runs import job_inbound
from lamplighter.core.limits import LimitHit, first_limit_reached, near_a_limit
from lamplighter.core.right_of_way import RightOfWay
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import RUN_END, Event, OccurrenceRow, job_session_id
from tests.ladder_kit import on_this_mac
from tests.run_history import SPEC, History, stop
from tests.test_background_lane import JOB_SESSION as JOB
from tests.test_background_lane import JOBS_AND_CHATS, SLOW_S, job_put_in, slow_service
from tests.test_job_runs import row_of as job_row
from tests.test_service_worker import AT_1, Service, chat

HERE = on_this_mac(SPEC, kept_here=False)
CHAT = "sess-chat"
EARLIER = "morning-notes@2026-01-01T00:00:00Z"
# The job is half way through its first answer when you write.
HALF_WAY = SLOW_S / 2


class JobsElsewhere(Service):
    """A service whose jobs call a hosted model, beside chats on one here."""

    def job_spec(self, row: OccurrenceRow, kept_here: bool) -> RunSpec:
        super().job_spec(row, kept_here)
        return SPEC


def one_model_here(max_steps: int | None = None) -> Service:
    """Give a chat's worker and a job's, whose runs share a slow model on this Mac."""
    made = slow_service()
    made.spec = dataclasses.replace(HERE, max_steps=max_steps)
    return made


def jobs_elsewhere() -> JobsElsewhere:
    """Give chats on a slow model on this Mac, beside jobs on a hosted one."""
    made = JobsElsewhere(slow_service().loop, spec=HERE, lanes=JOBS_AND_CHATS)
    made.kept_deps = made.deps
    return made


async def written_half_way(made: Service, done: Callable[[], bool]) -> None:
    """Write in a chat with a job half way through an answer, then work until `done`."""
    clock = made.loop.clock

    async def write() -> None:
        await clock.sleep(HALF_WAY)
        await made.say(chat("n1", CHAT, "telegram", AT_1))
        made.wake_workers()

    await job_put_in(made)
    writing = asyncio.ensure_future(write())
    await made.work_until(done, most_s=5 * SLOW_S)
    await writing


async def both_done(made: Service) -> float:
    """Work until the chat and the job are done. Give how long the chat waited."""
    asked_at = made.loop.clock.monotonic() + HALF_WAY
    jobs = made.readies[1]
    await written_half_way(
        made,
        lambda: (
            bool(made.phone.sent) and not jobs.is_ready(JOB) and jobs.working is None
        ),
    )
    return made.phone.sent_at[0] - asked_at


def kinds(events: Sequence[Event]) -> list[str]:
    of_the_model = (MODEL_REQUEST, MODEL_RESPONSE, MODEL_GAVE_WAY, RUN_END)
    return [event.type for event in events if event.type in of_the_model]


def test_a_chat_takes_the_model_from_a_job_in_the_middle_of_its_answer() -> None:
    made = one_model_here()

    async def scenario() -> tuple[float, tuple[Event, ...], tuple[Event, ...]]:
        waited = await both_done(made)
        return waited, await made.events(CHAT), await made.events(JOB)

    waited, chats, job = asyncio.run(scenario())
    # Two turns of the job: it was not taken up while it could not go on.
    assert len(made.settled) == 2
    # As long as with no job: its own call, and nothing of the job's.
    assert waited == pytest.approx(SLOW_S, abs=2)
    assert kinds(chats) == [MODEL_REQUEST, MODEL_RESPONSE, RUN_END]
    # The job asked again once the chat was done, and only then.
    dropped = [MODEL_REQUEST, MODEL_GAVE_WAY]
    assert kinds(job) == [*dropped, MODEL_REQUEST, MODEL_RESPONSE, RUN_END]
    (again,) = [e for e in job if e.type == MODEL_REQUEST][1:]
    (told,) = [e for e in chats if e.type == RUN_END]
    assert again.at >= told.at


def test_a_dropped_call_is_no_step_of_the_job_s_limit() -> None:
    made = one_model_here(max_steps=1)

    async def scenario() -> tuple[Event, ...]:
        await both_done(made)
        return await made.events(JOB)

    job = asyncio.run(scenario())
    (end,) = [e for e in job if e.type == RUN_END]
    assert end.payload["reason"] == "done"


def test_a_job_on_a_model_elsewhere_goes_on_beside_a_chat() -> None:
    made = jobs_elsewhere()

    async def scenario() -> tuple[Event, ...]:
        await both_done(made)
        return await made.events(JOB)

    assert kinds(asyncio.run(scenario())) == [MODEL_REQUEST, MODEL_RESPONSE, RUN_END]


def test_a_job_on_a_model_elsewhere_asks_it_while_a_chat_has_the_one_here() -> None:
    made = jobs_elsewhere()

    async def scenario() -> tuple[Event, ...]:
        await made.say(chat("n1", CHAT, "telegram", AT_1))
        await job_put_in(made)
        await made.work_until(lambda: made.readies[1].working is not None, most_s=10)
        await made.work_until(lambda: False, most_s=HALF_WAY)
        assert not made.phone.sent
        return await made.events(JOB)

    assert kinds(asyncio.run(scenario()))[0] == MODEL_REQUEST


def test_a_stop_ends_a_job_that_waits_for_a_chat() -> None:
    made = one_model_here()
    clock = made.loop.clock

    async def write_then_stop() -> None:
        await clock.sleep(HALF_WAY)
        await made.say(chat("n1", CHAT, "telegram", AT_1))
        made.wake_workers()
        await clock.sleep(HALF_WAY)
        await made.say(stop("s1", session=JOB))
        made.wake_workers()

    async def scenario() -> tuple[Event, ...]:
        await job_put_in(made)
        writing = asyncio.ensure_future(write_then_stop())
        # It ends in its second turn, with the chat still being answered.
        await made.work_until(lambda: len(made.settled) == 2)
        await writing
        assert not made.phone.sent
        return await made.events(JOB)

    job = asyncio.run(scenario())
    (end,) = [e for e in job if e.type == RUN_END]
    assert end.payload["reason"] == "cancelled"


def test_a_job_that_gave_way_goes_on_before_one_that_was_due_earlier() -> None:
    made = one_model_here()
    jobs = made.readies[1]
    earlier = dataclasses.replace(
        job_row(),
        session_id=job_session_id(EARLIER),
        key=EARLIER,
        due_at="2026-01-01T00:00:00.000Z",
    )
    # The first job worked on once the chat is done.
    first: list[str] = []

    def picked() -> bool:
        if jobs.working is not None:
            first.append(jobs.working)
        return bool(first)

    async def scenario() -> None:
        await written_half_way(made, lambda: bool(made.phone.sent))
        assert await made.ledger.record_tick((earlier,), {}, ()) is None
        await made.say(job_inbound(earlier, None))
        await made.work_until(picked, most_s=10)

    asyncio.run(scenario())
    assert first == [JOB]


def dropped(times: int) -> RunView:
    history = History().start()
    for _ in range(times):
        history.request()
        history.add(MODEL_GAVE_WAY, {})
    view = view_of(history.events)
    assert isinstance(view, RunView), view
    return view


def test_only_calls_that_were_not_dropped_count_to_the_limits() -> None:
    spec = dataclasses.replace(SPEC, max_steps=3)
    assert (dropped(4).step, dropped(4).counted_steps) == (4, 0)
    assert first_limit_reached(dropped(4), spec) is None
    assert not near_a_limit(dropped(4), spec)
    history = History().start()
    for _ in range(3):
        history.request()
    full = view_of(history.events)
    assert isinstance(full, RunView)
    assert first_limit_reached(full, spec) == LimitHit("steps", 3, 3)


def test_a_model_s_share_begins_after_the_steps_that_counted() -> None:
    history = History().start()
    history.request()
    history.request()
    history.add(MODEL_GAVE_WAY, {})
    history.chose()
    view = view_of(history.events)
    assert isinstance(view, RunView) and view.route is not None
    assert view.route.step == 1


def test_the_models_are_freed_once_by_the_turn_that_had_them() -> None:
    freed: list[bool] = []
    way = RightOfWay(lambda: freed.append(True), lambda: False)
    way.give_back()
    assert not way.is_taken() and freed == []
    way.take()
    way.take()
    assert way.is_taken() and way.called.known()
    way.give_back()
    assert not way.is_taken() and freed == [True]
