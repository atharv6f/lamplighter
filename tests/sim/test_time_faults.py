"""The faults of time: a sleep of the Mac and a step of its wall, in a stretch."""

import asyncio
import dataclasses
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.ports import Event
from tests.faults.plan import LONG_OUTAGE_S, Fault, FaultPlan
from tests.sim import simulate
from tests.sim.clock import START, SimClock, TrueClock
from tests.sim.loop import LoopTime, VirtualLoop
from tests.sim.made_up_stretches import HOUR_S, asking
from tests.sim.outside import Outside, new_outside
from tests.sim.simulate import stretch_problems
from tests.sim.stretch import Stretch, StretchJob
from tests.sim.time_faults import TimeFaults, last_wake

_TIMES = (
    Fault("step", 130.0, size=-60.0),
    Fault("sleep", 100.0, size=50.0),
    Fault("step", 300.0, size=90.0),
)


def test_each_time_fault_is_played_once_at_its_time() -> None:
    time = LoopTime()
    clock = SimClock(time)
    faults = TimeFaults(_TIMES)
    assert faults.next_at() == 100.0
    time.advance(99.0)
    faults.play_due(clock)
    assert clock.monotonic() == 99.0
    # The sleep moves both clocks by its length, and the step due within
    # it is played at the wake.
    time.advance(1.0)
    faults.play_due(clock)
    assert clock.monotonic() == 150.0
    assert clock.now() == START + timedelta(seconds=150.0 - 60.0)
    assert faults.next_at() == 300.0
    faults.play_due(clock)
    assert clock.monotonic() == 150.0
    time.advance(150.0)
    faults.play_due(clock)
    assert clock.now() == START + timedelta(seconds=300.0 + 30.0)
    assert faults.next_at() is None


def test_the_time_faults_are_played_on_the_loop() -> None:
    time = LoopTime()
    clock = SimClock(time)
    loop = VirtualLoop(time)
    try:
        loop.run_until_complete(TimeFaults(_TIMES).play(clock))
    finally:
        loop.close()
    # The loop's time moves to each fault, but never by a sleep.
    assert time.seconds == 300.0 - 50.0
    assert clock.monotonic() == 300.0
    assert clock.now() == START + timedelta(seconds=300.0 + 30.0)


def test_the_true_time_is_moved_by_a_sleep_and_not_by_a_step() -> None:
    time = LoopTime()
    mac = SimClock(time)
    true = TrueClock(mac)
    time.advance(10.0)
    mac.sleep_machine(HOUR_S)
    mac.step_wall(-90.0)
    assert true.monotonic() == mac.monotonic() == 10.0 + HOUR_S
    assert true.now() == START + timedelta(seconds=10.0 + HOUR_S)
    assert mac.now() == true.now() - timedelta(seconds=90.0)


def test_a_true_sleeper_is_not_held_by_a_step_back() -> None:
    time = LoopTime()
    mac = SimClock(time)

    async def scene() -> float:
        asyncio.get_running_loop().call_later(10, mac.step_wall, -HOUR_S)
        await TrueClock(mac).sleep_until(START + timedelta(seconds=HOUR_S))
        return time.seconds

    assert asyncio.run(scene(), loop_factory=lambda: VirtualLoop(time)) == HOUR_S


def test_a_sleep_due_while_the_mac_sleeps_begins_at_the_wake() -> None:
    sleeps = (
        Fault("sleep", 100.0, size=50.0),
        Fault("step", 400.0, size=-90.0),
        Fault("sleep", 120.0, size=30.0),
        Fault("sleep", 300.0, size=10.0),
    )
    assert last_wake(sleeps) == 310.0
    assert last_wake(sleeps[:3]) == 180.0
    assert last_wake(()) == 0.0


def _with_a_job() -> Stretch:
    job = StretchJob(
        job_id="job-1",
        every_minutes=60,
        daily_at=None,
        catch_up_hours=0,
        kept_here=False,
        check=None,
        brief="[job-1] A made-up chore, number 1.",
    )
    return asking(
        [("telegram", "book", "yes"), ("terminal", "post", "yes")], jobs=(job,)
    )


def _run(root: Path, stretch: Stretch, faults: tuple[Fault, ...]) -> Outside:
    outside = new_outside(stretch, root)
    simulate.simulate(outside, FaultPlan(1, faults))
    assert stretch_problems(outside) == []
    return outside


def _received(outside: Outside, tag: str) -> Event:
    (received,) = [
        event
        for event in outside.saved().every_event()
        if event.type == "user_message"
        and str(event.payload["text"]).startswith(f"[{tag}]")
    ]
    return received


def _seconds_in(event: Event) -> float:
    return (datetime.fromisoformat(event.at) - START).total_seconds()


def test_your_message_in_a_sleep_is_taken_at_the_wake(root: Path) -> None:
    sleep = Fault("sleep", 2 * HOUR_S - 60.0, size=3 * HOUR_S)
    outside = _run(root, _with_a_job(), (sleep,))
    assert _seconds_in(_received(outside, "m1")) >= sleep.at + 3 * HOUR_S


@pytest.mark.parametrize("size", [-120.0, 120.0])
def test_a_step_moves_the_mac_s_clock_and_not_the_world_s(
    root: Path, size: float
) -> None:
    # Your messages, on Telegram and at the terminal, come at their true
    # times, which the service reads on its wall clock, stepped from the
    # true time by the step.
    step = Fault("step", 2 * HOUR_S - 30.0, size=size)
    outside = _run(root, _with_a_job(), (step,))
    assert _seconds_in(_received(outside, "m1")) == 2 * HOUR_S + size
    assert _seconds_in(_received(outside, "m2")) == 4 * HOUR_S + size


def test_a_late_yes_is_late_on_the_mac_s_clock_set_back(root: Path) -> None:
    # With the Mac's clock set back, a yes sent a minute after the question
    # closed would reach the Mac before its close.
    step = Fault("step", 2 * HOUR_S - 30.0, size=-120.0)
    outside = _run(root, asking([("telegram", "book", "late")]), (step,))
    assert outside.made.changed == []
    closed = [e.type for e in outside.saved().every_event() if "approval_" in e.type]
    assert closed == ["approval_asked", "approval_expired"]


def test_your_question_after_the_end_on_the_mac_s_clock_keeps_its_answer(
    root: Path,
) -> None:
    # Your message comes a minute before your last word, and the Mac's
    # clock is two minutes ahead, so its question is asked after the end
    # on the Mac's wall. It is yours, not a job's, so you still say yes.
    stretch = asking([("telegram", "book", "yes")])
    [message] = stretch.messages
    late = dataclasses.replace(message, at_s=stretch.barrier[0].at_s - 60.0)
    step = Fault("step", 30.0, size=120.0)
    outside = _run(root, dataclasses.replace(stretch, messages=(late,)), (step,))
    assert [change for change, _ in outside.made.changed] == ["book"]


def test_a_sleep_past_an_outage_s_end_holds_the_start_to_the_wake(
    root: Path,
) -> None:
    outage = Fault("long_outage", HOUR_S, size=LONG_OUTAGE_S)
    sleep = Fault("sleep", HOUR_S + LONG_OUTAGE_S - 60.0, size=HOUR_S)
    outside = _run(root, _with_a_job(), (outage, sleep))
    assert outside.clock.monotonic() - outside.time.seconds == HOUR_S
    assert outside.down_s == LONG_OUTAGE_S - 60.0 + HOUR_S


def test_your_last_word_waits_for_sleeps_that_follow_one_another(
    root: Path,
) -> None:
    # The second sleep is due a few seconds before the first ends, so the
    # Mac sleeps it from the wake, and wakes long after either's own end.
    first = Fault("sleep", 3 * HOUR_S + 57.0, size=9 * HOUR_S)
    second = Fault("sleep", 4 * HOUR_S, size=9 * HOUR_S)
    _run(root, asking([]), (first, second))


def test_the_world_is_quiet_only_once_the_jobs_tick_after_the_last_wake(
    root: Path,
) -> None:
    # A sleep after your last word with no job time inside it: the service
    # starts no job for a minute after the wake, so the ticker saves its
    # horizons only then, and the world may not look quiet before.
    stretch = asking([("telegram", "book", "yes")], jobs=_with_a_job().jobs)
    sleep = Fault("sleep", 6 * HOUR_S + 5 * 60.0, size=20 * 60.0)
    _run(root, stretch, (sleep,))
