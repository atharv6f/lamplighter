"""The `attended` session: a sleep asked of macOS, two lid closes and a Wi-Fi drop.

You are at the Mac with your phone, and the script tells you each step,
after you press Enter to say you are watching for it.
First it asks macOS for a sleep, with no `sudo`, which settles whether that
needs root. It asks only once your keyboard and trackpad have been still a
while, as a key or a touch wakes the Mac at once. Then you close the lid
while a job's run is in its first model call, and again while a chat run
from the socket is, sending two messages from your phone while the lid is
shut. Then you switch Wi-Fi off while a chat run is in a hosted model call
and Telegram's poll is open. Each fault is read back: the sleep and wake
from `pmset -g log`, the drop from Wi-Fi's power and the service log. Last,
one more line, the barrier, shows the trial still takes and answers a line
after every fault. The caller does the install, the stop and the report.

Waits that a sleep may cross are on the wall clock, which counts a sleep.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from lamplighter.adapters.telegram.channel import MOST_BACKOFF_S
from lamplighter.adapters.telegram.channel import POLL_S as TELEGRAM_POLL_S
from lamplighter.app.launchd import Ran
from lamplighter.ports import Clock, Event, inbound_event_id
from scripts.trial.clocks import Clocks
from scripts.trial.pmset_log import Slept, first_sleep, power_lines
from scripts.trial.runs_seen import (
    answered,
    asked_model,
    call_failures,
    call_open_at,
    job_run,
    phone_messages,
    run_of,
)
from scripts.trial.service_lines import PollAgain, PollFailed, poll_lines
from scripts.trial.socket_client import CHANNEL, Line, ReadStore, Talk, say
from tests.invariants import Saved
from tests.service_table.scripted_terminal import Connect

JOB_ID = "attended-lid"
TIMER_S = 60.0
POLL_S = 1.0
POWER_POLL_S = 10.0
# How long your keyboard and trackpad stay still before the sleep is asked.
STILL_S = 10.0
# How long the script waits for each thing, on the wall clock.
SLEEP_WAIT = timedelta(minutes=15)
HANDS_OFF_WAIT = timedelta(minutes=2)
MODEL_WAIT = timedelta(minutes=5)
PHONE_WAIT = timedelta(minutes=10)
WIFI_OFF_WAIT = timedelta(minutes=3)
WIFI_ON_WAIT = timedelta(minutes=15)
# After failed polls the channel waits up to its longest backoff before the
# next, and Telegram may hold that poll for its whole long poll before the
# line is written. A minute more is for Wi-Fi to join its network.
AGAIN_WAIT = timedelta(seconds=MOST_BACKOFF_S + TELEGRAM_POLL_S + 60)
QUIET_WAIT = timedelta(minutes=30)
# Long answers, so the hosted call is still open when you close the lid or
# switch Wi-Fi off.
LONG_ASK = (
    "Write a story of about 1,500 words about a lighthouse keeper who teaches"
    " a cat to read the tide tables."
)
LID_ASK = (
    "Write a story of about 1,500 words about a lighthouse keeper's first"
    " winter alone on the rock."
)
READY = (
    "You: be at the Mac with your phone, the trial bot open in Telegram."
    " Press Enter to start."
)
# Each step that needs you is told a few seconds after its model call
# starts, and the call may end within half a minute, so you press Enter
# first to say you are watching. Until that step's line comes the lid stays
# open and Wi-Fi stays on: on the Mac, "watch this window" alone read as
# watching it with the lid already shut.
BEFORE_JOB_LID = (
    "You: next step: close the lid while a job runs. Keep the lid open for"
    " now and this window in view. Within 3 minutes a line here tells you to"
    " close the lid; close it within 20 seconds of that line. Press Enter"
    " when ready."
)
BEFORE_CHAT_LID = (
    "You: next step: close the lid while a chat runs, then send two messages"
    " from your phone while it is shut. Keep the lid open for now and this"
    " window in view. Within a minute a line here tells you to close the"
    " lid; close it within 20 seconds of that line. Press Enter when ready."
)
BEFORE_WIFI = (
    "You: next step: switch Wi-Fi off while a chat runs. Keep Wi-Fi on for"
    " now and this window in view. Within a minute a line here tells you to"
    " switch it off; do it within 20 seconds of that line. Press Enter when"
    " ready."
)
ASK_SLEEP = (
    "You: take your hands off the keyboard and trackpad. The Mac will sleep"
    f" once they have been still for {STILL_S:.0f} seconds. Wake it with a"
    " key after a minute."
)
CLOSE_LID = (
    "You: close the lid now, and open it when your phone's clock shows 5"
    " minutes have passed."
)
CLOSE_LID_AND_SEND = (
    "You: close the lid now. While it is shut, send two messages to the trial"
    " bot from your phone. Open the lid when your phone's clock shows 5"
    " minutes have passed."
)
# Only Wi-Fi's power is read, so the line names the switch: clicking a
# network's name drops the network but leaves the power on, and reads as
# Wi-Fi never going off.
WIFI_OFF = (
    "You: open Control Center now and click the Wi-Fi switch so Wi-Fi turns"
    " off. Do not click a network's name: that leaves Wi-Fi on. Switch it on"
    " again after 2 minutes."
)
# Told as soon as Wi-Fi is seen on again, or the step ends without it:
# nothing after needs you, but the session goes on waiting for the line's
# run to end (a hosted call can take minutes), for Telegram to poll
# again (AGAIN_WAIT) and for the trial to go quiet (QUIET_WAIT), then sends
# a barrier line, which on the Mac looked stuck.
ALL_DONE = (
    "You: that was the last step. Switch Wi-Fi on now if it is still off;"
    " nothing more needs you. The session finishes on its own and may stay"
    " silent for up to an hour before it prints its result."
)


@dataclass(frozen=True, slots=True)
class Attended:
    """What the session does to the Mac and the trial, and reads from them.

    `ready` shows a line and waits for Enter. `tell` only shows it.
    `idle_s` gives the seconds since your last key or touch, or None when
    they cannot be read.
    `sleep_now` runs `pmset sleepnow`, `power_log` gives `pmset -g log`'s
    text, `wifi_on` Wi-Fi's power, or None when it cannot be read, and
    `service_log` the trial's service log, whose times are in `zone`.
    `put_job` writes a jobs file with one job at the minute given.
    """

    clock: Clock
    connect: Connect
    read: ReadStore
    ready: Callable[[str], Awaitable[None]]
    tell: Callable[[str], None]
    idle_s: Callable[[], float | None]
    sleep_now: Callable[[], Ran]
    power_log: Callable[[], str]
    wifi_on: Callable[[], bool | None]
    service_log: Callable[[], str]
    zone: tzinfo
    put_job: Callable[[datetime], None]
    read_clocks: Callable[[], Clocks]
    quiet: Callable[[], bool]


@dataclass(frozen=True, slots=True)
class SleepAsked:
    """`pmset sleepnow` run as you: how it ended, and the sleep read back.

    `still_s` is how long your keyboard and trackpad had been still as it
    ran. It is None when they were never still long enough, and then
    `pmset sleepnow` was never run.
    """

    still_s: float | None
    status: int | None
    slept: Slept | None


@dataclass(frozen=True, slots=True)
class LidClosed:
    """A lid close: whether its run had made its model call, and the sleep.

    `call_open` says the run's model call was still open as the Mac went to
    sleep, by the times its events were saved.
    """

    during: str
    run_seen: bool
    slept: Slept | None
    call_open: bool


@dataclass(frozen=True, slots=True)
class ClocksOverLid:
    """Each clock's move over the first lid close, and the wall time a timer took.

    The clocks are read as the timer is armed and once the wake is read
    back. `timer_due` is when the timer was due by the wall clock.
    """

    moved: Clocks
    timer_wall_s: float
    timer_due: datetime


@dataclass(frozen=True, slots=True)
class FromPhone:
    """How many messages came from your phone with the lid shut, and were answered."""

    messages: int
    answered: int


@dataclass(frozen=True, slots=True)
class WifiDropped:
    """A Wi-Fi drop and what the trial did over it.

    `call_open` says a model call was open the last time Wi-Fi was seen
    on. `poll_failures` are the service's reasons for each failed poll, and
    `again_after_s` the time from Wi-Fi on to the sending of the first good
    poll. `call_failures` are the kinds of failure the run's model calls
    ended with.
    """

    off_at: datetime | None
    on_at: datetime | None
    call_open: bool
    poll_failures: tuple[str, ...]
    again_after_s: float | None
    call_failures: tuple[str, ...]
    line_ended: bool


type Step = SleepAsked | LidClosed | ClocksOverLid | FromPhone | WifiDropped


@dataclass(frozen=True, slots=True)
class Played:
    """Each step, whether the trial went quiet, and the barrier."""

    steps: tuple[Step, ...]
    quiet: bool
    barrier_ended: bool
    talk: Talk


async def play_attended(
    att: Attended, stamp: str, barrier: Line, ended: Callable[[Step], None]
) -> Played:
    """Play every step in order, then wait for quiet and send the barrier.

    `ended` is given each step as it ends, so a session stopped part way
    keeps the ones it finished.
    """
    talk = Talk()
    steps: list[Step] = []

    def done(step: Step) -> None:
        steps.append(step)
        ended(step)

    await att.ready(READY)
    done(await _ask_sleep(att))
    await att.ready(BEFORE_JOB_LID)
    for step in await _lid_on_job(att):
        done(step)
    await att.ready(BEFORE_CHAT_LID)
    for step in await _lid_on_chat(att, talk, Line(f"attended-{stamp}-lid", LID_ASK)):
        done(step)
    await att.ready(BEFORE_WIFI)
    done(await _drop_wifi(att, talk, Line(f"attended-{stamp}-wifi", LONG_ASK)))
    quiet = await _quiet(att)
    barrier_ended = await say(att.connect, att.clock, att.read, talk, barrier)
    return Played(tuple(steps), quiet, barrier_ended, talk)


async def _ask_sleep(att: Attended) -> SleepAsked:
    att.tell(ASK_SLEEP)
    still_s = await _hands_off(att)
    if still_s is None:
        return SleepAsked(None, None, None)
    since = _second(att.clock.now())
    ran = await asyncio.to_thread(att.sleep_now)
    slept = await _slept_since(att, since) if ran.status == 0 else None
    return SleepAsked(still_s, ran.status, slept)


async def _hands_off(att: Attended) -> float | None:
    # The seconds since your last key or touch, once they reach STILL_S.
    # An idle time that cannot be read counts as not still: a sleep asked
    # under your hands ends as soon as it starts, and reads as no sleep.
    end = att.clock.now() + HANDS_OFF_WAIT
    while True:
        idle = await asyncio.to_thread(att.idle_s)
        if idle is not None and idle >= STILL_S:
            return idle
        if att.clock.now() >= end:
            return None
        await att.clock.sleep(POLL_S)


async def _lid_on_job(att: Attended) -> list[Step]:
    at = _second(att.clock.now()).replace(second=0) + timedelta(minutes=2)
    att.put_job(at)
    seen = await _until(
        att, lambda saved: asked_model(job_run(saved, JOB_ID, at)), at + MODEL_WAIT
    )
    if not seen:
        return [LidClosed("job", False, None, False)]
    since = _second(att.clock.now())
    att.tell(CLOSE_LID)
    timer = asyncio.ensure_future(_timer(att))
    slept = await _slept_since(att, since)
    before, armed, fired = await timer
    after = att.read_clocks()
    moved = {name: after[name] - before[name] for name in before}
    due = armed + timedelta(seconds=TIMER_S)
    measured = ClocksOverLid(moved, (fired - armed).total_seconds(), due)
    open_then = _open_as_it_slept(job_run(att.read(), JOB_ID, at), slept)
    return [LidClosed("job", True, slept, open_then), measured]


async def _timer(att: Attended) -> tuple[Clocks, datetime, datetime]:
    # The clocks as a timer is armed, and the wall times it was armed and
    # fired. The service's clock sleeps on an asyncio timer, which runs on
    # the loop's clock, so it fires late by a sleep only if that clock does
    # not count it.
    before, armed = att.read_clocks(), att.clock.now()
    await att.clock.sleep(TIMER_S)
    return before, armed, att.clock.now()


async def _lid_on_chat(att: Attended, talk: Talk, line: Line) -> list[Step]:
    before = frozenset(
        r.inbound.native_id for r in phone_messages(att.read(), frozenset())
    )
    sent = asyncio.ensure_future(say(att.connect, att.clock, att.read, talk, line))
    end = att.clock.now() + MODEL_WAIT
    seen = await _until(
        att, lambda saved: asked_model(_line_run(saved, talk, line)), end
    )
    if not seen:
        await sent
        return [LidClosed("chat", False, None, False)]
    since = _second(att.clock.now())
    att.tell(CLOSE_LID_AND_SEND)
    slept = await _slept_since(att, since)
    open_then = _open_as_it_slept(_line_run(att.read(), talk, line), slept)
    await sent
    lid = LidClosed("chat", True, slept, open_then)
    return [lid, await _phone(att, before)]


def _open_as_it_slept(run: Sequence[Event], slept: Slept | None) -> bool:
    return slept is not None and call_open_at(run, slept.sleep.at)


async def _phone(att: Attended, before: frozenset[str]) -> FromPhone:
    # Both messages and their answers, waited for together: one that came
    # late would show as a count of one.
    end = att.clock.now() + PHONE_WAIT
    while True:
        saved = att.read()
        rows = phone_messages(saved, before)
        done = [row for row in rows if answered(saved, row)]
        if (len(rows) >= 2 and len(done) == len(rows)) or att.clock.now() >= end:
            return FromPhone(len(rows), len(done))
        await att.clock.sleep(POLL_S)


async def _drop_wifi(att: Attended, talk: Talk, line: Line) -> WifiDropped:
    sent = asyncio.ensure_future(say(att.connect, att.clock, att.read, talk, line))
    end = att.clock.now() + MODEL_WAIT
    seen = await _until(
        att, lambda saved: asked_model(_line_run(saved, talk, line)), end
    )
    if not seen:
        att.tell(ALL_DONE)
        line_ended = await sent
        return WifiDropped(None, None, False, (), None, (), line_ended)
    told = att.clock.now()
    att.tell(WIFI_OFF)
    went = await _wifi_becomes(att, False, told, told + WIFI_OFF_WAIT)
    off_at = went and went[1]
    # Judged at the last moment Wi-Fi was seen on, by the times the run's
    # events were saved: a call the drop broke may have saved its failure
    # before the script saw Wi-Fi off.
    run = _line_run(att.read(), talk, line)
    open_then = went is not None and call_open_at(run, went[0])
    back = (
        None
        if off_at is None
        else await _wifi_becomes(att, True, off_at, off_at + WIFI_ON_WAIT)
    )
    on_at = back and back[1]
    att.tell(ALL_DONE)
    line_ended = await sent
    failed, again = await _polls(att, off_at, on_at)
    run = _line_run(att.read(), talk, line)
    return WifiDropped(
        off_at,
        on_at,
        open_then,
        tuple(f.why for f in failed),
        None
        if again is None or on_at is None
        else (again.sent_at - on_at).total_seconds(),
        tuple(call_failures(run)),
        line_ended,
    )


async def _polls(
    att: Attended, off_at: datetime | None, on_at: datetime | None
) -> tuple[list[PollFailed], PollAgain | None]:
    # The failed polls from Wi-Fi off, and the first good one after it,
    # waited for a while after Wi-Fi is on again.
    if off_at is None or on_at is None:
        return [], None
    end = on_at + AGAIN_WAIT
    while True:
        lines = poll_lines(att.service_log(), att.zone, off_at)
        failed = [line for line in lines if isinstance(line, PollFailed)]
        again = next((line for line in lines if isinstance(line, PollAgain)), None)
        if again is not None or att.clock.now() >= end:
            return failed, again
        await att.clock.sleep(POWER_POLL_S)


async def _wifi_becomes(
    att: Attended, on: bool, since: datetime, end: datetime
) -> tuple[datetime, datetime] | None:
    # The time of the last read that was not `on`, `since` if none was,
    # and the time of the first that was.
    last_not = since
    while True:
        read_at = att.clock.now()
        if att.wifi_on() is on:
            return last_not, read_at
        if read_at >= end:
            return None
        last_not = read_at
        await att.clock.sleep(POLL_S)


async def _slept_since(att: Attended, since: datetime) -> Slept | None:
    # The log is read before the end is checked: a wait that a sleep held
    # past the end still reads the wake that ended it.
    end = since + SLEEP_WAIT
    while True:
        slept = first_sleep(power_lines(await asyncio.to_thread(att.power_log), since))
        if slept is not None or att.clock.now() >= end:
            return slept
        await att.clock.sleep(POWER_POLL_S)


async def _until(att: Attended, holds: Callable[[Saved], bool], end: datetime) -> bool:
    while not holds(att.read()):
        if att.clock.now() >= end:
            return False
        await att.clock.sleep(POLL_S)
    return True


async def _quiet(att: Attended) -> bool:
    end = att.clock.now() + QUIET_WAIT
    while not att.quiet():
        if att.clock.now() >= end:
            return False
        await att.clock.sleep(POWER_POLL_S)
    return True


def _line_run(saved: Saved, talk: Talk, line: Line) -> Sequence[Event]:
    if talk.session_id is None:
        return []
    cause = inbound_event_id(CHANNEL, line.native_id)
    return run_of(saved.events.get(talk.session_id, ()), cause)


def _second(at: datetime) -> datetime:
    # `pmset -g log` gives whole seconds.
    return at.replace(microsecond=0)
