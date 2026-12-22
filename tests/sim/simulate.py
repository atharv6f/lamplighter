"""Running a stretch: the service's processes on the jumping loop, in its outside world.

Each process runs the whole service, `run_service`, built anew from the
store's folder and the outside world, on a new `VirtualLoop` over the
stretch's one `LoopTime`. Every port it is built with is counted, so
the crash points a run passes are known. A process ends at the plan's
next kill, at its next polite stop, at your resume of it from safe mode,
when it exits because a store failed, or once the world is quiet or past
its deadline. The service is down for a while between two processes, and
the last runs until the world is quiet.
"""

import asyncio
import random
import signal
from collections import deque

from lamplighter.app.launchd import THROTTLE_S
from lamplighter.app.link import BEGAN
from lamplighter.app.safe_mode import clear_starts
from lamplighter.app.service import EXIT_STORE, ServiceParts, run_service
from lamplighter.app.ticker import TICK_S, WAKE_SETTLE_S
from lamplighter.core.event_types import NOTICE_SAVED
from tests.faults.hook import FaultHook, Point
from tests.faults.plan import Fault, FaultKind, FaultPlan
from tests.invariants import problems
from tests.kill_kit import Killed
from tests.port_counter import Counter
from tests.service_table.world import (
    check_unlocked,
    end_what_is_left,
    end_where_waiting,
    frozen,
    frozen_at_once,
)
from tests.sim.call_faults import CallFaults
from tests.sim.loop import VirtualLoop
from tests.sim.outside import (
    Ending,
    Outside,
    barrier_from,
    deadline,
    is_quiet,
    put_outside_faults,
    quiet_now,
)
from tests.sim.service_parts import Opened, service_parts
from tests.sim.time_faults import TimeFaults, last_wake
from tests.store_reading import read_notices

# The kinds of fault that end a process at their time, as a polite stop.
_STOPS: tuple[FaultKind, ...] = ("stop", "long_outage")
# The kinds of fault played that last a while from their time.
_LASTING: tuple[FaultKind, ...] = ("failure", "offline", "model_down", "long_outage")
# How often, on the clock, the world looks whether all is done.
LOOK_S = 60.0
# launchd starts the service at most once in this many seconds: after a
# stop, and after an exit because a store failed, it starts it again once
# that long has passed since the last start.
RESTART_S = float(THROTTLE_S)
# You type `service resume` this long after safe mode's notice, at the least
# and at the most, and the service is down only for its restart.
RESUME_S = (10 * 60.0, 2 * 3600.0)


def run_calm(outside: Outside) -> None:
    """Run the stretch with no fault: one process, until the world is quiet."""
    simulate(outside, FaultPlan(outside.stretch.seed, ()))


def simulate(outside: Outside, plan: FaultPlan) -> None:
    """Run processes, each ended by the plan's next kill or stop, until all is done.

    The plan's faults that a call meets, those of Telegram and the
    network, and the Mac's sleeps and steps of its clock, are the world's
    through every process, and your last word comes once every fault with
    a time is past. A long outage is a stop with the service down for its
    length. A kill whose write was passed
    before its process could reach it, or a stop whose time passed while
    the service was down, is not met.
    """
    outside.faults = CallFaults(plan.faults)
    outside.time_faults = TimeFaults(plan.faults)
    put_outside_faults(outside, plan.faults)
    barrier_from(outside, _all_past(plan))
    kills = deque(fault for fault in plan.faults if fault.kind == "kill")
    stops = deque(fault for fault in plan.faults if fault.kind in _STOPS)
    most = most_processes(plan)
    for _ in range(most):
        _drop_passed(outside, kills, stops)
        kill = kills[0] if kills else None
        stop = stops[0] if stops else None
        started = outside.clock.monotonic()
        ending = run_process(outside, kill, stop)
        lasted = outside.clock.monotonic() - started
        outside.endings.append(ending)
        if ending == "killed":
            assert kill is not None and kill.size is not None
            outside.kills_met.append(kills.popleft())
            _down(outside, kill.size)
        elif ending == "stopped":
            stopped = stops.popleft()
            outage = stopped.size if stopped.kind == "long_outage" else None
            _down(outside, RESTART_S if outage is None else outage)
        elif ending == "exited":
            _down(outside, max(0.0, RESTART_S - lasted))
        elif ending == "resumed":
            assert clear_starts(outside.store) is None
            _down(outside, RESTART_S)
        else:
            return
    outside.wrong.append(f"more than {most} processes started")


def most_processes(plan: FaultPlan) -> int:
    """Give the most processes a run of `plan` that is not stuck can start.

    A kill, a stop or a long outage ends one process. A store failure ends
    the process that meets it, and then every start while it lasts, safe
    mode's too, as a start reads the stores before it takes a message. A
    start comes at least `RESTART_S` after the one before it, as a drawn
    kill keeps the service down at least that long, so a failure of `size`
    seconds ends at most `size // RESTART_S + 2` processes: the one it
    met, and those started while it lasted. You resume safe mode at most
    once after each of those ends, and the last process ends the run.
    """
    ends = 0
    for fault in plan.faults:
        if fault.kind == "kill" or fault.kind in _STOPS:
            ends += 1
        elif fault.kind == "failure":
            assert fault.size is not None, fault
            ends += int(fault.size // RESTART_S) + 2
    return 2 * ends + 1


def _all_past(plan: FaultPlan) -> float:
    # The true seconds by which every fault that lasts a while has ended:
    # those above, and the Mac's sleeps, which may follow one another, with
    # the minute after the last wake in which the service starts no job and
    # the tick that ends it. Every other fault's time falls in the
    # stretch's days, before your last word, and is a moment, or a write's
    # count for a kill.
    woke = last_wake(plan.faults)
    ends = [woke + WAKE_SETTLE_S + TICK_S if woke else 0.0]
    for fault in plan.faults:
        if fault.kind in _LASTING:
            assert fault.size is not None, fault
            ends.append(fault.at + fault.size)
    return max(ends)


def stretch_problems(outside: Outside) -> list[str]:
    """Give every failure of the world in the stretch's run, then every rule it broke.

    The world's own come first, as a report names the first line: a run
    the world cut short breaks rules that only show where it stopped.
    """
    found = [f"outside: {line}" for line in outside.wrong]
    found += problems(outside.saved(), outside.seen(), outside.expected())
    if outside.quiet_at is None:
        found.append("went_quiet: work was left at the deadline")
    return found


def _drop_passed(outside: Outside, kills: deque[Fault], stops: deque[Fault]) -> None:
    # A kill counts the writes of the whole run, so one at a write already
    # passed can no longer come, nor a stop at a time already passed.
    while kills and kills[0].at <= len(outside.passed):
        kills.popleft()
    while stops and stops[0].at <= outside.clock.monotonic():
        stops.popleft()


def _down(outside: Outside, seconds: float) -> None:
    # The service is down for `seconds` of the true time, or until the
    # Mac wakes from a sleep that runs past them, as launchd starts nothing
    # on a Mac asleep. The sleeps and steps due in that while are played at
    # their times.
    clock = outside.clock
    started = clock.monotonic()
    end = started + seconds
    while (at := outside.time_faults.next_at()) is not None and at < end:
        outside.time.advance(max(0.0, at - clock.monotonic()))
        outside.time_faults.play_due(clock)
    outside.time.advance(max(0.0, end - clock.monotonic()))
    outside.down_s += clock.monotonic() - started


def _safe_mode_shown(outside: Outside) -> bool:
    # The Mac app shows safe mode's notice until one says it was left. A
    # start again in safe mode tells it no more, and you still know.
    for event in reversed(read_notices(outside.store)):
        if event.type == NOTICE_SAVED and event.payload["notice_kind"] == "safe_mode":
            episode = event.payload["episode"]
            return isinstance(episode, str) and episode.endswith(BEGAN)
    return False


def _resume_wait(outside: Outside) -> float:
    # How long after safe mode's notice you type `service resume`, which
    # empties the starts and starts the service again, as the notice asks.
    # It is drawn from the stretch's seed and the count of resumes so far,
    # so a run gives the same waits each time.
    resumes = outside.endings.count("resumed")
    return random.Random(f"{outside.stretch.seed} resume {resumes}").uniform(*RESUME_S)


def run_process(outside: Outside, kill: Fault | None, stop: Fault | None) -> Ending:
    """Run one process to its end, at `kill`'s write or `stop`'s time if it comes.

    A kill stops the loop where the process is, and each of its tasks then
    ends where it waits, as at a death.
    """
    loop = VirtualLoop(outside.time)
    # What the last process saw is not this one's: it has yet to be quiet,
    # and yet to show safe mode's notice.
    outside.quiet_at, outside.safe = None, False
    kills: list[Point] = []
    if kill is not None:
        assert kill.side is not None
        kills.append((int(kill.at), kill.side))
    hook = FaultHook(
        outside.passed, kills, die=frozen(loop), die_at_once=frozen_at_once(loop)
    )
    # Each call that found its store down. The monotonic clock counts the
    # true seconds a store's failure is timed on.
    down: list[str] = []

    def store_down(call: str) -> bool:
        if not outside.faults.store_down(call, outside.clock.monotonic()):
            return False
        down.append(call)
        return True

    counter = Counter(hook=hook, hook_at_once=hook.at_once, fails=store_down)
    opened = Opened()
    outside.held.append([])
    parts = service_parts(outside, counter, lambda: not hook.dead, opened)
    endings: list[Ending] = []
    stop_at = stop.at if stop is not None else None
    code: int | None = None
    try:
        code = loop.run_until_complete(_process(outside, parts, stop_at, endings))
        # Before the exit is judged, so a run that fails here leaves no
        # task to run its way out later, on a closed loop.
        end_what_is_left(loop)
        # The service exits so when a store fails: only a planned failure
        # may do it, or it hides a store that went wrong on its own.
        planned = code == EXIT_STORE and bool(down)
        assert code == 0 or planned, f"the service ended with exit code {code}"
    except (RuntimeError, Killed):
        # The kill stops the loop before the service's task ends, or ends
        # that task with `Killed` at a call that does not wait.
        if not hook.dead:
            raise
        end_where_waiting(loop)
        # As the system closes a dead process's files. No transaction is
        # open here, as each is one call with no wait in it, so nothing
        # is rolled back: the close keeps a run from holding every dead
        # process's connections open.
        opened.close()
    finally:
        loop.close()
    check_unlocked(outside.store)
    # A kill may come during the polite stop of another end, and then the
    # process died all the same. A store that failed ends the service
    # before or during a stop.
    if hook.dead:
        return "killed"
    return "exited" if code == EXIT_STORE else endings[0]


async def _process(
    outside: Outside, parts: ServiceParts, stop_at: float | None, endings: list[Ending]
) -> int:
    watcher = asyncio.ensure_future(_stop_at_an_end(outside, stop_at, endings))
    # The world's sleeps and steps come while the process lives.
    times = asyncio.ensure_future(outside.time_faults.play(outside.clock))
    times.add_done_callback(lambda task: _kept_failure(outside, task))
    try:
        return await run_service(outside.config, parts)
    finally:
        watcher.cancel()
        times.cancel()


def _kept_failure(outside: Outside, task: asyncio.Task[None]) -> None:
    # Nothing awaits the task that plays the faults of time, so its
    # failure is kept as a problem: asyncio would only log it.
    if not task.cancelled() and task.exception() is not None:
        outside.wrong.append(f"the faults of time failed: {task.exception()!r}")


async def _stop_at_an_end(
    outside: Outside, stop_at: float | None, endings: list[Ending]
) -> None:
    # Stops the service politely, as launchd does, at the first end that
    # comes. Nothing awaits this task, so its own failure is kept and the
    # service still stops: else the run would go on forever.
    try:
        endings.append(await _until_an_end(outside, stop_at))
    except Exception as error:
        outside.wrong.append(f"the look for quiet failed: {error!r}")
        endings.append("deadline")
    signal.raise_signal(signal.SIGTERM)


async def _until_an_end(outside: Outside, stop_at: float | None) -> Ending:
    # It first waits, so the service has its handler. A stop's time and the
    # resume's are on the true time, which the monotonic clock counts. In
    # safe mode the service stays up, taking your messages and answering
    # with its notice, until you resume it: it is never the last process.
    clock = outside.clock
    resume_at: float | None = None
    while True:
        ends = [at for at in (stop_at, resume_at) if at is not None]
        wait = min([LOOK_S, *(at - clock.monotonic() for at in ends)])
        await clock.sleep(max(wait, 1.0))
        if stop_at is not None and clock.monotonic() >= stop_at:
            return "stopped"
        if resume_at is not None and clock.monotonic() >= resume_at:
            return "resumed"
        if outside.safe or _safe_mode_shown(outside):
            resume_at = resume_at or clock.monotonic() + _resume_wait(outside)
            continue
        if is_quiet(outside):
            quiet_now(outside)
            return "quiet"
        if outside.true_clock.now() >= deadline(outside):
            return "deadline"
