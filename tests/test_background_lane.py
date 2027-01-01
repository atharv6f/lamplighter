"""The background lane: a job never keeps a chat waiting, and your reply is a chat's."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.core.job_runs import job_inbound
from lamplighter.core.rehearsals import shadow_inbound
from lamplighter.core.session_lanes import (
    BACKGROUND_LANE,
    CHAT_LANE,
    CODE_LANE,
    HANDED_LANE,
    LANES,
    Lane,
    job_lane_of,
    lane_of,
)
from lamplighter.ports import (
    RUN_STARTED,
    Clock,
    Entry,
    Event,
    Failure,
    PutBack,
    WorkspaceAsk,
    to_plain,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.rollout_kit import SECOND as CANDIDATE
from tests.run_history import SESSION, History, inbound, row, stop
from tests.test_job_runs import SESSION as JOB_SESSION
from tests.test_job_runs import row_of as job_row
from tests.test_service_worker import AT_1, AT_2, AT_3, Service, chat
from tests.undo_kit import WatchedPutBack, undoing
from tests.waiting_clock import JumpingClock, JumpingPastThreadsClock
from tests.workspace_kit import code_request

# How long a model call takes on the clock: a long job.
SLOW_S = 300.0
BRIEF = job_inbound(job_row(), None)
JOBS_AND_CHATS: tuple[Lane, ...] = (CHAT_LANE, BACKGROUND_LANE)


def slow_service() -> Service:
    clock = JumpingClock()
    slow = ModelByRequest(in_order(*[DONE] * 10), clock, SLOW_S)
    made = Service(in_memory(slow, clock), lanes=JOBS_AND_CHATS)
    # A run kept on this Mac asks the same slow model.
    made.private_deps = made.deps
    return made


def job_run() -> History:
    """A job's session with the job's run open."""
    history = History(JOB_SESSION)
    history.add("session_started", {"channel": "jobs", "conversation": "s"})
    return history.start(trigger="job")


async def job_put_in(made: Service) -> None:
    assert await made.ledger.record_tick((job_row(),), {}, ()) is None
    await made.say(BRIEF)


def test_a_chat_is_answered_while_a_job_runs() -> None:
    made = slow_service()
    clock = made.loop.clock

    async def scenario() -> None:
        await job_put_in(made)
        await made.work_until(lambda: made.readies[1].working is not None, most_s=10)

    async def then_a_chat() -> float:
        # The job is at work, and goes on once the workers run again.
        await made.say(chat("n1", "sess-chat", "telegram", AT_1))
        asked_at = clock.monotonic()
        await made.work_until(lambda: len(made.phone.sent) >= 1, most_s=3 * SLOW_S)
        return made.phone.sent_at[0] - asked_at

    asyncio.run(scenario())
    # The chat waits for its own call alone, and not for the job's as well.
    assert asyncio.run(then_a_chat()) < 2 * SLOW_S


def test_each_lane_carries_on_its_own_sessions_at_once() -> None:
    made = slow_service()
    seen: set[tuple[str | None, str | None]] = set()

    def both_at_work() -> bool:
        chats, jobs = (ready.working for ready in made.readies)
        seen.add((chats, jobs))
        return chats is not None and jobs is not None

    async def scenario() -> None:
        await job_put_in(made)
        await made.say(chat("n1", "sess-chat", "telegram", AT_1))
        await made.work_until(both_at_work)

    asyncio.run(scenario())
    assert ("sess-chat", JOB_SESSION) in seen


def test_your_message_under_a_job_s_result_is_answered_in_the_chat_lane() -> None:
    made = slow_service()
    # The lane each turn of the job's session was taken in, in order.
    lanes: list[Lane] = []

    def settled(times: int) -> bool:
        for lane, ready in zip(JOBS_AND_CHATS, made.readies, strict=True):
            if ready.working is not None and lanes[-1:] != [lane]:
                lanes.append(lane)
        return len(made.settled) == times

    async def scenario() -> tuple[Event, ...]:
        await job_put_in(made)
        await made.work_until(lambda: settled(1))
        await made.say(chat("n1", JOB_SESSION, "telegram", AT_2))
        await made.work_until(lambda: settled(2))
        return await made.events(JOB_SESSION)

    events = asyncio.run(scenario())
    triggers = [e.payload["trigger"] for e in events if e.type == RUN_STARTED]
    assert triggers == ["job", "message"]
    assert lanes == [BACKGROUND_LANE, CHAT_LANE]


def test_a_job_s_session_is_background_work_while_its_run_is_the_job_s() -> None:
    brief, yours = row(1, BRIEF), row(2, inbound("m1", session=JOB_SESSION))
    assert job_lane_of((), (brief,)) == BACKGROUND_LANE
    # With nothing that starts a run, it is the job's.
    assert job_lane_of((), ()) == BACKGROUND_LANE
    # Yours joins the run the job has open, or the one its brief starts first.
    assert job_lane_of(job_run().events, (yours,)) == BACKGROUND_LANE
    assert job_lane_of((), (brief, yours)) == BACKGROUND_LANE


def test_a_job_s_session_is_a_chat_s_while_its_run_is_yours() -> None:
    yours = row(2, inbound("m1", session=JOB_SESSION))
    assert job_lane_of((), (yours,)) == CHAT_LANE
    open_run = History(JOB_SESSION).start().events
    assert job_lane_of(open_run, ()) == CHAT_LANE
    # One you took back starts nothing.
    taken = dataclasses.replace(yours, taken_back=True)
    assert job_lane_of((), (taken,)) == BACKGROUND_LANE


def test_an_undo_of_a_job_s_work_is_finished_in_the_chat_lane() -> None:
    history = job_run()
    history.answered()
    plan = {"sha256": "a" * 64, "size": 2, "media_type": "application/json"}
    history.add("undo_planned", {"plan": plan, "plan_hash": "b" * 64})
    assert job_lane_of(history.events, ()) == CHAT_LANE


def test_a_coding_job_s_session_is_the_coding_lane_s_throughout() -> None:
    ask = WorkspaceAsk("w" + "1" * 16, code_request())
    brief = dataclasses.replace(BRIEF, workspace=ask)
    assert job_lane_of((), (row(1, brief),)) == CODE_LANE
    history = History(JOB_SESSION)
    history.add("session_started", {"channel": "jobs", "conversation": "s"})
    history.run_id = "run-1"
    history.add("run_started", {"trigger": "job", "asked": to_plain(ask)})
    yours = row(2, inbound("m1", session=JOB_SESSION))
    assert job_lane_of(history.events, (yours,)) == CODE_LANE


def test_a_rehearsal_is_background_work() -> None:
    brief = shadow_inbound(job_row(), CANDIDATE)
    assert lane_of((), (row(1, brief),)) == BACKGROUND_LANE
    # A stop ahead of its brief changes nothing.
    assert lane_of((), (row(1, stop("s1")), row(2, brief))) == BACKGROUND_LANE


def test_a_job_s_lane_is_told_afresh_each_time() -> None:
    made = Service(in_memory(ModelByRequest(in_order())), lanes=JOBS_AND_CHATS)
    yours = row(2, inbound("m1", session=JOB_SESSION))

    async def scenario() -> list[object]:
        assert await made.ledger.record_tick((job_row(),), {}, ()) is None
        lanes = made.session_lanes
        rows = ((row(1, BRIEF),), (yours,), ())
        return [await lanes.lane(JOB_SESSION, each) for each in rows]

    assert asyncio.run(scenario()) == [BACKGROUND_LANE, CHAT_LANE, BACKGROUND_LANE]


def test_the_lanes_go_from_the_one_you_wait_at() -> None:
    assert LANES == (CHAT_LANE, HANDED_LANE, CODE_LANE, BACKGROUND_LANE)


@dataclasses.dataclass
class SlowPutBack(WatchedPutBack):
    """An undoer that takes `SLOW_S` on the clock for each put back."""

    clock: Clock

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        await self.clock.sleep(SLOW_S)
        return await super().put_back(path, after, before)


def test_a_job_waits_for_an_undo_a_kill_cut_off(tmp_path: Path) -> None:
    # The files are put back in a thread, which on a busy machine takes longer
    # than a clock that jumps past it would leave it.
    clock = JumpingPastThreadsClock()
    undone: list[float] = []
    made_undo = undoing(
        tmp_path,
        lambda inner: SlowPutBack(
            inner, lambda _: undone.append(clock.monotonic()), clock
        ),
        ModelByRequest(in_order(*[DONE] * 10)),
        clock,
    )
    made_undo.command(lambda work: (work / "a.txt").write_text("new"))
    made_undo.saved(made_undo.plan())
    made = Service(made_undo.loop, lanes=JOBS_AND_CHATS)
    made.deps = made_undo.deps

    async def scenario() -> list[str]:
        await job_put_in(made)
        assert await made.worker_lanes().mark_unfinished() is None
        await made.work_until(lambda: len(made.settled) == 1, most_s=3 * SLOW_S)
        order = [
            (event.pos, event.type)
            for session in (SESSION, JOB_SESSION)
            for event in await made.events(session)
            if event.type in ("effects_undone", RUN_STARTED)
        ]
        return [kind for _, kind in sorted(order)][-2:]

    assert asyncio.run(scenario()) == ["effects_undone", RUN_STARTED]
    assert len(undone) == 1 and undone[0] >= SLOW_S


def test_a_message_that_comes_as_a_job_ends_is_answered_once() -> None:
    made = slow_service()

    async def scenario() -> tuple[Event, ...]:
        await job_put_in(made)
        later = asyncio.ensure_future(_say_once_settled(made))
        await made.work_until(lambda: len(made.phone.sent) == 2, most_s=5 * SLOW_S)
        await later
        return await made.events(JOB_SESSION)

    events = asyncio.run(scenario())
    assert len([e for e in events if e.type == RUN_STARTED]) == 2
    assert asyncio.run(made.loop.pending()) == ()


async def _say_once_settled(made: Service) -> None:
    while not made.settled:
        await asyncio.sleep(0)
    await made.say(chat("n1", JOB_SESSION, "telegram", AT_3))
    made.worker_lanes().wake()
