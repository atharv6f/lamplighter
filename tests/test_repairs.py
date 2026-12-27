"""A job's attempt whose check fails is held, and repaired at most twice."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck, ScriptedReply
from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core import UPCASTERS, TurnEnd, job_run_spec, run_turn
from lamplighter.core.check_step import verdict_payload
from lamplighter.core.day_tally import CapsReached
from lamplighter.core.job_ending import END_JOB
from lamplighter.core.job_runs import (
    MAX_REPAIRS,
    Repair,
    Settled,
    job_inbound,
    refusal_notice,
    repair_inbound,
    repair_refusal_notice,
    run_is_open,
    settle,
)
from lamplighter.core.next_move import (
    EndRun,
    RunCall,
    StartRun,
    TakeMessages,
    Wait,
    WakeTest,
    next_move,
)
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import (
    CheckOutcome,
    CheckRef,
    CheckVerdict,
    Event,
    Evidence,
    Failure,
    JobResult,
    JsonObject,
    NewEvent,
    OccurrenceRow,
    Outbound,
    OutboxRow,
    RepairOf,
    TextPart,
    ToolCallPart,
    WakeAnswer,
    check_accept,
    inbound_event_id,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import (
    AT,
    SESSION,
    SPEC,
    TOOLS,
    History,
    call,
    inbound,
    row,
    stop,
)
from tests.test_job_runs import row_of
from tests.test_request_moves import waiting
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
    asyncio.run(loop.inbox.accept(job_inbound(ROW, None)))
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
        " Pacific/Chatham. The check notes-tidy failed on the last attempt. Its"
        " evidence, the last reply and what is already done follow this message."
    )
    assert row.inbound.text.endswith("\nRead my made-up notes.")


def test_your_message_in_the_attempt_gets_its_reply_and_a_repair_follows() -> None:
    loop, check = scene("fail", "pass")
    # Your line comes in before the attempt's first model call.
    asyncio.run(loop.inbox.accept(inbound("n1", "And add the totals.")))
    turn(loop, check)
    (ready,) = of_type(loop, "reply_ready")
    assert (ready.payload["held"], ready.payload["repair"]) == (False, True)
    assert texts(loop)[0].startswith("First try.")
    assert isinstance(settled(loop), Repair)


def test_a_passing_or_unknown_attempt_is_not_held() -> None:
    for outcome in ("pass", "unknown"):
        loop, check = scene(outcome)
        turn(loop, check)
        (ready,) = of_type(loop, "reply_ready")
        assert ready.payload["held"] is False
        assert settled(loop) == Settled("ok", None)


def failed_reply(trigger: str) -> RunView:
    """A run of a job's session whose whole reply failed its check."""
    history = History(SESSION).start(trigger=trigger)
    if trigger == "job":
        # The job's brief names its job, so the run took no message of yours.
        history.events[-1] = dataclasses.replace(
            history.events[-1],
            payload={**history.events[-1].payload, "job_id": "morning-notes"},
        )
    history.request()
    history.reply(TextPart(text="First try."))
    history.add("check_verdict", verdict_payload(verdict_of("fail"), 0, None))
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def test_a_run_that_is_no_job_s_is_never_repaired_nor_held() -> None:
    # Your reply to a job runs under the job's spec, so only its trigger
    # tells it apart from the job's own attempt.
    caps = CapsReached(None, None, half_spent=False)
    job = next_move(failed_reply("job"), (), REPAIRING, TOOLS, AT, caps, frozenset())
    assert isinstance(job, EndRun) and (job.repair, job.held) == (True, True)
    yours = next_move(
        failed_reply("message"), (), REPAIRING, TOOLS, AT, caps, frozenset()
    )
    assert isinstance(yours, EndRun) and (yours.repair, yours.held) == (False, False)


class StopsDuringCheck:
    """A check that a stop of the session arrives during, then the fake's verdict."""

    def __init__(self, loop: Loop, inner: FakeCheck) -> None:
        self._loop = loop
        self._inner = inner

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        await self._loop.inbox.accept(stop("s1"))
        return await self._inner.run(ref, result)

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        return await self._inner.wake(ref, job_id, due_at)


def test_a_stop_during_the_check_sends_the_failed_reply_and_repairs_nothing() -> None:
    loop, check = scene("fail", "pass")
    deps = dataclasses.replace(loop.deps, check=StopsDuringCheck(loop, check))
    ended = asyncio.run(run_turn(SESSION, REPAIRING, deps))
    assert isinstance(ended, TurnEnd) and ended.reason == "done"
    (ready,) = of_type(loop, "reply_ready")
    assert (ready.payload["held"], ready.payload["repair"]) == (False, False)
    assert texts(loop)[0].startswith("First try.")
    # The end used the stop up, and no repair's row is put.
    assert asyncio.run(loop.inbox.pending()) == ()
    assert settled(loop) == Settled("failed", "check:notes-tidy")
    assert not run_is_open(events_of(loop))


@pytest.mark.parametrize("stopped", [True, False])
def test_a_question_waits_for_the_repair_unless_a_stop_calls_the_repair_off(
    stopped: bool,
) -> None:
    clock = JumpingClock()
    asked: JsonObject = {"text": "Is the 9th fine?", "answers": ["Yes", "No"]}
    ending: JsonObject = {"ending": "done", "headline": "One", "question": asked}
    call = ToolCallPart("e1", END_JOB, ending)
    replies = (ScriptedReply((call,), "tool_calls", USAGE), said("First try."))
    loop = in_memory(ModelByRequest(in_order(*replies), clock), clock)
    asyncio.run(loop.inbox.accept(job_inbound(ROW, None)))
    held = HeldCheck(SCRIPT_HASH, {"First try.": "fail"})
    check = FakeCheck({TIDY.name: held})
    judge = StopsDuringCheck(loop, check) if stopped else check
    deps = dataclasses.replace(loop.deps, check=judge)
    ended = asyncio.run(run_turn(SESSION, job_run_spec(REPAIRING), deps))
    assert isinstance(ended, TurnEnd), ended
    (ready,) = of_type(loop, "reply_ready")
    assert ready.payload["repair"] is not stopped
    assert ready.payload.get("question") == (asked if stopped else None)


def test_a_repair_s_brief_sets_no_question_of_an_open_run_aside() -> None:
    # Your run is open with a question when the job's repair row is put.
    history = waiting()
    brief = row(9, repair_inbound(ROW, Repair(1, 7)))
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    move = next_move(
        made,
        (brief,),
        REPAIRING,
        TOOLS,
        AT,
        CapsReached(None, None, half_spent=False),
        frozenset(),
    )
    assert isinstance(move, Wait), move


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


def verdict_of(outcome: CheckOutcome) -> CheckVerdict:
    return CheckVerdict(
        outcome=outcome,
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("note", "Made up."),),
        check_id=TIDY.name,
        check_hash=TIDY.hash,
        tainted=False,
    )


def chain(*attempts: tuple[str, int, CheckOutcome]) -> History:
    """A session whose runs each end done with one verdict, in this order.

    Each failed attempt of the job's ends as one with a repair left does.
    """
    history = History(SESSION)
    for place, (trigger, attempt, outcome) in enumerate(attempts):
        history.start(
            "Brief.", f"m{place}", f"run-{place}", trigger=trigger, attempt=attempt
        )
        history.request()
        verdict = verdict_of(outcome)
        history.add("check_verdict", verdict_payload(verdict, attempt, None))
        repair = outcome == "fail" and trigger != "message"
        history.ready("Done.", held=repair, repair=repair)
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


@pytest.mark.parametrize("attempt", [-1, True, "1"])
def test_an_attempt_that_is_no_count_is_a_broken_log(attempt: object) -> None:
    history = chain(("job", 0, "fail"))
    history.start("Repair.", "m9", "run-9", trigger="repair")
    history.events[-2] = dataclasses.replace(
        history.events[-2], payload={**history.events[-2].payload, "attempt": attempt}
    )
    with pytest.raises(ValueError, match="no attempt"):
        settle(ROW, history.events, ())


def test_a_repair_s_brief_makes_no_call_of_an_open_run_make_way() -> None:
    # A call that would ask makes way for a message waiting; a brief is none.
    history = History(SESSION).start()
    history.step_with(call("call_a"))
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    caps = CapsReached(None, None, half_spent=False)
    brief = row(9, repair_inbound(ROW, Repair(1, 7)))
    ran = next_move(made, (brief,), REPAIRING, TOOLS, AT, caps, frozenset())
    assert isinstance(ran, RunCall) and not ran.messages_waiting
    yours = row(10, inbound("n2", "And this."))
    ran = next_move(made, (brief, yours), REPAIRING, TOOLS, AT, caps, frozenset())
    assert isinstance(ran, RunCall) and ran.messages_waiting


def test_a_run_a_repair_follows_with_no_verdict_is_a_broken_log() -> None:
    history = History(SESSION).start("Brief.", trigger="job")
    history.request()
    history.ready("Done.", held=True, repair=True)
    history.end()
    with pytest.raises(ValueError, match="no verdict"):
        settle(ROW, history.events, ())


def test_a_brief_starts_its_own_run_and_is_never_taken_into_one() -> None:
    brief = job_inbound(ROW, None)
    yours = inbound("n1", "Hello.")
    loop = in_memory(ModelByRequest(in_order(), JumpingClock()), JumpingClock())
    for made in (yours, brief):
        asyncio.run(loop.inbox.accept(made))
    rows = asyncio.run(loop.inbox.pending())
    assert not isinstance(rows, Failure)
    empty = view_of(())
    assert not isinstance(empty, Failure)
    caps = CapsReached(None, None, half_spent=False)
    # Your line starts a run without the brief behind it.
    move = next_move(empty, rows, REPAIRING, TOOLS, AT, caps, frozenset())
    assert isinstance(move, StartRun) and [r.inbound for r in move.messages] == [yours]
    # The brief in front starts a run alone.
    move = next_move(empty, rows[::-1], REPAIRING, TOOLS, AT, caps, frozenset())
    assert isinstance(move, StartRun) and [r.inbound for r in move.messages] == [brief]
    # An open run takes your line and leaves the brief.
    open_run = view_of(History(SESSION).start().events)
    assert not isinstance(open_run, Failure)
    move = next_move(open_run, rows, REPAIRING, TOOLS, AT, caps, frozenset())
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
    move = next_move(
        empty,
        rows,
        waking,
        TOOLS,
        AT,
        CapsReached(None, None, half_spent=False),
        frozenset(),
    )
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
    assert (ready.payload["held"], ready.payload["repair"]) == (False, False)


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


def told(notice: Outbound) -> OutboxRow:
    return OutboxRow(
        out_id=notice.out_id,
        session_id=SESSION,
        state="sent",
        reason=None,
        enqueued_at="2026-11-26T09:06:00.000Z",
        sent_at="2026-11-26T09:06:01.000Z",
    )


def test_a_repair_that_could_not_start_with_no_config_in_use_is_refused() -> None:
    history = chain(("job", 0, "fail"))
    (verdict,) = [e for e in history.events if e.type == "check_verdict"]
    assert settle(ROW, history.events, ()) == Repair(1, verdict.seq)
    first = told(refusal_notice(ROW, "no_config", "no config is in use"))
    # A notice of another brief of the occurrence is not this repair's.
    assert settle(ROW, history.events, (first,)) == Repair(1, verdict.seq)
    refused = told(repair_refusal_notice(ROW, 1, "no_config", "no config is in use"))
    assert settle(ROW, history.events, (refused,)) == Settled("refused", "no_config")


def test_a_repair_refused_once_and_run_later_is_not_taken_for_the_next() -> None:
    # A kill between the notice and the use-up left the brief, and the repair
    # ran once a config was in use. Its own end decides, and the next repair
    # is not refused by the first one's notice.
    history = chain(("job", 0, "fail"), ("repair", 1, "fail"))
    verdicts = [e for e in history.events if e.type == "check_verdict"]
    refused = told(repair_refusal_notice(ROW, 1, "no_config", "no config is in use"))
    assert settle(ROW, history.events, (refused,)) == Repair(2, verdicts[-1].seq)
