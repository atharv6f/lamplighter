"""A stretch's processes, each ended by a kill, a polite stop or safe mode."""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from datetime import timedelta
from pathlib import Path

import pytest

from tests.faults.hook import FaultHook, Passed, Point
from tests.faults.plan import Fault, FaultPlan, Side
from tests.sim import simulate
from tests.sim.made_up_stretches import HOUR_S, asking
from tests.sim.outside import Ending, Outside, deadline, new_outside
from tests.sim.simulate import (
    LOOK_S,
    RESTART_S,
    most_processes,
    run_calm,
    stretch_problems,
)
from tests.sim.stretch import Stretch

# A kill's wait before the next start: a minute, so the starts of a test
# with many kills come close together.
DELAY_S = 60.0


def _stretch() -> Stretch:
    return asking([("telegram", "book", "yes"), ("terminal", "post", "yes")])


def _calls(root: Path) -> list[str]:
    # The call of each write of the stretch's calm run, in order.
    outside = new_outside(_stretch(), root / "calm")
    run_calm(outside)
    return [passed.call for passed in outside.passed]


def _first_of_your_message(calls: list[str]) -> int:
    # The number of the first write that comes with your first message. The
    # writes before it are the start's own, at the stretch's first moment.
    return calls.index("conversations.set_current") + 1


def _run(root: Path, faults: tuple[Fault, ...]) -> Outside:
    outside = new_outside(_stretch(), root / "faults")
    simulate.simulate(outside, FaultPlan(1, faults))
    assert stretch_problems(outside) == []
    return outside


@pytest.mark.parametrize("side", ["before", "after"])
def test_a_kill_ends_its_process_at_its_write(
    root: Path, side: Side, monkeypatch: pytest.MonkeyPatch
) -> None:
    armed: list[list[Point]] = []

    class Armed(FaultHook):
        # The hook, telling which kills each process was given.
        def __init__(
            self,
            passed: list[Passed],
            kills: Sequence[Point],
            die: Callable[[], Awaitable[None]],
            die_at_once: Callable[[], None],
        ) -> None:
            armed.append(list(kills))
            super().__init__(passed, kills, die, die_at_once)

    monkeypatch.setattr(simulate, "FaultHook", Armed)
    calls = _calls(root)
    # A write in the middle of the run, so the next process has work left.
    number = len(calls) // 2
    kill = Fault("kill", number, side, calls[number - 1], DELAY_S)
    outside = _run(root, (kill,))
    assert outside.endings == ["killed", "quiet"]
    # The calm run's process, the killed one, and the one after it.
    assert armed == [[], [(number, side)], []]
    # The write the process died at is the planned one, counted as the
    # calm run counts, and the next process went on past it.
    assert outside.passed[number - 1].call == calls[number - 1]
    assert len(outside.passed) > number
    assert outside.down_s == DELAY_S


def test_a_reply_drawn_before_its_outbox_row_is_shown_and_ends_quiet(
    root: Path,
) -> None:
    # The process dies once the terminal's reply is saved and before its
    # outbox row is. The next one first ends the Telegram run it finds
    # open, so the terminal draws the reply while it still has no row.
    stretch = asking([("telegram", "book", "yes"), ("terminal", "book", "yes")])
    phone, terminal = stretch.messages
    close = (
        dataclasses.replace(phone, at_s=2 * HOUR_S + 3),
        dataclasses.replace(terminal, at_s=2 * HOUR_S),
    )
    stretch = dataclasses.replace(stretch, messages=close)
    calm = new_outside(stretch, root / "calm")
    run_calm(calm)
    call = "log.append reply_ready"
    number = [passed.call for passed in calm.passed].index(call) + 1
    outside = new_outside(stretch, root / "faults")
    kill = Fault("kill", number, "after", call, DELAY_S)
    simulate.simulate(outside, FaultPlan(1, (kill,)))
    assert stretch_problems(outside) == []
    assert outside.endings == ["killed", "quiet"]


def test_a_polite_stop_ends_its_process_at_its_time(root: Path) -> None:
    stop = Fault("stop", 3 * HOUR_S)
    outside = _run(root, (stop,))
    assert outside.endings == ["stopped", "quiet"]
    assert outside.down_s == RESTART_S


def test_a_kill_already_passed_is_not_met(root: Path) -> None:
    # The second kill is at the same write, after it: the first process
    # died before it, and the next counts on past it. The third is later.
    calls = _calls(root)
    number = len(calls) // 2
    kills = (
        Fault("kill", number, "before", calls[number - 1], DELAY_S),
        Fault("kill", number, "after", calls[number - 1], DELAY_S),
        Fault("kill", number + 5, "after", calls[number + 4], DELAY_S),
    )
    # The kill after it still comes.
    assert _run(root, kills).endings == ["killed", "killed", "quiet"]


def test_a_stop_while_the_service_is_down_is_not_met(root: Path) -> None:
    calls = _calls(root)
    # The first writes come with your first message, two hours on. The kill
    # there keeps the service down for two hours, past the stop's time.
    number = _first_of_your_message(calls)
    kill = Fault("kill", number, "after", calls[number - 1], 2 * HOUR_S)
    stop = Fault("stop", 3 * HOUR_S)
    assert _run(root, (kill, stop)).endings == ["killed", "quiet"]


def test_a_kill_in_a_polite_stop_ends_its_process_as_killed(root: Path) -> None:
    # The stop comes before your first message, and the service's stop
    # passes the kill's write on its way out: the process died all the same.
    calls = _calls(root)
    number = _first_of_your_message(calls)
    kill = Fault("kill", number, "after", calls[number - 1], DELAY_S)
    stop = Fault("stop", 1.5 * HOUR_S)
    outside = _run(root, (kill, stop))
    assert outside.endings == ["killed", "quiet"]
    assert outside.down_s == DELAY_S


def test_the_deadline_moves_on_by_the_time_the_service_was_down(root: Path) -> None:
    outside = new_outside(_stretch(), root)
    before = deadline(outside)
    outside.down_s = 2 * HOUR_S
    assert deadline(outside) == before + timedelta(hours=2)


def test_starts_close_together_are_resumed_from_safe_mode(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first process works until your first message, two hours on, and
    # by then has cleared its start as settled. Each next one dies at its
    # first write, the message again, so three start a minute apart and
    # the one after them is in safe mode, which takes your message again
    # and answers with its notice. You type `service resume` five minutes
    # on, while those starts still count, so only the resume's emptying of
    # them lets the process after it do the stretch's work.
    wait = 5 * 60.0
    monkeypatch.setattr(simulate, "RESUME_S", (wait, wait))
    lasted: list[float] = []
    real = simulate.run_process

    def timed(outside: Outside, kill: Fault | None, stop: Fault | None) -> Ending:
        began = outside.clock.monotonic()
        ending = real(outside, kill, stop)
        lasted.append(outside.clock.monotonic() - began)
        return ending

    monkeypatch.setattr(simulate, "run_process", timed)
    calls = _calls(root)
    kills = tuple(
        Fault("kill", number, "after", calls[number - 1], DELAY_S)
        for number in (1, 2, 3, 4)
    )
    outside = _run(root, kills)
    assert outside.endings == ["killed"] * 4 + ["resumed", "quiet"]
    assert not outside.safe
    # The service stays up in safe mode until you resume it.
    assert lasted[-2] >= wait
    assert outside.down_s == 4 * DELAY_S + RESTART_S


def test_a_safe_start_again_is_resumed_as_soon_as_the_first(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Safe mode is stopped two minutes in, and the start after it is safe
    # mode again. It tells nothing new, as the notice of its stretch is
    # already saved, and you still resume it after your usual wait.
    wait = 5 * 60.0
    monkeypatch.setattr(simulate, "RESUME_S", (wait, wait))
    began: list[float] = []
    lasted: list[float] = []
    real = simulate.run_process

    def timed(outside: Outside, kill: Fault | None, stop: Fault | None) -> Ending:
        began.append(outside.clock.monotonic())
        ending = real(outside, kill, stop)
        lasted.append(outside.clock.monotonic() - began[-1])
        return ending

    monkeypatch.setattr(simulate, "run_process", timed)
    calls = _calls(root)
    kills = tuple(
        Fault("kill", number, "after", calls[number - 1], DELAY_S)
        for number in (1, 2, 3, 4)
    )
    _run(root / "first", kills)
    safe_at = began[4]
    began.clear()
    lasted.clear()
    stop = Fault("stop", safe_at + 2 * 60.0)
    outside = _run(root / "second", (*kills, stop))
    assert outside.endings == ["killed"] * 4 + ["stopped", "resumed", "quiet"]
    # The second safe process waits for your resume, not past it.
    assert wait <= lasted[5] < wait + 2 * LOOK_S


def test_a_store_failing_for_long_ends_every_start_until_it_is_back(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The log fails from the first moment for 400 seconds. Each start reads
    # it first and exits, safe mode's starts too, once every `RESTART_S`.
    # Once it is back, safe mode waits for your resume, and the start after
    # it does the stretch's work. That is more processes than the plan has
    # faults, by far, and the run is not stuck.
    monkeypatch.setattr(simulate, "RESUME_S", (5 * 60.0, 5 * 60.0))
    seconds = 400.0
    outside = _run(root, (Fault("failure", 0.0, target="log", size=seconds),))
    exits = outside.endings.count("exited")
    assert outside.endings == ["exited"] * exits + ["resumed", "quiet"]
    assert exits >= seconds // RESTART_S


def test_most_processes_counts_a_failure_s_starts_and_a_resume_after_each_end() -> None:
    plan = FaultPlan(
        1,
        (
            Fault("kill", 5, "after", "log.append", DELAY_S),
            Fault("stop", 100.0),
            Fault("failure", 200.0, target="jobs", size=95.0),
        ),
    )
    # A kill, a stop, and a failure of 95 seconds: the process it meets, and
    # up to ten started while it lasts, ten seconds apart from its start.
    ends = 1 + 1 + (1 + 10)
    assert most_processes(plan) == 2 * ends + 1


def test_a_failure_of_the_world_comes_before_the_rules_it_breaks(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A report names the first line, which must say the world cut the run
    # short, not that a message it never gave the service was lost.
    def broken(*_: object) -> list[str]:
        return ["messages_once: x"]

    monkeypatch.setattr(simulate, "problems", broken)
    outside = new_outside(_stretch(), root)
    run_calm(outside)
    outside.wrong.append("made-up failure")
    assert stretch_problems(outside) == ["outside: made-up failure", "messages_once: x"]


def test_safe_mode_seen_by_an_earlier_process_does_not_end_the_next(
    root: Path,
) -> None:
    outside = new_outside(_stretch(), root)
    outside.safe = True
    run_calm(outside)
    assert outside.endings == ["quiet"]
    assert stretch_problems(outside) == []


def test_quiet_seen_by_a_killed_process_is_not_kept(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first process is quiet, then dies at the last write of its polite
    # stop. The next never is, so the run must end as stuck.
    real = simulate.is_quiet

    def first_only(outside: Outside) -> bool:
        return real(outside) if not outside.endings else False

    monkeypatch.setattr(simulate, "is_quiet", first_only)
    calls = _calls(root)
    kill = Fault("kill", len(calls), "after", calls[-1], DELAY_S)
    outside = new_outside(_stretch(), root / "faults")
    simulate.simulate(outside, FaultPlan(1, (kill,)))
    assert outside.endings == ["killed", "deadline"]
    assert "went_quiet: work was left at the deadline" in stretch_problems(outside)
