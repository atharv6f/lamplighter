"""A job's own run is judged by its own check, and every other run by claims."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import FakeCheck, HeldCheck, MadeUpWorld, WorldTools
from lamplighter.core import RunSpec, TurnEnd, run_turn
from lamplighter.core.harness_texts import FAIL_BEFORE_YOUR_YES, FAIL_NOT_COUNTED
from lamplighter.core.job_ending import job_run_spec
from lamplighter.core.job_runs import JOB_SENDER
from lamplighter.ports import (
    CLAIMS,
    JOBS_CHANNEL,
    Check,
    CheckOutcome,
    CheckRef,
    CheckVerdict,
    Event,
    Inbound,
    JobResult,
    Measured,
    WakeAnswer,
)
from tests.job_life_kit import ends
from tests.kill_kit import Killed
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import ASK_PUT, asks, put, with_rules
from tests.run_history import AT, CLAIMS_CHECK, SESSION, SPEC, inbound, stop
from tests.test_run_rules import DONE, QUESTION
from tests.waiting_clock import JumpingClock

SCRIPT_HASH = "a" * 64
TIDY = CheckRef("notes-tidy", SCRIPT_HASH)
# A job's spec names its own check, and so has a config id of its own.
CHECKED = dataclasses.replace(SPEC, check=TIDY, config_id="e" * 64)


def job_brief() -> Inbound:
    return Inbound(
        channel=JOBS_CHANNEL,
        native_id="notes@2026-11-30T07:40:00Z",
        conversation=SESSION,
        sender=JOB_SENDER,
        kind="message",
        text=QUESTION,
        sent_at=AT,
        received_at=AT,
    )


def fails_all_done() -> FakeCheck:
    return FakeCheck({"notes-tidy": HeldCheck(SCRIPT_HASH, {"All done.": "fail"})})


class KilledOnce:
    """A check whose first run is cut off, as a kill of the service cuts it."""

    def __init__(self, inner: FakeCheck) -> None:
        self.inner = inner
        self.killed = False

    async def run(self, ref: CheckRef, result: JobResult) -> CheckVerdict:
        if not self.killed:
            self.killed = True
            raise Killed
        return await self.inner.run(ref, result)

    async def wake(self, ref: CheckRef, job_id: str, due_at: str) -> WakeAnswer:
        return await self.inner.wake(ref, job_id, due_at)


def loop_with(first: Inbound) -> Loop:
    clock = JumpingClock()
    loop = in_memory(ModelByRequest(in_order(DONE), clock), clock)
    asyncio.run(loop.inbox.accept(first))
    return loop


def turn(loop: Loop, check: Check | None, spec: RunSpec = CHECKED) -> TurnEnd:
    deps = dataclasses.replace(loop.deps, check=check)
    ended = asyncio.run(run_turn(SESSION, spec, deps))
    assert isinstance(ended, TurnEnd), ended
    return ended


def of_type(loop: Loop, kind: str) -> list[Event]:
    events = asyncio.run(loop.events(SESSION))
    return [event for event in events if event.type == kind]


def verdicts(loop: Loop) -> list[Event]:
    return of_type(loop, "check_verdict")


def test_a_job_s_run_is_judged_by_the_job_s_own_check() -> None:
    check = fails_all_done()
    loop = loop_with(job_brief())
    turn(loop, check)
    (verdict,) = verdicts(loop)
    assert verdict.payload["outcome"] == "fail"
    assert verdict.payload["check_id"] == "notes-tidy"
    assert verdict.payload["check_hash"] == SCRIPT_HASH
    (started,) = of_type(loop, "run_started")
    assert started.payload["check"] == {"name": TIDY.name, "hash": TIDY.hash}
    (called,) = check.calls
    ref, result = called
    assert ref == TIDY
    assert (result.job_id, result.reply, result.attempt) == ("notes", "All done.", 0)


def judged(outcome: CheckOutcome, measured: Measured) -> Loop:
    held = HeldCheck(SCRIPT_HASH, {"All done.": outcome}, measured=measured)
    loop = loop_with(job_brief())
    repairs_once = dataclasses.replace(CHECKED, max_repairs=1)
    turn(loop, FakeCheck({"notes-tidy": held}), repairs_once)
    return loop


def test_a_fail_of_a_check_that_failed_a_good_example_is_unknown_and_not_repaired() -> (
    None
):
    loop = judged("fail", "too_strict")
    (verdict,) = verdicts(loop)
    assert (verdict.payload["outcome"], verdict.payload["measured"]) == (
        "unknown",
        "too_strict",
    )
    # What the check said stays, after why it isn't counted.
    evidence = verdict.payload["evidence"]
    assert isinstance(evidence, list)
    assert [item["text"] for item in evidence if isinstance(item, dict)] == [
        FAIL_NOT_COUNTED,
        "The reply was judged fail.",
    ]
    (ready,) = of_type(loop, "reply_ready")
    assert ready.payload["repair"] is False


@pytest.mark.parametrize("measured", ["clean", "missed", "none"])
def test_a_fail_of_a_check_that_passed_its_good_examples_is_repaired(
    measured: Measured,
) -> None:
    loop = judged("fail", measured)
    (verdict,) = verdicts(loop)
    assert verdict.payload["outcome"] == "fail"
    (ready,) = of_type(loop, "reply_ready")
    assert ready.payload["repair"] is True


def test_a_pass_of_a_check_that_failed_a_good_example_still_counts() -> None:
    (verdict,) = verdicts(judged("pass", "too_strict"))
    assert verdict.payload["outcome"] == "pass"


def test_your_message_in_a_job_s_session_is_judged_by_the_claim_check() -> None:
    check = fails_all_done()
    loop = loop_with(inbound("n1", QUESTION))
    turn(loop, check)
    (verdict,) = verdicts(loop)
    assert verdict.payload["check_id"] == CLAIMS
    assert verdict.payload["outcome"] == "pass"
    # The job's script never judged what you asked yourself.
    assert check.calls == []
    (started,) = of_type(loop, "run_started")
    assert started.payload["check"] == CLAIMS_CHECK


def test_a_job_s_run_carried_on_under_other_settings_keeps_its_own_check() -> None:
    # As when a chat on the job's session finds the run a kill left with
    # its reply whole: the chat's own spec names the claim check.
    check = KilledOnce(fails_all_done())
    loop = loop_with(job_brief())
    with pytest.raises(Killed):
        turn(loop, check)
    turn(loop, check, SPEC)
    (verdict,) = verdicts(loop)
    assert (verdict.payload["check_id"], verdict.payload["outcome"]) == (
        "notes-tidy",
        "fail",
    )


def test_a_job_s_run_that_ends_before_its_check_names_its_own_check() -> None:
    loop = loop_with(job_brief())
    asyncio.run(loop.inbox.accept(stop("s1")))
    ended = turn(loop, fails_all_done())
    assert ended.reason == "cancelled"
    (verdict,) = verdicts(loop)
    assert verdict.payload["outcome"] == "unknown"
    assert (verdict.payload["check_id"], verdict.payload["check_hash"]) == (
        TIDY.name,
        TIDY.hash,
    )


def test_a_check_cut_off_saves_no_verdict_and_runs_again_at_the_next_turn() -> None:
    check = KilledOnce(fails_all_done())
    loop = loop_with(job_brief())
    with pytest.raises(Killed):
        turn(loop, check)
    assert verdicts(loop) == []
    turn(loop, check)
    (verdict,) = verdicts(loop)
    assert verdict.payload["outcome"] == "fail"
    assert len(check.inner.calls) == 1


def test_a_job_s_check_with_nothing_to_run_it_is_a_bug() -> None:
    loop = loop_with(job_brief())
    with pytest.raises(ValueError, match="no check runs notes-tidy"):
        turn(loop, None)


def test_a_fail_of_a_run_that_put_a_change_aside_is_unknown_and_not_repaired() -> None:
    clock = JumpingClock()
    replies = in_order(asks(put("milk", "one")), ends(), DONE)
    tools = WorldTools(MadeUpWorld(texts={}), clock)
    loop = in_memory(ModelByRequest(replies, clock), clock, tools)
    asyncio.run(loop.inbox.accept(job_brief()))
    spec = dataclasses.replace(
        job_run_spec(with_rules(ASK_PUT, spec=CHECKED)), max_repairs=1
    )
    turn(loop, fails_all_done(), spec)
    (verdict,) = verdicts(loop)
    assert verdict.payload["outcome"] == "unknown"
    evidence = verdict.payload["evidence"]
    assert isinstance(evidence, list) and isinstance(evidence[0], dict)
    assert evidence[0]["text"] == FAIL_BEFORE_YOUR_YES
    (ready,) = of_type(loop, "reply_ready")
    assert ready.payload["repair"] is False
