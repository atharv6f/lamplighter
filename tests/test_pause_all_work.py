"""Pausing all work: other runs stop before their next step, and chats go on."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters import MadeUpWorld
from lamplighter.core.event_types import (
    APPROVAL_ANSWERED,
    APPROVAL_EXPIRED,
    MODEL_GAVE_WAY,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.core.right_of_way import GaveWay, GivesWay, GoesFirst, RightOfWay
from lamplighter.core.run_turn import run_turn
from lamplighter.core.session_lanes import CODE_LANE
from lamplighter.core.turned import Turned
from lamplighter.ports import RUN_END, Event, Outbound, inbound_event_id, utc_text
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, Scene
from tests.run_history import SESSION, SPEC, inbound, stop
from tests.sub_run_kit import (
    PARENT_SPEC,
    PARENT_TURNS,
    POSTING_CHILD_TURNS,
    Children,
    by_run,
    child_loop,
    of_type,
    posting_tools,
)
from tests.test_background_lane import JOB_SESSION as JOB
from tests.test_background_lane import (
    JOBS_AND_CHATS,
    SLOW_S,
    job_put_in,
    slow_service,
)
from tests.test_coding_lane import SLOW_S as CODE_SLOW_S
from tests.test_coding_lane import service as coding_service
from tests.test_coding_start import coding_chat
from tests.test_job_runs import row_of as job_row
from tests.test_right_of_way import CHAT, HALF_WAY, kinds, one_model_here
from tests.test_service_worker import AT_1, AT_2, Service, asking_service, chat
from tests.waiting_clock import JumpingClock

# Longer than a question stays open.
PAST_THE_END_S = 2_000.0


async def pause(made: Service, on: bool = True) -> None:
    """Pause all work, or resume it, as the service does once it is saved."""
    made.paused = on
    made.way.look_at_pause()


async def paused_half_way(made: Service, most_s: float) -> None:
    """Pause with the job half through its answer, and work on for `most_s`."""

    async def then_pause() -> None:
        await made.loop.clock.sleep(HALF_WAY)
        await pause(made)

    await job_put_in(made)
    pausing = asyncio.ensure_future(then_pause())
    await made.work_until(lambda: False, most_s=most_s)
    await pausing


def test_a_call_of_a_model_here_is_dropped_and_asked_again_after_your_resume() -> None:
    made = one_model_here()

    async def scenario() -> tuple[tuple[Event, ...], tuple[Event, ...]]:
        await paused_half_way(made, most_s=5 * SLOW_S)
        while_paused = await made.events(JOB)
        await pause(made, on=False)
        await made.work_until(lambda: len(made.settled) == 2)
        return while_paused, await made.events(JOB)

    while_paused, after = asyncio.run(scenario())
    dropped = [MODEL_REQUEST, MODEL_GAVE_WAY]
    assert kinds(while_paused) == dropped
    assert kinds(after) == [*dropped, MODEL_REQUEST, MODEL_RESPONSE, RUN_END]


def test_a_call_of_a_hosted_model_is_let_finish_and_its_reply_saved() -> None:
    made = slow_service()

    async def scenario() -> tuple[tuple[Event, ...], tuple[Event, ...]]:
        await paused_half_way(made, most_s=3 * SLOW_S)
        while_paused = await made.events(JOB)
        await pause(made, on=False)
        await made.work_until(lambda: len(made.settled) == 2)
        return while_paused, await made.events(JOB)

    while_paused, after = asyncio.run(scenario())
    # The look at its reply is the next step, which waits.
    assert kinds(while_paused) == [MODEL_REQUEST, MODEL_RESPONSE]
    assert kinds(after) == [MODEL_REQUEST, MODEL_RESPONSE, RUN_END]


def test_a_chat_is_answered_while_all_other_work_is_paused() -> None:
    made = one_model_here()

    async def scenario() -> tuple[Event, ...]:
        await pause(made)
        await job_put_in(made)
        await made.say(chat("n1", CHAT, "telegram", AT_1))
        await made.work_until(lambda: bool(made.phone.sent))
        await made.work_until(lambda: False, most_s=3 * SLOW_S)
        return await made.events(JOB)

    # The job's brief waits in the inbox, and no run of it began.
    assert asyncio.run(scenario()) == ()
    assert [sent.text for sent in made.phone.sent] == ["Done."]


def test_a_stop_ends_a_job_that_is_paused() -> None:
    made = one_model_here()

    async def scenario() -> tuple[Event, ...]:
        await paused_half_way(made, most_s=2 * SLOW_S)
        await made.say(stop("s1", session=JOB))
        await made.work_until(lambda: len(made.settled) == 2)
        return await made.events(JOB)

    (end,) = [e for e in asyncio.run(scenario()) if e.type == RUN_END]
    assert end.payload["reason"] == "cancelled"


async def never() -> bool:
    return False


def test_a_run_that_is_paused_gives_way_until_you_resume_and_a_chat_s_never() -> None:
    way = RightOfWay(lambda: None, lambda: True)

    async def turned(goes: GivesWay | GoesFirst) -> tuple[Turned, tuple[Event, ...]]:
        loop = in_memory(ModelByRequest(in_order(DONE)))
        await loop.inbox.accept(inbound("m1"))
        found = await run_turn(SESSION, SPEC, dataclasses.replace(loop.deps, way=goes))
        return found, await loop.events(SESSION)

    held, nothing = asyncio.run(turned(GivesWay(way)))
    assert (held, nothing) == (GaveWay(SESSION, "you_resume"), ())
    answered, _ = asyncio.run(turned(GoesFirst(way, never)))
    assert not isinstance(answered, GaveWay)


def test_a_pause_calls_back_a_call_of_a_model_here_and_wakes_the_workers() -> None:
    paused: list[bool] = []
    woken: list[bool] = []
    way = RightOfWay(lambda: woken.append(True), lambda: bool(paused))
    assert not way.called.known()
    paused.append(True)
    way.look_at_pause()
    assert way.called.known() and len(woken) == 1
    # A chat's turn that ends meanwhile does not let the paused call go on.
    way.take()
    way.give_back()
    assert way.called.known()
    paused.clear()
    way.look_at_pause()
    assert not way.called.known() and len(woken) == 3


def test_a_message_you_changed_waits_with_the_run_it_would_start(
    tmp_path: Path,
) -> None:
    # Sent in place of an earlier one, it ends an open run. None is open here.
    made = coding_service(tmp_path, (CODE_LANE,))
    edited = dataclasses.replace(
        chat("n2", "sess-a", "telegram", AT_2),
        replaces=inbound_event_id("telegram", "n1"),
    )

    async def scenario() -> int:
        await made.say(coding_chat("n1", "sess-a"))
        await made.work_until(lambda: bool(made.phone.sent))
        await pause(made)
        turns = len(made.specs)
        await made.say(edited)
        await made.work_until(lambda: False, most_s=CODE_SLOW_S)
        # One turn finds that it must wait. A worker that takes another at
        # each pick would go round without a rest.
        assert len(made.specs) == turns + 1
        assert [r.inbound.native_id for r in await made.loop.pending()] == ["n2"]
        await pause(made, on=False)
        await made.work_until(lambda: len(made.phone.sent) == 2)
        return len(await made.loop.pending())

    assert asyncio.run(scenario()) == 0


def test_a_stop_on_the_job_s_channel_finds_a_job_that_is_paused() -> None:
    made = one_model_here()

    async def scenario() -> tuple[str, ...]:
        await paused_half_way(made, most_s=2 * SLOW_S)
        return made.worker_lanes().working_for(job_row().deliver_to)

    assert asyncio.run(scenario()) == (JOB,)
    assert made.worker_lanes().working_for("mac") == ()


def test_a_job_paused_before_a_restart_is_found_by_a_stop_after_it() -> None:
    made = one_model_here()

    async def scenario() -> tuple[tuple[str, ...], tuple[Event, ...]]:
        await paused_half_way(made, most_s=2 * SLOW_S)
        # The workers begin anew on the same stores.
        after = dataclasses.replace(made)
        assert await after.ledger.record_tick((job_row(),), {}, ()) is None
        for worker in after.workers:
            assert await worker.mark_unfinished() is None
        await after.work_until(lambda: False, most_s=60)
        found = after.worker_lanes().working_for(job_row().deliver_to)
        await after.say(stop("s1", session=JOB))
        await after.work_until(lambda: False, most_s=SLOW_S)
        return found, await after.events(JOB)

    found, events = asyncio.run(scenario())
    assert found == (JOB,)
    (end,) = [e for e in events if e.type == RUN_END]
    assert end.payload["reason"] == "cancelled"


async def asked_by_a_job(made: Service) -> Outbound:
    """Put the job in, and work until its question is open. Then pause."""
    await job_put_in(made)
    await made.work_until(lambda: made.questions.of(JOB) is not None, most_s=60)
    question = made.questions.of(JOB)
    assert question is not None and question.approval is not None
    await pause(made)
    return question


def asking_job() -> tuple[Service, Scene]:
    made, scene = asking_service(JumpingClock())
    return dataclasses.replace(made, lanes=JOBS_AND_CHATS), scene


@pytest.mark.parametrize("restarted", [False, True])
def test_your_yes_is_saved_while_paused_and_runs_the_call_once_you_resume(
    restarted: bool,
) -> None:
    made, scene = asking_job()

    async def scenario(made: Service) -> None:
        question = await asked_by_a_job(made)
        assert question.approval is not None
        if restarted:
            # The workers begin anew on the same stores.
            made = dataclasses.replace(made)
            assert await made.ledger.record_tick((job_row(),), {}, ()) is None
            assert await made.worker_lanes().mark_unfinished() is None
            await made.work_until(lambda: False, most_s=60)
            assert made.questions.of(JOB) is not None
        pressed = dataclasses.replace(
            chat("p1", JOB, "telegram", utc_text(made.loop.clock.now())),
            kind="approval_answer",
            approval_id=question.approval.approval_id,
            answer="yes",
        )
        await made.say(pressed)
        # Far past the question's end.
        await made.work_until(lambda: False, most_s=PAST_THE_END_S)
        assert scene.world.texts == {}
        (answered,) = of_type(await made.events(JOB), APPROVAL_ANSWERED)
        assert answered.payload["answer"] == "yes"
        await pause(made, on=False)
        await made.work_until(lambda: bool(scene.world.texts), most_s=60)

    asyncio.run(scenario(made))
    assert scene.world.texts == {"notes": "made-up"}


def test_a_question_closes_at_its_end_while_all_work_is_paused() -> None:
    made, scene = asking_job()

    async def scenario() -> tuple[Event, ...]:
        await asked_by_a_job(made)
        await made.work_until(lambda: False, most_s=PAST_THE_END_S)
        return await made.events(JOB)

    assert len(of_type(asyncio.run(scenario()), APPROVAL_EXPIRED)) == 1
    assert scene.world.texts == {} and made.questions.of(JOB) is None


def test_your_yes_to_a_sub_run_of_a_paused_job_is_saved_and_runs_after() -> None:
    world = MadeUpWorld()
    clock = JumpingClock()
    model = ModelByRequest(by_run(PARENT_TURNS, POSTING_CHILD_TURNS))
    children = Children(tools=posting_tools(world, clock))
    loop = child_loop(in_memory(model, clock), children)
    made = Service(loop, spec=PARENT_SPEC, lanes=JOBS_AND_CHATS)

    async def scenario() -> None:
        question = await asked_by_a_job(made)
        child = question.session_id
        assert child != JOB
        await made.say(inbound("y1", "yes", session=child))
        await made.work_until(lambda: False, most_s=60)
        assert len(of_type(await made.events(child), APPROVAL_ANSWERED)) == 1
        assert world.posted == []
        await pause(made, on=False)
        await made.work_until(lambda: bool(world.posted), most_s=60)

    asyncio.run(scenario())
    assert len(world.posted) == 1
