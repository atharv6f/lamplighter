"""The `kills` session: the trial killed and kickstarted while it works, then checked.

The made-up lines go through the socket one at a time while the kills and
kickstarts of the plan land. Once both are done and the trial is quiet,
one last line, the barrier, proves every row of the script's session
before it was handled. Then the trial is stopped politely and the store is
checked. The caller does the install and the report.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from lamplighter.ports import Clock
from scripts.trial.kills_plan import KillsPlan
from scripts.trial.macos import pid_in, runs_in
from scripts.trial.restarts import Restart
from scripts.trial.socket_client import Line, ReadStore, Talk, say
from tests.service_table.scripted_terminal import Connect

# How often the script asks whether a run is open, and reads launchd.
POLL_S = 1.0
# How long the script waits for launchd's next start, and for its line in
# the file of starts.
START_S = 60.0
# How long the script waits for the trial to be quiet before the barrier.
QUIET_S = 1800.0
QUIET_POLL_S = 10.0


@dataclass(frozen=True, slots=True)
class Trial:
    """What the session does to the trial and reads from it.

    `printed` gives `launchctl print`'s text for the trial. `last_start`
    gives the time and pid on the last line of `<store>/starts`, or None.
    `run_open` asks the trial's status whether a run is open. `kill` and
    `kickstart` are given the running pid: launchd's kickstart needs only
    the label, and takes it to restart that process. Each says whether it
    reached the process: a pid read a moment before may have gone. `quiet`
    says whether the store has no job run open and no row left to send.
    """

    clock: Clock
    connect: Connect
    read: ReadStore
    printed: Callable[[], str]
    last_start: Callable[[], tuple[datetime, int] | None]
    run_open: Callable[[], Awaitable[bool]]
    kill: Callable[[int], bool]
    kickstart: Callable[[int], bool]
    quiet: Callable[[], bool]


@dataclass(frozen=True, slots=True)
class Played:
    """What the session did: each restart, how many lines ended, and the barrier.

    `talk` is what the script saw in its session.
    """

    restarts: tuple[Restart, ...]
    lines_ended: int
    lines: int
    quiet: bool
    barrier_ended: bool
    talk: Talk


async def play_kills(
    trial: Trial, plan: KillsPlan, barrier: Line, restarted: Callable[[Restart], None]
) -> Played:
    """Play the plan on the running trial, then wait for quiet and send the barrier.

    `restarted` is given each restart as it ends, so a session stopped part
    way keeps the ones it finished.
    """
    talk = Talk()
    began = trial.clock.monotonic()
    chat = asyncio.ensure_future(_chat(trial, plan, talk, began))
    restarts = await _faults(trial, plan, began, restarted)
    ended = await chat
    quiet = await wait_quiet(trial)
    barrier_ended = await say(trial.connect, trial.clock, trial.read, talk, barrier)
    return Played(tuple(restarts), sum(ended), len(ended), quiet, barrier_ended, talk)


async def _chat(trial: Trial, plan: KillsPlan, talk: Talk, began: float) -> list[bool]:
    ended: list[bool] = []
    for planned in plan.lines:
        await _until(trial.clock, began + planned.at_s)
        line = Line(planned.native_id, planned.text)
        ended.append(await say(trial.connect, trial.clock, trial.read, talk, line))
    return ended


async def _faults(
    trial: Trial, plan: KillsPlan, began: float, restarted: Callable[[Restart], None]
) -> list[Restart]:
    restarts: list[Restart] = []
    for from_s, until_s in plan.kill_windows:
        await _until(trial.clock, began + from_s)
        run_open = await _open_by(trial, began + until_s)
        restarts.append(await restart_by(trial, "kill", run_open, trial.kill))
        restarted(restarts[-1])
    for at_s in plan.kickstarts_at_s:
        await _until(trial.clock, began + at_s)
        restarts.append(await restart_by(trial, "kickstart", None, trial.kickstart))
        restarted(restarts[-1])
    return restarts


async def _open_by(trial: Trial, end: float) -> bool:
    # Whether a run opened before `end`, asked once a second.
    while not await trial.run_open():
        if trial.clock.monotonic() >= end:
            return False
        await trial.clock.sleep(POLL_S)
    return True


async def restart_by(
    trial: Trial, kind: str, run_open: bool | None, act: Callable[[int], bool]
) -> Restart:
    """Kill or kickstart the running process, and read the start that follows.

    `act` kills or kickstarts the process whose pid it is given. One it did
    not reach is no process the restart can be judged on.
    """
    # `act` runs in a thread: launchd holds a kickstart until the old
    # process has exited, and the chat goes on meanwhile.
    before = trial.printed()
    old_pid, runs_before = pid_in(before), runs_in(before)
    at = trial.clock.now()
    if old_pid is None or not await asyncio.to_thread(act, old_pid):
        return Restart(kind, at, run_open, None, None, runs_before, None, None)
    after = await _new_process(trial, old_pid)
    new_pid = pid_in(after) if after is not None else None
    runs_after = runs_in(after) if after is not None else None
    started_at = await _start_of(trial, new_pid) if new_pid is not None else None
    return Restart(
        kind, at, run_open, old_pid, new_pid, runs_before, runs_after, started_at
    )


async def _new_process(trial: Trial, old_pid: int) -> str | None:
    # launchd's text once it names a pid other than `old_pid`.
    end = trial.clock.monotonic() + START_S
    while trial.clock.monotonic() < end:
        printed = trial.printed()
        if pid_in(printed) not in (None, old_pid):
            return printed
        await trial.clock.sleep(POLL_S)
    return None


async def _start_of(trial: Trial, pid: int) -> datetime | None:
    # The time of the start that `pid` wrote as the last line of starts.
    end = trial.clock.monotonic() + START_S
    while trial.clock.monotonic() < end:
        last = trial.last_start()
        if last is not None and last[1] == pid:
            return last[0]
        await trial.clock.sleep(POLL_S)
    return None


async def wait_quiet(trial: Trial) -> bool:
    """Wait for the store to have no run open and no row to send: False at the limit."""
    end = trial.clock.monotonic() + QUIET_S
    while not trial.quiet():
        if trial.clock.monotonic() >= end:
            return False
        await trial.clock.sleep(QUIET_POLL_S)
    return True


async def _until(clock: Clock, moment: float) -> None:
    wait = moment - clock.monotonic()
    if wait > 0:
        await clock.sleep(wait)
