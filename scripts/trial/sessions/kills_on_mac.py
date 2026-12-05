"""The `kills` session on the Mac: its install, its trial, its rules and its report.

The report holds the seed, the plan's times, each restart's pids, runs and
times, counts, and the names of the rules the checker found broken. It
never holds a line's text or a reply.
"""

import asyncio
import os
import signal
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app.chat import service_frame_bytes
from lamplighter.app.config import Config
from lamplighter.app.safe_mode import STARTS_FILE, kept_starts
from lamplighter.app.service_commands import (
    BOOTOUT_S,
    MAIN_SETTINGS,
    installed_clone,
    main_store,
)
from lamplighter.app.socket_client import NO_STATUS, ask_status
from lamplighter.ports import JsonObject
from scripts.trial.kills_plan import KillsPlan
from scripts.trial.mac_checker import mac_problems
from scripts.trial.macos import TRIAL_LABEL, Run, print_trial
from scripts.trial.report import Report
from scripts.trial.restarts import Restart, restart_wrong, start_after
from scripts.trial.sessions.kills import Played, Trial
from scripts.trial.socket_client import Line, Talk
from tests.invariants import Saved, open_jobs
from tests.service_table.scripted_terminal import Connect
from tests.store_reading import read_saved

WORKING = "Working:"
JOBS_NAME = "jobs.toml"
_UNSENT = ("pending", "sending")


@dataclass(frozen=True, slots=True)
class OnMac:
    """Where the session works: the Mac's commands, your user id, the trial's store."""

    run: Run
    uid: int
    store: Path
    frame_bytes: int


def on_mac(run: Run, config: Config) -> OnMac:
    """Give the session's place for the trial's settings."""
    store = Path(config.store.dir)
    return OnMac(run, os.getuid(), store, service_frame_bytes(config))


def connect_to(mac: OnMac) -> Connect:
    """Give a new connection to the trial's socket each time, with its frame limit."""

    async def connect() -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        socket = mac.store / SOCKET_FILE
        return await asyncio.open_unix_connection(socket, limit=mac.frame_bytes)

    return connect


def trial_of(mac: OnMac) -> Trial:
    """Give the running trial as the session acts on it."""
    socket = mac.store / SOCKET_FILE

    async def run_open() -> bool:
        return is_working(await ask_status(socket, mac.frame_bytes))

    def kickstart(_pid: int) -> bool:
        target = f"gui/{mac.uid}/{TRIAL_LABEL}"
        # launchd holds a kickstart that kills until the old process exits.
        return mac.run(["launchctl", "kickstart", "-k", target], BOOTOUT_S).status == 0

    return Trial(
        clock=SystemClock(),
        connect=connect_to(mac),
        read=lambda: read_saved(mac.store),
        printed=lambda: print_trial(mac.run, mac.uid).output,
        last_start=lambda: last_start(mac.store, datetime.now(UTC)),
        run_open=run_open,
        kill=kill,
        kickstart=kickstart,
        quiet=lambda: is_quiet(read_saved(mac.store)),
    )


def kill(pid: int) -> bool:
    """Send `kill -9` to `pid`, and say whether it was there to take it."""
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return False
    return True


def is_working(status: str | None) -> bool:
    """Say whether a status text shows a run open."""
    if status is None:
        return False
    return any(line.startswith(WORKING) for line in status.splitlines())


def is_quiet(saved: Saved) -> bool:
    """Say whether the store has no job run open and no row left to send."""
    return not open_jobs(saved) and not any(
        row.state in _UNSENT for row in saved.outbox
    )


def last_start(store: Path, now: datetime) -> tuple[datetime, int] | None:
    """Give the time and pid of the last start in the store's file of starts."""
    try:
        lines = (store / STARTS_FILE).read_bytes().splitlines()
    except FileNotFoundError:
        return None
    starts = kept_starts(lines, now)
    return (starts[-1].at, starts[-1].pid) if starts else None


async def your_instance_in_the_way(
    home: Path, clone: Path, frame_bytes: int
) -> str | None:
    """Give why your own instance stops the session now, or None when it does not.

    Your instance's store is read from the settings of the clone your
    installed service runs, as the trial's install reads it, and its status
    asked over its socket. No settings, or no service answering, is no run
    open. Settings that cannot be read, or a service that does not give its
    status, stop the session, since a run of yours may be open.
    """
    clone_of_yours = installed_clone(home, clone)
    if isinstance(clone_of_yours, str):
        return clone_of_yours
    store = main_store(home, clone_of_yours / MAIN_SETTINGS)
    if store is None or isinstance(store, str):
        return store
    status = await ask_status(store / SOCKET_FILE, frame_bytes)
    if status == NO_STATUS:
        return f"Your own instance: {NO_STATUS}"
    if is_working(status):
        return "Your own instance has a run open. Try again once it has ended."
    return None


def put_jobs(store: Path, text: str) -> None:
    """Write a session's jobs file into the trial's store, readable by you alone.

    It is written beside the file and renamed over it, so a running service
    never reads it half written.
    """
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = store / JOBS_NAME
    written = path.with_name(f".{JOBS_NAME}.new")
    descriptor = os.open(written, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as file:
        file.write(text)
    os.replace(written, path)


def barrier_of(plan: KillsPlan, stamp: str) -> Line:
    """Give the last line, sent once the trial is quiet."""
    text = f"This is the last line of run {plan.seed}. Reply with the word done."
    return Line(f"kills-{stamp}-barrier", text)


def kills_wrong(played: Played, first_start: datetime | None) -> list[str]:
    """Give each rule of the session the run broke, but the checker's."""
    wrong: list[str] = []
    last = first_start
    for restart in played.restarts:
        wrong += restart_wrong(restart, last)
        last = start_after(restart, last)
    for restart in played.restarts:
        if restart.run_open is False:
            wrong.append(f"the kill at {restart.at:%H:%M:%S} landed with no run open")
    if played.lines_ended != played.lines:
        wrong.append(f"{played.lines - played.lines_ended} lines never ended")
    if not played.quiet:
        wrong.append("the trial was never quiet before the barrier")
    if not played.barrier_ended:
        wrong.append("the barrier never ended")
    return wrong


def restart_writer(
    report: Report, first_start: datetime | None
) -> Callable[[Restart], None]:
    """Give what writes each restart, with its gaps, as it ends.

    Each gap from the start before is from the last start read: the
    install's, then each restart's own.
    """
    last = [first_start]

    def write(restart: Restart) -> None:
        report.add(_restart_line(restart, last[-1]))
        last.append(start_after(restart, last[-1]))

    return write


def write_played(report: Report, played: Played) -> None:
    """Write the counts of the lines, and whether the trial went quiet."""
    report.add(
        {
            "lines": played.lines,
            "lines_ended": played.lines_ended,
            "lines_taken": len(played.talk.taken),
            "frames_shown": len(played.talk.shown),
            "quiet": played.quiet,
            "barrier_ended": played.barrier_ended,
        }
    )


def write_checked(report: Report, saved: Saved, talk: Talk) -> list[str]:
    """Run the checker, write how often each rule broke, and give its lines."""
    found = mac_problems(saved, [talk])
    counts: JsonObject = {}
    for line in found:
        rule = line.split(":", 1)[0]
        counts[rule] = int(str(counts.get(rule, 0))) + 1
    report.add({"checker": counts})
    return found


def _restart_line(restart: Restart, last: datetime | None) -> JsonObject:
    started = restart.started_at
    return {
        "restart": restart.kind,
        "at": restart.at.isoformat(),
        "run_open": restart.run_open,
        "old_pid": restart.old_pid,
        "new_pid": restart.new_pid,
        "runs_before": restart.runs_before,
        "runs_after": restart.runs_after,
        "started_at": started.isoformat() if started else None,
        "after_kill_s": (started - restart.at).total_seconds() if started else None,
        "after_last_start_s": (
            (started - last).total_seconds() if started and last else None
        ),
    }
