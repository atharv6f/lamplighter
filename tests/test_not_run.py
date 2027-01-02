"""A run that cannot start until you act is told why, and the worker goes on."""

import asyncio
import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.core import NO_CONFIG, NO_CONFIG_WHY, TurnParts
from lamplighter.core.event_types import RUN_STARTED, SESSION_STARTED
from lamplighter.core.job_runs import (
    Repair,
    job_inbound,
    refusal_notice,
    repair_inbound,
    repair_refusal_notice,
)
from lamplighter.core.session_lanes import BACKGROUND_LANE, CHAT_LANE
from lamplighter.ports import (
    Event,
    Failure,
    OccurrenceRow,
    Outbound,
    not_run_out_id,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, put, scene_of
from tests.run_history import stop
from tests.test_job_runs import SESSION as JOB_SESSION
from tests.test_job_runs import row_of as job_row
from tests.test_service_worker import ASKING, AT_1, AT_2, AT_3, Service, chat
from tests.test_taken_back_lanes import TakingBack
from tests.waiting_clock import JumpingClock

_NO_CONFIG = Failure(
    kind="needs_user", effect="none", message=NO_CONFIG, source="config"
)
# How long, in real time, a worker that should end at once may take.
_REAL_BOUND_S = 10.0
_STORE_DOWN = Failure(
    kind="unavailable", effect="unknown", message="Made-up store fault.", source="t"
)


@dataclass
class _Unchosen(Service):
    """Workers whose config chooser gives `chosen` while it is set."""

    chosen: Failure | None = _NO_CONFIG

    async def run_parts(
        self, events: Sequence[Event], job: OccurrenceRow | None, kept_here: bool
    ) -> TurnParts | Failure:
        if self.chosen is not None:
            return self.chosen
        return await super().run_parts(events, job, kept_here)


def _service(taken_back: frozenset[str] = frozenset()) -> _Unchosen:
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    assert isinstance(loop.inbox, InMemoryInbox)
    loop.inbox = TakingBack(loop.inbox, set(taken_back))
    return _Unchosen(loop, lanes=(CHAT_LANE, BACKGROUND_LANE))


def _notices(made: Service) -> list[str]:
    return [out.text for out in made.phone.sent if out.kind == "notice"]


def _types(events: Sequence[Event]) -> list[str]:
    return [event.type for event in events]


def test_with_no_config_in_use_your_message_is_told_why_and_the_next_runs() -> None:
    made = _service()

    async def scenario() -> tuple[tuple[Event, ...], tuple[Event, ...]]:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.phone.sent))
        before = await made.events("sess-a")
        # Once a config is in use, the same session runs your next message.
        made.chosen = None
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: len(made.phone.sent) == 2)
        return before, await made.events("sess-a")

    before, after = asyncio.run(scenario())
    assert _notices(made) == [NO_CONFIG]
    # The message is used up with no run, so it is not tried again and
    # again: the session is started only so the row has a place.
    assert _types(before) == [SESSION_STARTED]
    assert RUN_STARTED in _types(after)
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_each_message_is_told_once_and_a_stop_with_it_gets_nothing() -> None:
    made = _service()

    async def scenario() -> None:
        await made.say(
            chat("n1", "sess-a", "telegram", AT_1),
            chat("n2", "sess-a", "telegram", AT_2),
            dataclasses.replace(stop("n3", "sess-a"), channel="telegram", sent_at=AT_3),
        )
        await made.work_until(lambda: len(made.phone.sent) == 2)
        # The worker goes round again with nothing left to tell.
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    assert _notices(made) == [NO_CONFIG, NO_CONFIG]
    assert asyncio.run(made.loop.inbox.pending()) == ()
    # The turn is over, so the session is not picked again for nothing.
    assert not made.ready.is_ready("sess-a")


def test_a_message_you_took_back_is_used_up_with_no_notice() -> None:
    made = _service(taken_back=frozenset({"n1"}))

    async def scenario() -> None:
        await made.say(
            chat("n1", "sess-a", "telegram", AT_1),
            chat("n2", "sess-a", "telegram", AT_2),
        )
        await made.work_until(lambda: bool(made.phone.sent))
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    assert _notices(made) == [NO_CONFIG]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_kill_before_the_notice_is_put_loses_neither_the_notice_nor_the_row() -> None:
    made = _service()
    enqueue = made.loop.outbox.enqueue
    failing = [_STORE_DOWN]

    async def failing_once(row: Outbound) -> Failure | None:
        if failing and row.text == NO_CONFIG:
            return failing.pop()
        return await enqueue(row)

    made.loop.outbox.enqueue = failing_once  # type: ignore[method-assign]  # see above

    async def scenario() -> Failure:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        # The store fails as the notice is put, as a kill there would leave
        # it: the worker ends, and the message is still pending.
        ended = await made.worker.run()
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure) and len(pending) == 1
        # Started again, the next worker tells you, once.
        await made.work_until(lambda: bool(made.phone.sent))
        return ended

    assert asyncio.run(scenario()) == _STORE_DOWN
    assert _notices(made) == [NO_CONFIG]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_kill_after_the_notice_and_before_the_row_is_used_up_tells_once() -> None:
    made = _service()
    message = chat("n1", "sess-a", "telegram", AT_1)

    async def scenario() -> None:
        await made.say(message)
        # The notice was put before a kill, and the row is still pending.
        pending = await made.loop.inbox.pending()
        assert not isinstance(pending, Failure)
        notice = Outbound(
            out_id=not_run_out_id("sess-a", "telegram", "n1"),
            session_id="sess-a",
            kind="notice",
            text=NO_CONFIG,
        )
        assert await made.loop.outbox.enqueue(notice) is None
        await made.work_until(lambda: bool(made.phone.sent))
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    assert _notices(made) == [NO_CONFIG]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_with_a_run_open_the_same_answer_ends_the_worker_and_leaves_the_rows() -> None:
    # A run already open keeps the config it started on, so this does not
    # happen from the rollout; a row for it may be a stop, which must reach
    # the run, so nothing is used up.
    scene = scene_of(asks(put("notes", "made-up")))
    made = _Unchosen(scene.loop, spec=ASKING, chosen=None)

    async def scenario() -> Failure:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        await made.work_until(lambda: bool(made.ready.parked) and bool(made.phone.sent))
        made.chosen = _NO_CONFIG
        await made.say(chat("n2", "sess-a", "telegram", AT_2))
        return await asyncio.wait_for(made.worker.run(), _REAL_BOUND_S)

    assert asyncio.run(scenario()) == _NO_CONFIG
    assert NO_CONFIG not in _notices(made)
    pending = asyncio.run(made.loop.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1


def test_any_other_failure_in_choosing_the_config_ends_the_worker() -> None:
    made = _service()
    made.chosen = _STORE_DOWN

    async def scenario() -> Failure:
        await made.say(chat("n1", "sess-a", "telegram", AT_1))
        return await made.worker.run()

    assert asyncio.run(scenario()) == _STORE_DOWN
    assert made.phone.sent == []
    pending = asyncio.run(made.loop.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1


# After the job's row was claimed, as your reply in its session would be.
_AFTER_CLAIM = "2026-11-26T09:10:00.000Z"


def test_a_job_s_brief_with_no_config_in_use_is_refused_and_settled() -> None:
    made = _service()
    row = job_row()

    async def scenario() -> tuple[Event, ...]:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(job_inbound(row, None))
        await made.work_until(lambda: bool(made.settled) and bool(made.phone.sent))
        # The worker goes on: a chat after it is told too.
        await made.say(chat("n1", "sess-a", "telegram", AT_2))
        await made.work_until(lambda: len(made.phone.sent) == 2)
        return await made.events(JOB_SESSION)

    events = asyncio.run(scenario())
    refused = refusal_notice(row, "no_config", NO_CONFIG_WHY)
    assert _notices(made) == [refused.text, NO_CONFIG]
    assert refused.text.endswith("not run, because " + NO_CONFIG_WHY + ".")
    rows = asyncio.run(made.loop.outbox.rows_of(JOB_SESSION))
    assert not isinstance(rows, Failure)
    assert [out.out_id for out in rows] == [refused.out_id]
    # The brief is used up with no run, and the occurrence settled after.
    assert RUN_STARTED not in _types(events)
    assert made.settled == [row]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_repair_s_brief_with_no_config_in_use_is_refused_by_its_own_notice() -> None:
    made = _service()
    row = job_row()

    async def scenario() -> None:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(repair_inbound(row, Repair(1, 7)))
        await made.work_until(lambda: bool(made.settled) and bool(made.phone.sent))

    asyncio.run(scenario())
    refused = repair_refusal_notice(row, 1, "no_config", NO_CONFIG_WHY)
    assert _notices(made) == [refused.text]
    assert "repair 1 not run" in refused.text
    rows = asyncio.run(made.loop.outbox.rows_of(JOB_SESSION))
    assert not isinstance(rows, Failure)
    assert [out.out_id for out in rows] == [refused.out_id]


def test_your_message_in_a_job_s_session_gets_the_chat_s_notice() -> None:
    made = _service()
    row = job_row()

    async def scenario() -> None:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(chat("t1", JOB_SESSION, "telegram", _AFTER_CLAIM))
        await made.work_until(lambda: bool(made.settled) and bool(made.phone.sent))
        await made.work_until(lambda: False, most_s=60)

    asyncio.run(scenario())
    # No brief of the job was waiting, so no job's notice is put.
    assert _notices(made) == [NO_CONFIG]
    assert asyncio.run(made.loop.inbox.pending()) == ()


def test_a_job_s_other_needs_user_still_ends_the_worker() -> None:
    made = _service()
    row = job_row()
    other = Failure(
        kind="needs_user", effect="none", message="Made-up ask.", source="config"
    )
    made.chosen = other

    async def scenario() -> Failure:
        assert await made.ledger.record_tick((row,), {}, ()) is None
        await made.say(job_inbound(row, None))
        return await asyncio.wait_for(made.workers[1].run(), _REAL_BOUND_S)

    assert asyncio.run(scenario()) == other
    assert made.phone.sent == []
    assert made.settled == []
    pending = asyncio.run(made.loop.inbox.pending())
    assert not isinstance(pending, Failure) and len(pending) == 1
