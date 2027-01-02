"""The faults a call meets: which call each hits, when, and that it is used up."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator
from datetime import datetime
from pathlib import Path

import pytest

from lamplighter.ports import (
    ErrorEvent,
    ModelEvent,
    StopEvent,
    TextEvent,
    ToolCallEvent,
    ToolCallPart,
    ToolResultPart,
)
from tests.faults.plan import STORES, Fault, FaultPlan
from tests.invariants import of
from tests.port_counter import Counter
from tests.sim import simulate
from tests.sim.call_faults import CallFaults
from tests.sim.faulty_parts import BROKEN, CHECK_WALL_S, broken
from tests.sim.made_up_stretches import HOUR_S, asking
from tests.sim.outside import MODEL_S, Outside, new_outside
from tests.sim.simulate import RESTART_S, stretch_problems
from tests.sim.stretch import Call, Stretch, StretchJob, Turn
from tests.sim.stretch_model import call_id_of


def test_a_store_is_down_for_its_while_only() -> None:
    faults = CallFaults((Fault("failure", 100.0, target="outbox", size=20.0),))
    assert not faults.store_down("outbox.due", 99.9)
    assert faults.store_down("outbox.due", 100.0)
    assert faults.store_down("outbox.mark_sent", 119.9)
    assert not faults.store_down("outbox.due", 120.0)
    # Another store, though its name starts the same way, is up.
    assert not faults.store_down("inbox.pending", 110.0)
    # A store's failure lasts, so it is not used up.
    assert faults.store_down("outbox.due", 110.0)


def test_a_lie_hits_its_call_once_from_its_time() -> None:
    faults = CallFaults((Fault("lie", 50.0, target="call-1"),))
    assert not faults.lies("call-1", 49.0)
    assert not faults.lies("call-2", 60.0)
    assert faults.lies("call-1", 60.0)
    # Asked again after a kill, the call gets its true answer.
    assert not faults.lies("call-1", 70.0)


def test_a_break_hits_its_reply_once_with_its_share() -> None:
    faults = CallFaults((Fault("break", 50.0, target="m1#1", size=0.5),))
    assert faults.breaks_after("m1", 1, 40.0) is None
    assert faults.breaks_after("m1", 0, 60.0) is None
    assert faults.breaks_after("m2", 1, 60.0) is None
    assert faults.breaks_after("m1", 1, 60.0) == 0.5
    assert faults.breaks_after("m1", 1, 70.0) is None


def test_a_check_fails_on_its_job_and_attempt_once() -> None:
    faults = CallFaults(
        (
            Fault("check", 50.0, target="job-1/timeout", size=1.0),
            Fault("check", 50.0, target="job-1/crash", size=0.0),
        )
    )
    # Due before the fault's time, another job's, or the other attempt.
    assert faults.check_fails("job-1", 1, 40.0) is None
    assert faults.check_fails("job-2", 1, 60.0) is None
    assert faults.check_fails("job-1", 2, 60.0) is None
    assert faults.check_fails("job-1", 1, 60.0) == "timeout"
    assert faults.check_fails("job-1", 1, 60.0) is None
    assert faults.check_fails("job-1", 0, 3600.0) == "crash"


def test_two_faults_of_one_call_are_met_one_play_each() -> None:
    faults = CallFaults(
        (Fault("lie", 10.0, target="c"), Fault("lie", 20.0, target="c"))
    )
    assert faults.lies("c", 25.0)
    assert faults.lies("c", 26.0)
    assert not faults.lies("c", 27.0)


def test_every_play_of_a_call_is_found_in_the_stretch() -> None:
    stretch = asking([("telegram", "book", "yes"), ("telegram", "post", "no")])
    assert call_id_of(stretch, "book", {"slot": "slot-1"}) == "call-1"
    post = {"to": "friend-2", "text": "Made-up post 2."}
    assert call_id_of(stretch, "post", post) == "call-2"
    # A job's run joins its digits to each value.
    digits = "2026030709001"
    played = {key: f"{value}-{digits}" for key, value in post.items()}
    assert call_id_of(stretch, "post", played) == "call-2"
    # A play with other digits on each value, or of another tool, is none.
    mixed = {"to": f"friend-2-{digits}", "text": "Made-up post 2.-1"}
    assert call_id_of(stretch, "post", mixed) is None
    assert call_id_of(stretch, "book", post) is None
    assert call_id_of(stretch, "book", {"slot": "slot-9"}) is None


def test_a_number_is_played_with_its_digits_joined() -> None:
    stretch = asking([("telegram", "book", "yes")])
    sized = Call("call-9", "big", {"size": 12}, "yes")
    stretch = dataclasses.replace(stretch, turns=(Turn("m9", ((sized,),), "Done."),))
    assert call_id_of(stretch, "big", {"size": 122026030709001}) == "call-9"
    assert call_id_of(stretch, "big", {"size": 13}) is None
    # The play of a number whose digits begin as another's.
    first = Call("call-1", "big", {"size": 1}, "yes")
    both = (Turn("m1", ((first,),), "Done."), Turn("m9", ((sized,),), "Done."))
    stretch = dataclasses.replace(stretch, turns=both)
    assert call_id_of(stretch, "big", {"size": 122026030709001}) == "call-9"


async def _reply(pieces: int) -> AsyncGenerator[ModelEvent]:
    for place in range(pieces - 1):
        yield TextEvent(0, f"piece {place}")
    yield ToolCallEvent(1, ToolCallPart(id="c", name="note", arguments={}))
    yield StopEvent("tool_calls", "made-up", None, 0)


def _played(share: float, pieces: int) -> list[ModelEvent]:
    async def play() -> list[ModelEvent]:
        return [event async for event in broken(_reply(pieces), share)]

    return asyncio.run(play())


@pytest.mark.parametrize(("share", "come"), [(0.0, 0), (0.5, 2), (0.99, 4)])
def test_a_break_cuts_a_reply_after_its_share_of_pieces(
    share: float, come: int
) -> None:
    async def whole() -> list[ModelEvent]:
        return [event async for event in _reply(4)]

    played = _played(share, 4)
    assert played[:-1] == asyncio.run(whole())[:come]
    assert played[-1] == ErrorEvent(BROKEN, model_reported=None, skipped=0)


def _run(root: Path, stretch: Stretch, faults: tuple[Fault, ...]) -> Outside:
    outside = new_outside(stretch, root)
    simulate.simulate(outside, FaultPlan(1, faults))
    assert stretch_problems(outside) == []
    return outside


def _booking() -> Stretch:
    return asking([("telegram", "book", "yes")])


def test_a_lie_is_found_out_by_the_tools_probe(root: Path) -> None:
    outside = _run(root, _booking(), (Fault("lie", 2 * HOUR_S, target="call-1"),))
    assert outside.made.changed == [("book", '{"slot":"slot-1"}')]
    (effect,) = outside.saved().effects
    assert effect.result is not None and effect.result.outcome == "unknown"
    assert effect.resolution is not None
    assert (effect.resolution.happened, effect.resolution.settled_by) == (
        True,
        "probe",
    )


# No stretch saves a blob: every text its tools give is short.
@pytest.mark.parametrize("store", [store for store in STORES if store != "blobs"])
def test_a_store_down_for_a_while_is_ridden_out(
    root: Path, store: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    down: list[str] = []

    class Seen(CallFaults):
        # The faults, telling which calls found their store down.
        def store_down(self, call: str, now_s: float) -> bool:
            if super().store_down(call, now_s):
                down.append(call)
                return True
            return False

    monkeypatch.setattr(simulate, "CallFaults", Seen)
    # From just before your message until well after its run.
    fault = Fault("failure", 2 * HOUR_S - 30.0, target=store, size=120.0)
    outside = _run(root, _booking_with_a_job(), (fault,))
    assert down
    assert all(call.startswith(f"{store}.") for call in down)
    # The service exits at a store that failed, and launchd starts it
    # again: in safe mode, once it has started often, until you resume it.
    exits = outside.endings.count("exited")
    assert exits >= 1
    assert outside.endings[exits:] == ["resumed", "quiet"]
    # launchd starts the service at most once in RESTART_S: at once after
    # the first exit, which comes hours after the start, and RESTART_S
    # after each later start, which exits at once, and after the resume.
    assert outside.down_s == exits * RESTART_S


def test_a_broken_reply_is_asked_for_again(root: Path) -> None:
    # The text reply, after the call's.
    fault = Fault("break", 2 * HOUR_S, target="m1#1", size=0.5)
    outside = _run(root, _booking(), (fault,))
    # The text reply's request is the one that carries the call's result.
    asked = [
        request
        for request, _ in outside.stays
        if any(
            isinstance(part, ToolResultPart) and part.call_id == "call-1"
            for part in request.messages[-1].parts
        )
    ]
    assert len(asked) == 2


@pytest.mark.parametrize(
    ("how", "said", "takes_s"),
    [
        ("crash", "with exit code 2", 0.0),
        ("timeout", "at its time limit of 60 seconds", CHECK_WALL_S),
    ],
)
def test_a_failed_check_gives_unknown(
    root: Path, how: str, said: str, takes_s: float
) -> None:
    fault = Fault("check", 0.0, target=f"job-1/{how}", size=0.0)
    outside = _run(root, _booking_with_a_job(), (fault,))
    verdicts = [
        event
        for event in outside.saved().every_event()
        if event.type == "check_verdict"
    ]
    failed = [v for v in verdicts if f"The check ended {said}." in str(v.payload)]
    assert len(failed) == 1
    assert failed[0].payload["outcome"] == "unknown"
    assert len(verdicts) > 1
    # The run's two model calls, then the check: the simulated model never says
    # how its job went, so it is asked once more.
    (started,) = of(outside.saved().events[failed[0].session_id], "run_started")
    took = datetime.fromisoformat(failed[0].at) - datetime.fromisoformat(started.at)
    assert took.total_seconds() == 2 * MODEL_S + takes_s


def test_a_message_given_twice_is_taken_once(root: Path) -> None:
    text = _booking().messages[0].text
    outside = _run(root, _booking(), (Fault("twice", 2 * HOUR_S, target=text),))
    (sent,) = [u for u in outside.api.updates if u.twice]
    assert outside.api.given_again == {sent.update_id}


def _booking_with_a_job() -> Stretch:
    job = StretchJob(
        job_id="job-1",
        every_minutes=60,
        daily_at=None,
        catch_up_hours=0,
        kept_here=False,
        check="check-1",
        brief="[job-1] A made-up chore, number 1.",
    )
    return asking([("telegram", "book", "yes")], jobs=(job,))


def test_a_store_that_fails_with_no_fault_planned_fails_the_run(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A store call fails on its own: its exit must not pass as a planned
    # one. The third call is the outbox's first read, at the start.
    @dataclasses.dataclass
    class OneFails(Counter):
        fail_at: int | None = 3

    monkeypatch.setattr(simulate, "Counter", OneFails)
    outside = new_outside(_booking(), root)
    with pytest.raises(AssertionError, match="exit code 74"):
        simulate.simulate(outside, FaultPlan(1, ()))
