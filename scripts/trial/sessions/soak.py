"""The `soak` session: 72 hours of chat, a job each 15 minutes, kills, sleeps, drops.

Three things run side by side, each on the wall clock, since the Mac
sleeps on purpose and the loop's own clock does not count a sleep: the
plan's chat lines, one an hour through the owner link; a sample of the
process and the store every 10 minutes; and the faults, in time order.
A kill is the `kills` session's, and its start is read back the same way.
A sleep or a Wi-Fi drop waits for the Mac to be idle, and is read back:
the sleep from `pmset -g log`, the drop from Wi-Fi's power. Once the 72
hours are up and the trial is quiet, one last line, the barrier, proves
every row of the script's session was handled. The caller does the
install, the wakes, the stop, the rules and the report.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from lamplighter.app.launchd import Ran
from scripts.trial.link_client import Line, Talk, say
from scripts.trial.macos import pid_in
from scripts.trial.pmset_log import Slept, first_sleep, power_lines
from scripts.trial.restarts import Restart
from scripts.trial.sessions.kills import Trial, restart_by, wait_quiet
from scripts.trial.soak_plan import Fault, SoakPlan
from scripts.trial.soak_samples import Sample
from scripts.trial.soak_wakes import SHORTEST_DROP, SHORTEST_SLEEP, may_start

SAMPLE_EVERY = timedelta(minutes=10)
# How long a fault waits before it asks again whether the Mac is idle.
TRY_AGAIN = timedelta(minutes=10)
# How often the log of sleeps is read after a wake, and for how long.
POWER_POLL_S = 10.0
WAKE_WAIT = timedelta(minutes=5)
# How many times Wi-Fi is turned back on before the session gives up.
WIFI_TRIES = 5
WIFI_AGAIN_S = 30.0


@dataclass(frozen=True, slots=True)
class Soak:
    """What the session does to the Mac and the trial, and reads from them.

    `trial` is what the `kills` session uses. `idle_s` gives the seconds
    since the Mac's last input, or None when it cannot be read.
    `sleep_now` runs `pmset sleepnow`. `let_sleep` and `hold_awake` end
    and start again the session's hold that keeps the Mac from sleeping by
    itself. `set_wifi` turns Wi-Fi on or off, and `wifi_on` reads its
    power, or None. `power_log` gives `pmset -g log`'s text. `sample`
    reads one sample of the pid given, at the time given, with whether
    the Mac slept since the last.
    """

    trial: Trial
    idle_s: Callable[[], float | None]
    sleep_now: Callable[[], Ran]
    let_sleep: Callable[[], None]
    hold_awake: Callable[[], None]
    set_wifi: Callable[[bool], Ran]
    wifi_on: Callable[[], bool | None]
    power_log: Callable[[], str]
    sample: Callable[[int | None, datetime, bool], Sample]


@dataclass(frozen=True, slots=True)
class SleepPlayed:
    """A planned sleep: when it started, or None when skipped, and how it went.

    `waits` counts the times it waited for the Mac to be idle. `status` is
    `pmset sleepnow`'s, and `slept` the sleep and wake read back.
    """

    planned: Fault
    started_at: datetime | None
    waits: int
    status: int | None
    slept: Slept | None


@dataclass(frozen=True, slots=True)
class DropPlayed:
    """A planned Wi-Fi drop: when it started, or None when skipped, and how it went.

    `off_status` and `on_status` are the commands' that turned Wi-Fi off
    and on again, and `off_seen` and `on_seen` its power read back after
    each, None when it could not be read. A drop whose command to turn
    Wi-Fi off failed, with Wi-Fi still on, was refused, as when the
    command asks for a password, and is not waited out.
    """

    planned: Fault
    started_at: datetime | None
    waits: int
    off_status: int | None
    off_seen: bool | None
    on_status: int | None
    on_seen: bool | None


type Noted = Restart | SleepPlayed | DropPlayed | Sample


@dataclass(frozen=True, slots=True)
class Played:
    """What the session did: each fault and sample, the lines, and the barrier."""

    restarts: tuple[Restart, ...]
    sleeps: tuple[SleepPlayed, ...]
    drops: tuple[DropPlayed, ...]
    samples: tuple[Sample, ...]
    lines_ended: int
    lines: int
    quiet: bool
    barrier_ended: bool
    talk: Talk


class _Asleep:
    """Whether the session put the Mac to sleep since the last sample asked."""

    def __init__(self) -> None:
        self._since = False

    def mark(self) -> None:
        self._since = True

    def take(self) -> bool:
        was, self._since = self._since, False
        return was


async def play_soak(
    soak: Soak, plan: SoakPlan, barrier: Line, noted: Callable[[Noted], None]
) -> Played:
    """Play the plan on the running trial, then wait for quiet and send the barrier.

    `noted` is given each fault and sample as it ends, so a session stopped
    part way keeps the ones it finished.
    """
    talk, asleep = Talk(), _Asleep()
    # The first of the three to fail ends the others, so a soak whose
    # samples or lines broke at its first hour does not play on for days.
    async with asyncio.TaskGroup() as group:
        chat = group.create_task(_chat(soak, plan, talk))
        sampling = group.create_task(_samples(soak, plan, asleep, noted))
        faults = group.create_task(_faults(soak, plan, asleep, noted))
    restarts, sleeps, drops = faults.result()
    ended, samples = chat.result(), sampling.result()
    trial = soak.trial
    quiet = await wait_quiet(trial)
    barrier_ended = await say(trial.connect, trial.clock, trial.read, talk, barrier)
    return Played(
        tuple(restarts),
        tuple(sleeps),
        tuple(drops),
        tuple(samples),
        sum(ended),
        len(ended),
        quiet,
        barrier_ended,
        talk,
    )


async def _chat(soak: Soak, plan: SoakPlan, talk: Talk) -> list[bool]:
    trial = soak.trial
    ended: list[bool] = []
    for planned in plan.lines:
        await trial.clock.sleep_until(planned.at)
        line = Line(planned.native_id, planned.text)
        ended.append(await say(trial.connect, trial.clock, trial.read, talk, line))
    return ended


async def _samples(
    soak: Soak, plan: SoakPlan, asleep: _Asleep, noted: Callable[[Noted], None]
) -> list[Sample]:
    # A sample due while the Mac slept is taken once on the wake, and the
    # next is the first due after it, so a sleep makes no burst of samples.
    clock = soak.trial.clock
    taken: list[Sample] = []
    at = plan.began
    while at <= plan.ends:
        await clock.sleep_until(at)
        pid = pid_in(await asyncio.to_thread(soak.trial.printed))
        sample = await asyncio.to_thread(soak.sample, pid, clock.now(), asleep.take())
        taken.append(sample)
        noted(sample)
        done = clock.now()
        while at <= done:
            at += SAMPLE_EVERY
    return taken


async def _faults(
    soak: Soak, plan: SoakPlan, asleep: _Asleep, noted: Callable[[Noted], None]
) -> tuple[list[Restart], list[SleepPlayed], list[DropPlayed]]:
    restarts: list[Restart] = []
    sleeps: list[SleepPlayed] = []
    drops: list[DropPlayed] = []
    planned = [(at, "kill") for at in plan.kills]
    planned += [(fault.at, "sleep") for fault in plan.sleeps]
    planned += [(fault.at, "drop") for fault in plan.drops]
    faults = {fault.at: fault for fault in (*plan.sleeps, *plan.drops)}
    for at, kind in sorted(planned):
        played: Noted
        if kind == "kill":
            played = await _kill(soak, at)
            restarts.append(played)
        elif kind == "sleep":
            played = await _sleep(soak, faults[at], asleep)
            sleeps.append(played)
        else:
            played = await _drop(soak, faults[at])
            drops.append(played)
        noted(played)
    return restarts, sleeps, drops


async def _kill(soak: Soak, at: datetime) -> Restart:
    trial = soak.trial
    await trial.clock.sleep_until(at)
    return await restart_by(trial, "kill", None, trial.kill)


async def _when_idle(
    soak: Soak, fault: Fault, shortest: timedelta
) -> tuple[datetime | None, int]:
    # When the fault started, or None when it was skipped, and how many
    # times it waited for the Mac to be idle first.
    clock = soak.trial.clock
    await clock.sleep_until(fault.at)
    waits = 0
    while True:
        now = clock.now()
        start = may_start(fault, shortest, now, await asyncio.to_thread(soak.idle_s))
        if start == "start":
            return now, waits
        if start == "skip":
            return None, waits
        waits += 1
        await clock.sleep_until(now + TRY_AGAIN)


async def _sleep(soak: Soak, fault: Fault, asleep: _Asleep) -> SleepPlayed:
    started, waits = await _when_idle(soak, fault, SHORTEST_SLEEP)
    if started is None:
        return SleepPlayed(fault, None, waits, None, None)
    soak.let_sleep()
    try:
        ran = await asyncio.to_thread(soak.sleep_now)
        if ran.status == 0:
            asleep.mark()
        # The wake armed for this sleep ends it, so the script, asleep with
        # the Mac, carries on from here only after it.
        await soak.trial.clock.sleep_until(fault.ends)
    finally:
        soak.hold_awake()
    slept = await _slept_since(soak, started) if ran.status == 0 else None
    return SleepPlayed(fault, started, waits, ran.status, slept)


async def _slept_since(soak: Soak, started: datetime) -> Slept | None:
    # The log's lines are to the second, so the sleep's own line may carry
    # the second the session started it in.
    clock = soak.trial.clock
    since = started.replace(microsecond=0)
    end = clock.now() + WAKE_WAIT
    while True:
        text = await asyncio.to_thread(soak.power_log)
        slept = first_sleep(power_lines(text, since))
        if slept is not None or clock.now() >= end:
            return slept
        await clock.sleep(POWER_POLL_S)


async def _drop(soak: Soak, fault: Fault) -> DropPlayed:
    started, waits = await _when_idle(soak, fault, SHORTEST_DROP)
    if started is None:
        return DropPlayed(fault, None, waits, None, None, None, None)
    refused = False
    try:
        off = await asyncio.to_thread(soak.set_wifi, False)
        off_seen = await asyncio.to_thread(soak.wifi_on)
        refused = off.status != 0 and off_seen is True
        if not refused:
            await soak.trial.clock.sleep_until(fault.ends)
    finally:
        # Wi-Fi is turned back on even when the session stops part way,
        # from the moment the command that turns it off may have run.
        on_status, on_seen = (None, None) if refused else await _wifi_back(soak)
    return DropPlayed(fault, started, waits, off.status, off_seen, on_status, on_seen)


async def _wifi_back(soak: Soak) -> tuple[int | None, bool | None]:
    # The last command's status and the power read after it.
    ran = await asyncio.to_thread(soak.set_wifi, True)
    seen = await asyncio.to_thread(soak.wifi_on)
    tries = 1
    while seen is not True and tries < WIFI_TRIES:
        await soak.trial.clock.sleep(WIFI_AGAIN_S)
        ran = await asyncio.to_thread(soak.set_wifi, True)
        seen = await asyncio.to_thread(soak.wifi_on)
        tries += 1
    return ran.status, seen
