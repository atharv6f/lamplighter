"""A job's attempt whose check fails is held, and repaired at most twice."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck, ScriptedReply
from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core import UPCASTERS, TurnEnd, run_turn
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.day_tally import CapsReached
from lamplighter.core.job_runs import (
    MAX_REPAIRS,
    Repair,
    Settled,
    job_inbound,
    repair_inbound,
    run_is_open,
    settle,
)
from lamplighter.core.next_move import StartRun, TakeMessages, WakeTest, next_move
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    CheckOutcome,
    CheckRef,
    CheckVerdict,
    Event,
    Evidence,
    Failure,
    NewEvent,
    OccurrenceRow,
    OutboxRow,
    RepairOf,
    TextPart,
    check_accept,
    inbound_event_id,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import AT, SESSION, SPEC, TOOLS, History, inbound
from tests.test_job_runs import row_of
from tests.test_run_rules import USAGE
from tests.waiting_clock import JumpingClock

SCRIPT_HASH = "a" * 64
TIDY = CheckRef("notes-tidy", SCRIPT_HASH)
# A job's spec: its own check, repairs, and a config id of its own.
REPAIRING = dataclasses.replace(SPEC, check=TIDY, max_repairs=MAX_REPAIRS)
ROW: OccurrenceRow = dataclasses.replace(
    row_of('check = "notes-tidy"'), session_id=SESSION, check_hash=SCRIPT_HASH, v=2
)
REPLIES = ("First try.", "Second try.", "Third try.")


def said(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text=text),), "end", USAGE)


def scene(*outcomes: CheckOutcome) -> tuple[Loop, FakeCheck]:
    """A job's brief, a model that tries three times, and a check of each try."""
    clock = JumpingClock()
    model = ModelByRequest(in_order(*(said(text) for text in REPLIES)), clock)
    loop = in_memory(model, clock)
    asyncio.run(loop.inbox.accept(job_inbound(ROW)))
    held = HeldCheck(SCRIPT_HASH, dict(zip(REPLIES, outcomes, strict=False)))
    return loop, FakeCheck({TIDY.name: held})


def turn(loop: Loop, check: FakeCheck) -> TurnEnd:
    deps = dataclasses.replace(loop.deps, check=check)
    ended = asyncio.run(run_turn(SESSION, REPAIRING, deps))
    assert isinstance(ended, TurnEnd), ended
    return ended


def events_of(loop: Loop) -> tuple[Event, ...]:
    events = asyncio.run(loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    return events


def of_type(loop: Loop, kind: str) -> list[Event]:
    return [event for event in events_of(loop) if event.type == kind]


def sent(loop: Loop) -> list[OutboxRow]:
    # Every row of the session as the sender would leave it once sent.
    rows = asyncio.run(loop.outbox.rows_of(SESSION))
    assert not isinstance(rows, Failure)
    return [dataclasses.replace(row, state="sent") for row in rows]


def settled(loop: Loop) -> Settled | Repair | None:
    found = settle(ROW, events_of(loop), sent(loop))
    if isinstance(found, Repair):
        accepted = asyncio.run(loop.inbox.accept(repair_inbound(ROW, found)))
        assert not isinstance(accepted, Failure)
    return found


def texts(loop: Loop) -> list[str]:
    due = asyncio.run(loop.outbox.due())
    assert not isinstance(due, Failure)
    return [out.text for out in due]


def test_a_failed_attempt_is_held_and_its_repair_passes() -> None:
    loop, check = scene("fail", "pass")
    turn(loop, check)
    (ready,) = of_type(loop, "reply_ready")
    assert ready.payload["held"] is True
    # A held reply stays in the log only.
    assert asyncio.run(loop.outbox.rows_of(SESSION)) == ()
    (verdict,) = of_type(loop, "check_verdict")
    assert settled(loop) == Repair(1, verdict.seq)
    # The gap before the repair's run lets no next occurrence in.
    assert run_is_open(events_of(loop))
    turn(loop, check)
    first, repair = of_type(loop, "run_started")
    assert (first.payload["trigger"], first.payload["attempt"]) == ("job", 0)
    assert (repair.payload["trigger"], repair.payload["attempt"]) == ("repair", 1)
    brief = of_type(loop, "user_message")[-1]
    assert brief.payload["repair"] == {"attempt": 1, "verdict_seq": verdict.seq}
    # The repair is judged by the same check, and knows its attempt.
    assert [result.attempt for _, result in check.calls] == [0, 1]
    attempts = [
        verdict.payload["attempt"] for verdict in of_type(loop, "check_verdict")
    ]
    assert attempts == [0, 1]
    assert settled(loop) == Settled("ok", None)
    assert not run_is_open(events_of(loop))


def test_a_check_that_always_fails_stops_after_two_repairs() -> None:
    loop, check = scene("fail", "fail", "fail")
    for attempt in range(1, MAX_REPAIRS + 1):
        turn(loop, check)
        found = settled(loop)
        assert isinstance(found, Repair) and found.attempt == attempt
    turn(loop, check)
    # The last attempt's reply reaches you, and its check failed.
    *held, last = of_type(loop, "reply_ready")
    assert [ready.payload["held"] for ready in held] == [True, True]
    assert last.payload["held"] is False
    assert settled(loop) == Settled("failed", "check:notes-tidy")
    assert len(check.calls) == 3


def test_the_repair_row_is_kept_once_however_often_it_is_put() -> None:
    loop, check = scene("fail", "pass")
    turn(loop, check)
    settled(loop)
    settled(loop)
    pending = asyncio.run(loop.inbox.pending())
    assert not isinstance(pending, Failure)
    (row,) = pending
    assert row.inbound.native_id == f"{ROW.key}#repair-1"
    assert row.inbound.received_at == ROW.claimed_at
    assert row.inbound.repair == RepairOf(1, of_type(loop, "check_verdict")[0].seq)
    assert row.inbound.text.startswith(
        "[Repair 1 of 2 for scheduled job morning-notes, due 2026-11-26 21:15"
        " Pacific/Chatham. The check notes-tidy failed on the last attempt."
    )
    assert row.inbound.text.endswith("\nRead my made-up notes.")


def test_your_message_in_the_attempt_gets_its_reply_and_a_repair_follows() -> None:
    loop, check = scene("fail", "pass")
    # Your line comes in before the attempt's first model call.
    asyncio.run(loop.inbox.accept(inbound("n1", "And add the totals.")))
    turn(loop, check)
    (ready,) = of_type(loop, "reply_ready")
    assert ready.payload["held"] is False
    assert texts(loop)[0].startswith("First try.")
    assert isinstance(settled(loop), Repair)


def test_a_passing_or_unknown_attempt_is_not_held() -> None:
    for outcome in ("pass", "unknown"):
        loop, check = scene(outcome)
        turn(loop, check)
        (ready,) = of_type(loop, "reply_ready")
        assert ready.payload["held"] is False
        assert settled(loop) == Settled("ok", None)


def test_a_run_that_is_no_job_s_is_never_held() -> None:
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(said("First try.")), clock), clock)
    asyncio.run(loop.inbox.accept(inbound("n1", "Note a number.")))
    check = FakeCheck({TIDY.name: HeldCheck(SCRIPT_HASH, {"First try.": "fail"})})
    turn(loop, check)
    (ready,) = of_type(loop, "reply_ready")
    assert ready.payload["held"] is False


def test_a_repair_under_other_settings_ends_at_once() -> None:
    loop, check = scene("fail", "pass")
    turn(loop, check)
    settled(loop)
    deps = dataclasses.replace(loop.deps, check=check)
    other = dataclasses.replace(REPAIRING, config_id="f" * 64)
    ended = asyncio.run(run_turn(SESSION, other, deps))
    assert isinstance(ended, TurnEnd)
    assert (ended.reason, of_type(loop, "run_end")[-1].payload["detail"]) == (
        "failed",
        "config_changed",
    )
    # It asked no model.
    assert len(of_type(loop, "model_request")) == 1
    assert settled(loop) == Settled("failed", "failed:config_changed")


def chain(*attempts: tuple[str, int, CheckOutcome]) -> History:
    """A session whose runs each end done with one verdict, in this order."""
    history = History(SESSION)
    for place, (trigger, attempt, outcome) in enumerate(attempts):
        history.start(
            "Brief.", f"m{place}", f"run-{place}", trigger=trigger, attempt=attempt
        )
        history.request()
        verdict = CheckVerdict(
            outcome=outcome,
            strength="necessary_only",
            measured="none",
            evidence=(Evidence("note", "Made up."),),
            check_id=TIDY.name,
            check_hash=TIDY.hash,
            tainted=False,
        )
        history.add("check_verdict", verdict_payload(verdict, attempt))
        history.ready("Done.", held=outcome == "fail")
        history.end()
    return history


def test_a_run_of_yours_between_attempts_changes_nothing() -> None:
    history = chain(("job", 0, "fail"), ("message", 0, "pass"))
    (verdict, _) = [e for e in history.events if e.type == "check_verdict"]
    assert settle(ROW, history.events, ()) == Repair(1, verdict.seq)


def test_two_attempts_of_the_same_number_are_a_broken_log() -> None:
    history = chain(("job", 0, "fail"), ("repair", 1, "fail"), ("repair", 1, "pass"))
    with pytest.raises(ValueError, match="same attempt"):
        settle(ROW, history.events, ())


def test_a_brief_starts_its_own_run_and_is_never_taken_into_one() -> None:
    brief = job_inbound(ROW)
    yours = inbound("n1", "Hello.")
    loop = in_memory(ModelByRequest(in_order(), JumpingClock()), JumpingClock())
    for row in (yours, brief):
        asyncio.run(loop.inbox.accept(row))
    rows = asyncio.run(loop.inbox.pending())
    assert not isinstance(rows, Failure)
    empty = view_of(())
    assert not isinstance(empty, Failure)
    caps = CapsReached(None, None)
    # Your line starts a run without the brief behind it.
    move = next_move(empty, rows, REPAIRING, TOOLS, AT, caps)
    assert isinstance(move, StartRun) and [r.inbound for r in move.messages] == [yours]
    # The brief in front starts a run alone.
    move = next_move(empty, rows[::-1], REPAIRING, TOOLS, AT, caps)
    assert isinstance(move, StartRun) and [r.inbound for r in move.messages] == [brief]
    # An open run takes your line and leaves the brief.
    open_run = view_of(History(SESSION).start().events)
    assert not isinstance(open_run, Failure)
    move = next_move(open_run, rows, REPAIRING, TOOLS, AT, caps)
    assert isinstance(move, TakeMessages)
    assert [r.inbound for r in move.messages] == [yours]


def test_a_repair_s_brief_is_never_wake_tested() -> None:
    waking = dataclasses.replace(REPAIRING, wake=CheckRef("notes-new", "b" * 64))
    loop = in_memory(ModelByRequest(in_order(), JumpingClock()), JumpingClock())
    asyncio.run(loop.inbox.accept(repair_inbound(ROW, Repair(1, 7))))
    rows = asyncio.run(loop.inbox.pending())
    assert not isinstance(rows, Failure)
    empty = view_of(())
    assert not isinstance(empty, Failure)
    move = next_move(empty, rows, waking, TOOLS, AT, CapsReached(None, None))
    assert not isinstance(move, WakeTest)
    assert isinstance(move, StartRun)


def test_only_a_job_s_brief_repairs_and_from_attempt_one() -> None:
    brief = repair_inbound(ROW, Repair(1, 7))
    assert check_accept(brief, 100_000, "test") is None
    for bad in (
        dataclasses.replace(inbound("n1", "Hello."), repair=RepairOf(1, 7)),
        dataclasses.replace(brief, repair=RepairOf(0, 7)),
        dataclasses.replace(brief, repair=RepairOf(1, 0)),
    ):
        refused = check_accept(bad, 100_000, "test")
        assert refused is not None and refused.kind == "invalid_input"


def test_events_from_before_repairs_read_as_first_attempts_sent() -> None:
    log = InMemoryEventLog(UPCASTERS, 100_000)
    old = (
        NewEvent(type="run_started", v=3, payload={"trigger": "job"}, at=AT),
        NewEvent(
            type="user_message",
            v=2,
            payload={"text": "Hi."},
            at=AT,
            event_id=inbound_event_id("terminal", "m1"),
        ),
        NewEvent(type="reply_ready", v=1, payload={"text": "Done."}, at=AT),
    )
    assert asyncio.run(log.append(SESSION, old, 0)) == 3
    events = asyncio.run(log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    started, message, ready = events
    assert started.payload["attempt"] == 0
    assert message.payload["repair"] is None
    assert ready.payload["held"] is False


def test_a_private_job_s_repair_with_no_model_failed_and_was_not_refused() -> None:
    # The local model answered the first attempt, so it was up then.
    private = dataclasses.replace(
        row_of("private = true", 'channel = "terminal"'), session_id=SESSION
    )
    history = chain(("job", 0, "fail"))
    history.start("Repair.", "m9", "run-9", trigger="repair", attempt=1)
    history.ready("No model.", "failed", "no_model")
    history.end("failed", "no_model")
    assert settle(private, history.events, ()) == Settled("failed", "failed:no_model")
