"""A job's wake test before its run: nothing new skips it, all else runs it."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.day_tally import CapsReached
from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED
from lamplighter.core.job_runs import Settled, settle
from lamplighter.core.next_move import FinishRouting, StartRun, WakeTest, next_move
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    CheckRef,
    Event,
    Failure,
    NewEvent,
    WakeResult,
    inbound_event_id,
)
from tests.kill_kit import Killed
from tests.loop_kit import Loop
from tests.port_counter import CountedLog, Counter, When
from tests.run_history import AT, SESSION, SPEC, TOOLS, inbound
from tests.schedule_kit import job, jobs_file, utc
from tests.test_job_check_step import job_brief, loop_with
from tests.test_job_runs import row_of
from tests.test_run_rules import QUESTION

WAKE_HASH = "b" * 64
WAKING = dataclasses.replace(SPEC, wake=CheckRef("notes-new", WAKE_HASH))
ROW_EVENT = inbound_event_id("jobs", job_brief().native_id)


def found(result: WakeResult) -> FakeCheck:
    return FakeCheck({"notes-new": HeldCheck(WAKE_HASH, {}, {AT: result})})


def turn(loop: Loop, check: FakeCheck) -> TurnEnd | None:
    deps = dataclasses.replace(loop.deps, check=check)
    ended = asyncio.run(run_turn(SESSION, WAKING, deps))
    assert not isinstance(ended, Failure), ended
    assert ended is None or isinstance(ended, TurnEnd), ended
    return ended


def events_of(loop: Loop) -> tuple[Event, ...]:
    events = asyncio.run(loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    return events


def types(loop: Loop) -> list[str]:
    return [event.type for event in events_of(loop)]


def pending(loop: Loop) -> int:
    rows = asyncio.run(loop.inbox.pending())
    assert not isinstance(rows, Failure)
    return len(rows)


def test_nothing_new_uses_up_the_job_s_message_and_starts_no_run() -> None:
    check = found("nothing_new")
    loop = loop_with(job_brief())
    assert turn(loop, check) is None
    assert types(loop) == ["session_started", "wake_checked"]
    checked = events_of(loop)[-1]
    assert checked.event_id == ROW_EVENT
    assert checked.run_id is None
    assert checked.payload == {
        "row_event": ROW_EVENT,
        "result": "nothing_new",
        "evidence": "Made up: nothing_new for notes.",
        "test": {"name": "notes-new", "hash": WAKE_HASH},
    }
    # The row is routed to the wake check, and nothing else waits.
    assert pending(loop) == 0
    ((ref, job_id, due_at),) = check.wake_calls
    assert (ref, job_id, due_at) == (WAKING.wake, "notes", AT)
    assert check.calls == []


@pytest.mark.parametrize("result", ["wake", "unclear"])
def test_any_other_answer_starts_the_run_after_it(result: WakeResult) -> None:
    check = found(result)
    loop = loop_with(job_brief())
    ended = turn(loop, check)
    assert ended is not None and ended.reason == "done"
    kinds = types(loop)
    assert kinds[:3] == ["session_started", "wake_checked", "run_started"]
    assert kinds.count("session_started") == 1
    checked = events_of(loop)[1]
    # Its id is the log's own, so it does not use the message up.
    assert checked.event_id != ROW_EVENT
    assert checked.payload["result"] == result
    assert len(check.wake_calls) == 1
    assert pending(loop) == 0


def test_a_test_it_does_not_hold_is_unclear_and_the_job_runs() -> None:
    loop = loop_with(job_brief())
    ended = turn(loop, FakeCheck({}))
    assert ended is not None and ended.reason == "done"
    (checked,) = [event for event in events_of(loop) if event.type == "wake_checked"]
    assert checked.payload["result"] == "unclear"


def test_your_own_message_is_never_tested() -> None:
    check = found("nothing_new")
    loop = loop_with(inbound("n1", QUESTION))
    ended = turn(loop, check)
    assert ended is not None and ended.reason == "done"
    assert "wake_checked" not in types(loop)
    assert check.wake_calls == []


def test_a_spec_with_no_wake_test_starts_the_job_s_run_at_once() -> None:
    check = found("nothing_new")
    loop = loop_with(job_brief())
    deps = dataclasses.replace(loop.deps, check=check)
    ended = asyncio.run(run_turn(SESSION, SPEC, deps))
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    assert "wake_checked" not in types(loop)
    assert check.wake_calls == []


def test_a_kill_before_the_answer_is_saved_runs_the_test_again() -> None:
    check = found("nothing_new")
    loop = loop_with(job_brief())

    async def kill(at: int, moment: When, called: str) -> None:
        del at
        if moment == "before" and called.startswith("log.append") and not killed:
            killed.append(called)
            raise Killed

    killed: list[str] = []
    counted = dataclasses.replace(loop, log=CountedLog(loop.log, Counter(hook=kill)))
    with pytest.raises(Killed):
        turn(counted, check)
    assert killed == ["log.append session_started,wake_checked"]
    assert types(loop) == []
    assert turn(loop, check) is None
    assert types(loop) == ["session_started", "wake_checked"]
    assert len(check.wake_calls) == 2


def test_a_kill_after_the_answer_is_saved_never_runs_the_test_again() -> None:
    check = found("wake")
    loop = loop_with(job_brief())

    async def kill(at: int, moment: When, called: str) -> None:
        del at
        if moment == "after" and called.endswith("wake_checked"):
            raise Killed

    counted = dataclasses.replace(loop, log=CountedLog(loop.log, Counter(hook=kill)))
    with pytest.raises(Killed):
        turn(counted, check)
    ended = turn(loop, check)
    assert ended is not None and ended.reason == "done"
    assert types(loop).count("wake_checked") == 1
    assert len(check.wake_calls) == 1


def test_your_message_beside_a_skipped_one_runs_and_the_job_stays_skipped() -> None:
    check = found("nothing_new")
    loop = loop_with(job_brief())
    asyncio.run(loop.inbox.accept(inbound("n1", QUESTION)))
    ended = turn(loop, check)
    assert ended is not None and ended.reason == "done"
    kinds = types(loop)
    assert kinds[:3] == ["session_started", "wake_checked", "run_started"]
    started = events_of(loop)[2]
    assert started.payload["trigger"] == "message"
    # Your run is not the job's, so the occurrence is still skipped.
    assert settle(row_of(), events_of(loop), []) == Settled("skipped", "nothing_new")


def test_a_session_that_has_started_is_not_started_again() -> None:
    check = found("nothing_new")
    loop = loop_with(job_brief())
    first = NewEvent(
        type=SESSION_STARTED,
        v=READ_VERSION[SESSION_STARTED],
        payload={"channel": "jobs", "conversation": SESSION, "mode": None},
        at=AT,
    )
    asyncio.run(loop.log.append(SESSION, (first,), 0))
    assert turn(loop, check) is None
    assert types(loop) == ["session_started", "wake_checked"]


def test_a_saved_wake_answer_leads_to_the_run_and_nothing_new_to_routing() -> None:
    loop = loop_with(job_brief())
    rows = asyncio.run(loop.inbox.pending())
    assert not isinstance(rows, Failure)
    view = view_of(())
    assert not isinstance(view, Failure)
    caps = CapsReached(None, None, half_spent=False)
    move = next_move(view, rows, WAKING, TOOLS, AT, caps, frozenset())
    assert isinstance(move, WakeTest)
    assert move.test == WAKING.wake
    tested = dataclasses.replace(view, wake_checks=frozenset({ROW_EVENT}))
    assert isinstance(
        next_move(tested, rows, WAKING, TOOLS, AT, caps, frozenset()), StartRun
    )
    # Nothing new carries the message's id, which routes the message.
    used_up = dataclasses.replace(tested, last_seq=2, event_ids={ROW_EVENT: 2})
    routed = next_move(used_up, rows, WAKING, TOOLS, AT, caps, frozenset())
    assert routed == FinishRouting(((rows[0].inbox_id, 2),))


def test_a_look_that_starts_a_job_s_session_starts_it_in_the_job_s_mode() -> None:
    loop = loop_with(job_brief())
    own = dataclasses.replace(job("notes", every_minutes=60), permission_mode="ask")
    at = utc("2026-11-30 07:40")
    row = facts_of(own, jobs_file(own), {}, at).claimed(at, "on_time")
    ledger = InMemoryJobLedger()
    # The loop's scene runs one session, so the job's row names it.
    held = dataclasses.replace(row, session_id=SESSION)
    assert asyncio.run(ledger.record_tick([held], {}, ())) is None
    deps = dataclasses.replace(loop.deps, check=found("nothing_new"), jobs=ledger)
    assert asyncio.run(run_turn(SESSION, WAKING, deps)) is None
    started = events_of(loop)[0]
    assert (started.type, started.payload["mode"]) == (SESSION_STARTED, "ask")
