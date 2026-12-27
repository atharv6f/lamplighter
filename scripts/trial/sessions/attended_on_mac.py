"""The `attended` session on the Mac: its job, its Mac, its rules and its report.

The report holds each step: the sleep and wake lines read back, with
their reasons, how far each clock moved over the first lid close, the
counts of your phone's messages, and the Wi-Fi drop's times and the
service's reasons for each failure. It never holds a message's text, a
reply, or a Telegram id.
"""

import asyncio
import sys
import termios
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import SystemClock
from lamplighter.app.service_log import LOG_FILE, log_folder
from lamplighter.ports import JsonObject, Once, ScheduledJob, ToldLine
from scripts.trial.clocks import read_clocks
from scripts.trial.link_client import Line
from scripts.trial.macos import idle_seconds, wifi_power
from scripts.trial.pmset_log import PowerLine, Slept
from scripts.trial.report import Report
from scripts.trial.sessions.attended import (
    JOB_ID,
    STILL_S,
    TIMER_S,
    Attended,
    ClocksOverLid,
    FromPhone,
    LidClosed,
    Played,
    SleepAsked,
    Step,
    WifiDropped,
)
from scripts.trial.sessions.kills_on_mac import OnMac, connect_to, is_quiet, put_jobs
from tests.store_reading import read_saved

# How far apart two clocks may be and still count as moving together.
SLACK_S = 2.0
_COUNTING = ("service_monotonic", "clock_monotonic", "clock_monotonic_raw")


def once_job(at: datetime) -> ScheduledJob:
    """Give a job that is due once, at `at`'s minute."""
    brief = "Write a 1,500 word story about a lighthouse keeper trimming a wick."
    return ScheduledJob(
        id=JOB_ID,
        name="Once job",
        zone="UTC",
        starts=(Once(f"{at.astimezone(UTC):%Y-%m-%d %H:%M}"),),
        told=(ToldLine(brief),),
        catch_up_hours=1,
    )


def attended_of(mac: OnMac, wifi_device: str, home: Path, zone: tzinfo) -> Attended:
    """Give the Mac and the running trial as the session acts on them."""
    clock = SystemClock()

    async def ready(text: str) -> None:
        print(text, flush=True)
        drop_typed_ahead(sys.stdin)
        await asyncio.to_thread(input)

    def service_log() -> str:
        try:
            return (home / log_folder("trial") / LOG_FILE).read_text()
        except FileNotFoundError:
            return ""

    return Attended(
        clock=clock,
        connect=connect_to(mac),
        read=lambda: read_saved(mac.store),
        ready=ready,
        tell=lambda text: print(text, flush=True),
        idle_s=lambda: idle_seconds(
            mac.run(["ioreg", "-c", "IOHIDSystem"], 10.0).output
        ),
        sleep_now=lambda: mac.run(["pmset", "sleepnow"], 30.0),
        power_log=lambda: mac.run(["pmset", "-g", "log"], 120.0).output,
        wifi_on=lambda: wifi_power(
            mac.run(["networksetup", "-getairportpower", wifi_device], 10.0).output
        ),
        service_log=service_log,
        zone=zone,
        put_job=lambda at: put_jobs(mac.store, once_job(at)),
        read_clocks=read_clocks,
        quiet=lambda: is_quiet(read_saved(mac.store)),
    )


def drop_typed_ahead(stdin: TextIO) -> None:
    """Drop what was typed in the terminal before a prompt, so only a new Enter answers.

    A key pressed to wake the Mac, or a second Enter, would otherwise answer
    the next prompt at once, while you are not watching.
    """
    if stdin.isatty():
        termios.tcflush(stdin, termios.TCIFLUSH)


def barrier_of(stamp: str) -> Line:
    """Give the last line, sent once the trial is quiet."""
    return Line(f"attended-{stamp}-barrier", "This is the last line. Reply with done.")


def attended_wrong(played: Played) -> list[str]:
    """Give each rule of the session the run broke, but the checker's."""
    wrong = [line for step in played.steps for line in step_wrong(step)]
    if not played.quiet:
        wrong.append("the trial was never quiet before the barrier")
    if not played.barrier_ended:
        wrong.append("the barrier never ended")
    return wrong


def step_wrong(step: Step) -> list[str]:
    """Give each way a step's fault was not read back, or the trial broke over it."""
    match step:
        case SleepAsked():
            return _sleep_asked_wrong(step)
        case LidClosed():
            return _lid_wrong(step)
        case FromPhone():
            return _phone_wrong(step)
        case WifiDropped():
            return _wifi_wrong(step)
        case ClocksOverLid():
            # A measurement, said by `sleep_model_said`, not a rule.
            return []


def _sleep_asked_wrong(step: SleepAsked) -> list[str]:
    if step.still_s is None:
        return [
            f"your keyboard and trackpad were never still for {STILL_S:.0f}"
            " seconds, so no sleep was asked"
        ]
    # A refused sleep is an answer, written down: it needs root.
    if step.status is None:
        return ["pmset sleepnow did not end within 30 seconds"]
    if step.status == 0 and step.slept is None:
        return ["the sleep pmset sleepnow asked for was not read back from its log"]
    return []


def _lid_wrong(step: LidClosed) -> list[str]:
    if not step.run_seen:
        return [f"the {step.during} run never reached its model call"]
    if step.slept is None:
        return [f"the lid close in the {step.during} run was not read back"]
    if not step.call_open:
        return [f"the {step.during} run's model call ended before the lid closed"]
    return []


def _phone_wrong(step: FromPhone) -> list[str]:
    wrong: list[str] = []
    # More than two is you sending more, which the trial must still answer.
    if step.messages < 2:
        wrong.append(f"{step.messages} messages came from your phone, fewer than 2")
    if step.answered < step.messages:
        unanswered = step.messages - step.answered
        wrong.append(f"{unanswered} messages from your phone were not answered")
    return wrong


def _wifi_wrong(step: WifiDropped) -> list[str]:
    checks = [
        (step.off_at is not None, "Wi-Fi was never seen off"),
        (step.on_at is not None, "Wi-Fi was never seen on again"),
        (step.call_open, "no model call was open as Wi-Fi went off"),
        (bool(step.poll_failures), "no poll of Telegram failed while Wi-Fi was off"),
        (step.again_after_s is not None, "polling Telegram never worked again"),
        (step.line_ended, "the line sent before the drop never ended"),
    ]
    return [line for holds, line in checks if not holds]


def sleep_model_said(steps: Sequence[Step]) -> list[str]:
    """Give the lines that say how the clocks over the job's lid close met the model.

    A difference is a measurement, not a rule: it changes the simulation's
    clock. A sleep with dark wakes in it cannot be judged, as the Mac was
    awake for part of it and pmset does not say for how long.
    """
    lid = next(
        (s for s in steps if isinstance(s, LidClosed) and s.during == "job"), None
    )
    measured = next((s for s in steps if isinstance(s, ClocksOverLid)), None)
    if lid is None or lid.slept is None or measured is None:
        return ["The sleep model was not measured: the lid close was not read back."]
    if lid.slept.dark_wakes:
        return [
            "The sleep model was not measured: dark wakes came while the lid"
            f" was shut ({lid.slept.dark_wakes})."
        ]
    differs = sleep_model_differs(measured, lid.slept)
    if not differs:
        return ["The sleep model holds over the lid close."]
    return [f"The sleep model differs: {line}" for line in differs]


def sleep_model_differs(measured: ClocksOverLid, slept: Slept) -> list[str]:
    """Give each way the clocks over the lid close differ from the simulation's model.

    The model: the wall clock, the service's monotonic clock,
    `CLOCK_MONOTONIC` and `CLOCK_MONOTONIC_RAW` count a sleep,
    `time.monotonic` does not, and a timer due in the sleep fires late by
    it. The sleep's length is pmset's, from its own lines.
    """
    wall = measured.moved["wall"]
    differs = [
        f"{name} moved {measured.moved[name]:.1f} s, the wall clock {wall:.1f} s"
        for name in _COUNTING
        if abs(measured.moved[name] - wall) > SLACK_S
    ]
    awake = wall - slept.seconds
    if abs(measured.moved["time_monotonic"] - awake) > SLACK_S:
        moved = measured.moved["time_monotonic"]
        differs.append(f"time_monotonic moved {moved:.1f} s, awake {awake:.1f} s")
    # A lid closed after the timer was due tells nothing of the timer.
    late = TIMER_S + slept.seconds
    took = measured.timer_wall_s
    if slept.sleep.at < measured.timer_due and abs(took - late) > SLACK_S:
        differs.append(f"the timer took {took:.1f} s, not {late:.1f} s")
    return differs


def step_writer(report: Report) -> Callable[[Step], None]:
    """Give what writes each step to the report as it ends."""
    return lambda step: report.add(step_line(step))


def step_line(step: Step) -> JsonObject:
    """Give a step as one line of the report."""
    match step:
        case SleepAsked():
            return {
                "step": "sleep_asked",
                "still_s": step.still_s,
                "status": step.status,
                **_slept(step.slept),
            }
        case LidClosed():
            return {
                "step": f"lid_in_{step.during}_run",
                "run_seen": step.run_seen,
                "call_open": step.call_open,
                **_slept(step.slept),
            }
        case ClocksOverLid():
            return {
                "step": "clocks_over_lid",
                "moved": {name: round(s, 3) for name, s in step.moved.items()},
                "timer_wall_s": round(step.timer_wall_s, 3),
                "timer_due": step.timer_due.isoformat(),
            }
        case FromPhone():
            return {
                "step": "from_phone",
                "messages": step.messages,
                "answered": step.answered,
            }
        case WifiDropped():
            return _wifi_line(step)


def _wifi_line(step: WifiDropped) -> JsonObject:
    return {
        "step": "wifi_dropped",
        "off_at": step.off_at.isoformat() if step.off_at else None,
        "on_at": step.on_at.isoformat() if step.on_at else None,
        "call_open": step.call_open,
        "poll_failures": list(step.poll_failures),
        "again_after_s": step.again_after_s,
        "call_failures": list(step.call_failures),
        "line_ended": step.line_ended,
    }


def _slept(slept: Slept | None) -> JsonObject:
    if slept is None:
        return {"slept": None}
    return {
        "sleep": _power(slept.sleep),
        "wake": _power(slept.wake),
        "dark_wakes": slept.dark_wakes,
        "slept_s": slept.seconds,
    }


def _power(line: PowerLine) -> JsonObject:
    return {"at": line.at.isoformat(), "reason": line.reason, "pid": line.pid}
