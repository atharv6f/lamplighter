"""The `soak` session on the Mac: its job and check, its Mac, its wakes and its report.

The report holds the plan's times, each restart, sleep, drop and sample,
the rules' numbers, and the names of the rules the checker found broken.
It never holds a line's text, a reply, a tool's arguments or a Telegram id.
"""

import os
import subprocess
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

from lamplighter.adapters.script_check.script import write_script
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.config import Config
from lamplighter.app.service_log import log_folder
from lamplighter.ports import JsonObject
from scripts.trial.macos import armed_wakes, idle_seconds, wifi_power
from scripts.trial.pmset_log import Slept
from scripts.trial.report import Report
from scripts.trial.restarts import Restart, restart_wrong, start_after
from scripts.trial.sessions.kills_on_mac import OnMac, restart_writer, trial_of
from scripts.trial.sessions.soak import DropPlayed, Noted, Played, SleepPlayed, Soak
from scripts.trial.soak_plan import CHECK_NAME, CHECK_SCRIPT, SoakPlan
from scripts.trial.soak_samples import Sample, Sampled, sample_line, take_sample
from scripts.trial.soak_wakes import wakes_missing
from scripts.trial.socket_client import Line

CAFFEINATE = "/usr/bin/caffeinate"
LOG = Path("soak/log.txt")
# How long you may take to arm the soak's wakes once its plan is drawn.
ARM_WITHIN = timedelta(minutes=10)


class AwakeHold:
    """A process that keeps the Mac from sleeping by itself while it runs.

    On the Mac it is `caffeinate -i -w <the session's pid>`. `-w` ends it
    when the session exits, however it exits, so a session killed part way
    leaves no hold behind. `-i` stops only a sleep for want of input, not
    one asked for, but the hold is let go over each sleep the session asks
    for all the same.
    """

    def __init__(self, line: Sequence[str]) -> None:
        self._line = list(line)
        self._held: subprocess.Popen[bytes] | None = None

    def hold(self) -> None:
        """Start the hold, unless it is held already."""
        if self._held is None:
            self._held = subprocess.Popen(
                self._line,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    def let_go(self) -> None:
        """End the hold, if it is held."""
        if self._held is not None:
            self._held.terminate()
            self._held.wait(10.0)
            self._held = None


def soak_of(mac: OnMac, wifi_device: str, home: Path, footprint_field: str) -> Soak:
    """Give the Mac and the running trial as the session acts on them."""
    run = mac.run
    awake = AwakeHold([CAFFEINATE, "-i", "-w", str(os.getpid())])
    sampled = Sampled(run, mac.store, home / log_folder("trial"), footprint_field)

    return Soak(
        trial=trial_of(mac),
        idle_s=lambda: idle_seconds(run(["ioreg", "-c", "IOHIDSystem"], 10.0).output),
        sleep_now=lambda: run(["pmset", "sleepnow"], 30.0),
        let_sleep=awake.let_go,
        hold_awake=awake.hold,
        set_wifi=lambda on: run(
            ["networksetup", "-setairportpower", wifi_device, "on" if on else "off"],
            10.0,
        ),
        wifi_on=lambda: wifi_power(
            run(["networksetup", "-getairportpower", wifi_device], 10.0).output
        ),
        power_log=lambda: run(["pmset", "-g", "log"], 120.0).output,
        sample=lambda pid, at, slept: take_sample(sampled, pid, at, slept),
    )


def on_mac_models(config: Config) -> set[str]:
    """Give the names of the models whose profile stays on the Mac."""
    return {entry.name for entry in config.models if entry.profile.stays_on_mac}


def put_check(store: Path) -> None:
    """Write the soak job's check into the trial's checks folder."""
    write_script(store / CHECKS_FOLDER, CHECK_NAME, CHECK_SCRIPT.encode())


def log_aside(work: Path, stamp: str) -> Path | None:
    """Move an earlier soak's log out of the way, and give where it went.

    Its lines name times that have no row in this soak, so left in place
    they would fail it. Nothing is removed.
    """
    log = work / LOG
    if not log.exists():
        return None
    aside = log.with_name(f"log-before-{stamp}.txt")
    log.rename(aside)
    return aside


def armed_too_late(plan: SoakPlan, now: datetime) -> bool:
    """Say whether the wakes were armed too long after the plan began.

    The plan's times run from its start, so the samples, lines and kills
    already due would all come at once.
    """
    return now - plan.began > ARM_WITHIN


def missing_wakes(mac: OnMac, plan: SoakPlan, zone: tzinfo) -> list[datetime]:
    """Give each sleep's wake that `pmset -g sched` does not show armed."""
    shown = mac.run(["pmset", "-g", "sched"], 10.0).output
    return wakes_missing(plan.sleeps, zone, armed_wakes(shown))


def barrier_of(stamp: str) -> Line:
    """Give the last line, sent once the trial is quiet."""
    return Line(f"soak-{stamp}-barrier", "This is the last line. Reply with done.")


def plan_line(plan: SoakPlan) -> JsonObject:
    """Give the plan's line of the report: its seed and times, never a line's text."""
    return {
        "kind": "plan",
        "seed": plan.seed,
        "began": plan.began.isoformat(),
        "ends": plan.ends.isoformat(),
        "kills": [at.isoformat() for at in plan.kills],
        "sleeps": [[f.at.isoformat(), f.seconds] for f in plan.sleeps],
        "drops": [[f.at.isoformat(), f.seconds] for f in plan.drops],
        "lines": len(plan.lines),
    }


def noted_writer(
    report: Report, first_start: datetime | None
) -> Callable[[Noted], None]:
    """Give what writes each fault and sample as it ends."""
    restarted = restart_writer(report, first_start)

    def write(noted: Noted) -> None:
        if isinstance(noted, Restart):
            restarted(noted)
        elif isinstance(noted, Sample):
            report.add(sample_line(noted))
        elif isinstance(noted, SleepPlayed):
            report.add(sleep_line(noted))
        else:
            report.add(drop_line(noted))

    return write


def played_line(played: Played) -> JsonObject:
    """Give the counts of the lines, and whether the trial went quiet."""
    return {
        "kind": "played",
        "lines": played.lines,
        "lines_ended": played.lines_ended,
        "lines_taken": len(played.talk.taken),
        "frames_shown": len(played.talk.shown),
        "quiet": played.quiet,
        "barrier_ended": played.barrier_ended,
    }


def sleep_line(played: SleepPlayed) -> JsonObject:
    """Give a sleep's line of the report."""
    return {
        "kind": "sleep",
        "planned": played.planned.at.isoformat(),
        "seconds": played.planned.seconds,
        "started_at": _iso(played.started_at),
        "waits": played.waits,
        "status": played.status,
        "slept": _slept(played.slept),
    }


def drop_line(played: DropPlayed) -> JsonObject:
    """Give a Wi-Fi drop's line of the report."""
    return {
        "kind": "drop",
        "planned": played.planned.at.isoformat(),
        "seconds": played.planned.seconds,
        "started_at": _iso(played.started_at),
        "waits": played.waits,
        "off_status": played.off_status,
        "off_seen": played.off_seen,
        "on_status": played.on_status,
        "on_seen": played.on_seen,
    }


def soak_wrong(played: Played, first_start: datetime | None) -> list[str]:
    """Give each rule of the session the run broke, but the checker's and the soak's.

    A fault skipped for want of an idle Mac is recorded, not wrong.
    """
    wrong: list[str] = []
    last = first_start
    for restart in played.restarts:
        wrong += restart_wrong(restart, last)
        last = start_after(restart, last)
    wrong += [why for why in map(_sleep_wrong, played.sleeps) if why]
    # Only a drop that was waited out tried to turn Wi-Fi on again: one
    # refused left it on, and one skipped never began.
    played_drops = [drop for drop in played.drops if drop.on_status is not None]
    wrong += [
        f"Wi-Fi was not seen off in the drop at {drop.planned.at:%H:%M:%S}"
        for drop in played_drops
        if drop.off_seen is not False
    ]
    wrong += [
        f"Wi-Fi was not on again after the drop at {drop.planned.at:%H:%M:%S}"
        for drop in played_drops
        if drop.on_seen is not True
    ]
    if played.lines_ended != played.lines:
        wrong.append(f"{played.lines - played.lines_ended} lines never ended")
    if not played.quiet:
        wrong.append("the trial was never quiet before the barrier")
    if not played.barrier_ended:
        wrong.append("the barrier never ended")
    return wrong


def _sleep_wrong(sleep: SleepPlayed) -> str:
    # A sleep started and not read back from the log, or "" when it was.
    if sleep.started_at is None or sleep.slept is not None:
        return ""
    at = f"{sleep.started_at:%H:%M:%S}"
    if sleep.status != 0:
        return f"pmset sleepnow ended with {sleep.status} at {at}"
    return f"no sleep and wake were read back for the sleep at {at}"


def _iso(at: datetime | None) -> str | None:
    return at.isoformat() if at is not None else None


def _slept(slept: Slept | None) -> JsonObject | None:
    if slept is None:
        return None
    return {
        "sleep_at": slept.sleep.at.isoformat(),
        "sleep_reason": slept.sleep.reason,
        "wake_at": slept.wake.at.isoformat(),
        "wake_reason": slept.wake.reason,
        "dark_wakes": slept.dark_wakes,
    }


def report_cancel_lines(lines: Sequence[str]) -> None:
    """Print the lines that cancel each wake still ahead."""
    if lines:
        print("The soak ended early. Cancel its wakes still ahead with:")
    for line in lines:
        print(line)
