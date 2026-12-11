"""The `attended` session on a made-up Mac and trial, and the reading of what it reads.

The made-up Mac sleeps when the session asks it to, or when it tells you
to close the lid: its pmset log gets a sleep a few seconds later and a
wake 5 minutes after. Its trial answers each line on a real socket, and
saves each run's model call, which answers only after the lid opens, or
after Wi-Fi is on again. Time runs 500 times faster.
"""

import asyncio
import dataclasses
import json
import os
import selectors
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from lamplighter.app.launchd import Ran
from lamplighter.app.socket_client import read_frame, write_frame
from lamplighter.ports import (
    Clock,
    Event,
    Inbound,
    JsonObject,
    OccurrenceRow,
    Outbound,
    Sender,
    event_id_for,
    inbound_event_id,
    out_id_for,
)
from lamplighter.ports.jobs_file import JobsFile, read_jobs_file
from scripts.trial.clocks import Clocks
from scripts.trial.pmset_log import PowerLine, Slept, first_sleep, power_lines
from scripts.trial.report import open_report
from scripts.trial.runs_seen import (
    answered,
    call_failures,
    call_open_at,
    job_run,
    phone_messages,
    run_of,
)
from scripts.trial.service_lines import PollAgain, PollFailed, poll_lines
from scripts.trial.sessions.attended import (
    ALL_DONE,
    ASK_SLEEP,
    BEFORE_CHAT_LID,
    BEFORE_JOB_LID,
    BEFORE_WIFI,
    CLOSE_LID,
    CLOSE_LID_AND_SEND,
    JOB_ID,
    POWER_POLL_S,
    READY,
    SLEEP_WAIT,
    WIFI_OFF,
    Attended,
    ClocksOverLid,
    FromPhone,
    LidClosed,
    Played,
    SleepAsked,
    Step,
    WifiDropped,
    play_attended,
)
from scripts.trial.sessions.attended_on_mac import (
    attended_wrong,
    barrier_of,
    drop_typed_ahead,
    once_job,
    sleep_model_differs,
    sleep_model_said,
    step_writer,
    step_wrong,
)
from scripts.trial.socket_client import Talk
from tests.invariants import InboxRow, OutboxRow, Saved
from tests.scaled_clock import WALL, ScaledClock
from tests.service_table.scripted_terminal import Frame, at_socket
from tests.test_job_runs import LIMITS

SESSION = "sess-attended"
JOB_SESSION = "sess-job"
OLD_JOB_SESSION = "sess-job-old"
PHONE_SESSION = "sess-phone"
STAMP = "20261205T010000Z"
AT = "2026-12-05T01:00:00.000Z"
REPLY = "A made-up answer."
# How long the made-up Mac sleeps, and how soon after it is asked.
SLEEP_S = 300.0
ASLEEP_AFTER_S = 3.0
# When Wi-Fi goes off after you are asked, and how long it stays off.
OFF_AFTER_S = 10.0
OFF_FOR_S = 120.0
FAILED_LINE = "Telegram could not be reached."
# A saved reply whose call failed as the network went.
UNAVAILABLE: JsonObject = {"end": {"kind": "error", "failure": {"kind": "unavailable"}}}
# How pmset writes a sleep, a wake, and a wake request, which is neither.
ASLEEP_LINE = (
    "Sleep               \tEntering Sleep state due to {why}:TCPKeepAlive=active"
    " Using AC"
)
WAKE_REQUEST_LINE = "Wake Requests       \t[process=mDNSResponder request=Maintenance]"
DARK_WAKE_LINE = (
    "DarkWake            \tDarkWake from Deep Idle [CDN] : due to EC.RTC/Maintenance"
    " Using AC"
)
# How long into a lid close the made-up Mac's dark wake comes.
DARK_AFTER_S = 60.0
AWAKE_LINE = (
    "Wake                \tWake from Normal Sleep [CDNVA] : due to"
    " EC.LidOpen/Lid Open Using AC"
)
FAILED_POLL_LINE = f"WARNING x: Polling Telegram failed: {FAILED_LINE}"
POLL_AGAIN_LINE = (
    "INFO x: Polling Telegram works again. Failed polls before it: 3."
    " Telegram held the poll that worked for 12.0 s."
)


class PausingClock:
    """The made-up Mac's clock, whose waits stop while the Mac sleeps.

    A wait that a sleep begins in ends as late as the sleep was long, as
    an asyncio timer on a real Mac does.
    """

    def __init__(self, mac: "MadeUpMac") -> None:
        self._mac = mac

    def monotonic(self) -> float:
        """Give the made-up Mac's clock's seconds."""
        return self._mac.clock.monotonic()

    def now(self) -> datetime:
        """Give the made-up Mac's wall time."""
        return self._mac.clock.now()

    async def sleep(self, seconds: float) -> None:
        """Wait the seconds, and as long again as any sleep that begins in them."""
        start = self.now()
        end = start + timedelta(seconds=seconds)
        for asleep, awake in self._mac.asleep:
            if start <= asleep < end:
                end += awake - asleep
        await self._mac.clock.sleep_until(end)

    async def sleep_until(self, when: datetime) -> None:
        """Wait until the wall time, as `sleep` waits."""
        await self.sleep((when - self.now()).total_seconds())


# An event to save: its type, its time, its cause, and its own id if it has
# one, as a message's `user_message` has.
type Planned = tuple[str, datetime, str | None, str | None]


class MadeUpMac:
    """The Mac's sleeps, Wi-Fi and log, and a trial with its socket and store.

    `sleepnow_status` is how `pmset sleepnow` ends, `sleeps` False for a
    Mac whose sleeps never reach its log, `lid_s` how long a lid stays
    shut, `loop_pauses` True for a session whose waits stop while the Mac
    sleeps, as a real Mac's do, `dark_wake` True for lid closes
    with a dark wake a minute in, in which the job's model call is
    answered, `job_asks` False for a job that
    never makes its model call, `chat_asks` False for chat runs that end
    with none, `short_calls` True for lid runs whose model calls end a
    second after they start, `phone` how many messages your phone sends,
    `phone_gap_s` how far apart they reach Telegram, `answers_phone` False
    for a trial that never ends their run, `wifi_line_ends` False for a
    Wi-Fi line whose run never ends, `drops` False for Wi-Fi that never
    goes off, `wifi_reads` False for Wi-Fi whose power cannot be read,
    `polls_again` False for a service that never polls well again,
    `again_after_s` how long after Wi-Fi is on it says so, and
    `call_ends_first` True for a model call that ends after you are told
    to switch Wi-Fi off but before it goes. Your hands leave the keyboard
    `hands_off_after_s` after you are told the Mac will sleep, never when
    it is None, and the first `unreadable_reads` reads of the idle time
    cannot be read. An earlier message from your phone, answered, is in the store
    from the start, and so is an occurrence of the job from an earlier
    session.
    """

    def __init__(self, clock: ScaledClock) -> None:
        self.clock = clock
        self.sleepnow_status: int | None = 0
        self.sleeps = True
        self.lid_s = SLEEP_S
        self.loop_pauses = False
        self.asleep: list[tuple[datetime, datetime]] = []
        self.dark_wake = False
        self.job_asks = True
        self.chat_asks = True
        self.short_calls = False
        self.phone = 2
        self.phone_gap_s = 10.0
        self.answers_phone = True
        self.wifi_line_ends = True
        self.drops = True
        self.wifi_reads = True
        self.polls_again = True
        self.again_after_s = 20.0
        self.call_ends_first = False
        self.hands_off_after_s: float | None = 3.0
        self.unreadable_reads = 0
        self.sleep_asked_at: datetime | None = None
        self.told: list[str] = []
        self.told_at: list[tuple[datetime, str]] = []
        self.readied: list[str] = []
        self.power: list[tuple[datetime, str]] = []
        self.wakes: dict[str, datetime] = {}
        self.job_at: datetime | None = None
        self.lines: dict[str, datetime] = {}
        self.phone_at: datetime | None = None
        self.off: tuple[datetime, datetime] | None = None
        self.wifi_told: datetime | None = None

    async def ready(self, text: str) -> None:
        self.told.append(text)
        self.told_at.append((self.clock.now(), text))
        self.readied.append(text)

    def tell(self, text: str) -> None:
        self.told.append(text)
        now = self.clock.now()
        self.told_at.append((now, text))
        if text in (CLOSE_LID, CLOSE_LID_AND_SEND):
            why = "'Clamshell Sleep'"
            self.wakes[text] = self._sleep(now, why, ASLEEP_AFTER_S, self.lid_s)
        if text == CLOSE_LID_AND_SEND:
            # Sent with the lid shut, they reach Telegram only after the wake.
            self.phone_at = self.wakes[text] + timedelta(seconds=5)
        if text == WIFI_OFF:
            self.wifi_told = now
        if text == WIFI_OFF and self.drops:
            off = now + timedelta(seconds=OFF_AFTER_S)
            self.off = (off, off + timedelta(seconds=OFF_FOR_S))

    def idle_s(self) -> float | None:
        if self.unreadable_reads > 0:
            self.unreadable_reads -= 1
            return None
        told = next((at for at, text in self.told_at if text == ASK_SLEEP), None)
        if told is None or self.hands_off_after_s is None:
            return 0.5
        off = told + timedelta(seconds=self.hands_off_after_s)
        return max(0.0, (self.clock.now() - off).total_seconds())

    def sleep_now(self) -> Ran:
        self.sleep_asked_at = self.clock.now()
        # `pmset sleepnow` sleeps within the second it is run.
        if self.sleepnow_status == 0:
            self._sleep(self.clock.now(), "'Software Sleep pid=812'", 0.0, SLEEP_S)
        return Ran(self.sleepnow_status, "")

    def _sleep(self, now: datetime, why: str, after_s: float, for_s: float) -> datetime:
        asleep = now + timedelta(seconds=after_s)
        awake = asleep + timedelta(seconds=for_s)
        self.asleep.append((asleep, awake))
        if self.sleeps:
            self.power.append((asleep, ASLEEP_LINE.format(why=why)))
            if self.dark_wake and after_s:
                dark = asleep + timedelta(seconds=DARK_AFTER_S)
                self.power.append((dark, DARK_WAKE_LINE))
                again = dark + timedelta(seconds=10)
                self.power.append((again, ASLEEP_LINE.format(why="'Maintenance'")))
            self.power.append((awake, WAKE_REQUEST_LINE))
            self.power.append((awake, AWAKE_LINE))
        return awake

    def power_log(self) -> str:
        now = self.clock.now()
        return "".join(
            f"{at:%Y-%m-%d %H:%M:%S} +0000 {text}\n"
            for at, text in self.power
            if at <= now
        )

    def wifi_on(self) -> bool | None:
        if not self.wifi_reads:
            return None
        now = self.clock.now()
        return self.off is None or not (self.off[0] <= now < self.off[1])

    def service_log(self) -> str:
        if self.off is None:
            return ""
        lines = [(self.off[0] + timedelta(seconds=5), FAILED_POLL_LINE)]
        if self.polls_again:
            again = self.off[1] + timedelta(seconds=self.again_after_s)
            lines.append((again, POLL_AGAIN_LINE))
        now = self.clock.now()
        return "".join(
            f"{at:%Y-%m-%d %H:%M:%S},{at.microsecond // 1000:03d} {text}\n"
            for at, text in lines
            if at <= now
        )

    def put_job(self, at: datetime) -> None:
        self.job_at = at

    def session_clock(self) -> Clock:
        """Give the clock the session waits on."""
        return PausingClock(self) if self.loop_pauses else self.clock

    def read_clocks(self) -> Clocks:
        seconds = self.clock.monotonic()
        return {
            "wall": self.clock.now().timestamp(),
            "service_monotonic": seconds,
            "time_monotonic": seconds,
            "clock_monotonic": seconds,
            "clock_monotonic_raw": seconds,
        }

    def read(self) -> Saved:
        now = self.clock.now()
        events = {
            SESSION: _events(SESSION, self._chat_events(now)),
            PHONE_SESSION: _events(PHONE_SESSION, self._phone_events(now)),
        }
        occurrences = [_occurrence(WALL - timedelta(days=1), OLD_JOB_SESSION)]
        events[OLD_JOB_SESSION] = _events(OLD_JOB_SESSION, _old_job_events())
        if self.job_at is not None and now >= self.job_at:
            events[JOB_SESSION] = _events(JOB_SESSION, self._job_events(now))
            # The ledger gives its rows newest first.
            occurrences.insert(0, _occurrence(self.job_at, JOB_SESSION))
        # The socket's lines are in the inbox too, from the terminal.
        inbox = [_from_terminal(native_id) for native_id in self.lines]
        inbox += [
            InboxRow(_from_phone(n), (PHONE_SESSION, 1))
            for n, _ in [("old", WALL), *self._phone_sent(now)]
        ]
        return Saved(events=events, inbox=tuple(inbox), occurrences=tuple(occurrences))

    def _phone_sent(self, now: datetime) -> list[tuple[str, datetime]]:
        if self.phone_at is None:
            return []
        sent = [
            (str(n), self.phone_at + timedelta(seconds=self.phone_gap_s * n))
            for n in range(self.phone)
        ]
        return [(n, at) for n, at in sent if at <= now]

    def _phone_events(self, now: datetime) -> list[Planned]:
        # The earlier message's run, then a run for the messages that came
        # together: one that comes while a run is open joins it, as the
        # service does. A run ends 20 seconds after its last message.
        planned: list[Planned] = [
            ("run_started", WALL, _phone_id("old"), None),
            ("user_message", WALL, None, _phone_id("old")),
            ("run_end", WALL, None, None),
        ]
        ends: datetime | None = None
        for n, at in self._phone_sent(now):
            if ends is not None and at >= ends:
                planned += self._phone_run_end(ends, now)
                ends = None
            if ends is None:
                planned.append(("run_started", at, _phone_id(n), None))
            planned.append(("user_message", at, None, _phone_id(n)))
            ends = at + timedelta(seconds=20)
        if ends is not None:
            planned += self._phone_run_end(ends, now)
        return planned

    def _phone_run_end(self, ends: datetime, now: datetime) -> list[Planned]:
        if not self.answers_phone or now < ends:
            return []
        return [("run_end", ends, None, None)]

    def _chat_events(self, now: datetime) -> list[Planned]:
        # Each line's run, one after another in the session's one log. The
        # Wi-Fi line's model call fails as the network goes.
        planned: list[Planned] = []
        for native_id, at in self.lines.items():
            cause = inbound_event_id("terminal", native_id)
            planned.append(("run_started", at, cause, None))
            if not self.chat_asks:
                planned.append(("run_end", at, None, None))
                continue
            planned.append(("model_request", at, None, None))
            answer_at = self._answer_at(native_id, at)
            if answer_at is not None and now >= answer_at:
                planned.append(("model_response", answer_at, None, None))
                planned.append(("run_end", answer_at, None, None))
        return planned

    def _answer_at(self, native_id: str, at: datetime) -> datetime | None:
        if native_id.endswith("-lid"):
            if self.short_calls:
                return at + timedelta(seconds=1)
            return self.wakes.get(CLOSE_LID_AND_SEND)
        if native_id.endswith("-wifi"):
            if not self.wifi_line_ends:
                return None
            if self.call_ends_first:
                # It ends 2 seconds after you are told, before Wi-Fi goes.
                return self.wifi_told and self.wifi_told + timedelta(seconds=2)
            # The call fails as the network goes, before the script sees
            # Wi-Fi off.
            return self.off and self.off[0] + timedelta(seconds=0.5)
        return at

    def _job_events(self, now: datetime) -> list[Planned]:
        assert self.job_at is not None
        at = self.job_at
        planned: list[Planned] = [("run_started", at, "job-brief", None)]
        if not self.job_asks:
            return planned
        planned.append(("model_request", at, None, None))
        wake = self.wakes.get(CLOSE_LID)
        if self.short_calls:
            answer_at: datetime | None = at + timedelta(seconds=1)
        elif self.dark_wake and wake is not None:
            asleep = wake - timedelta(seconds=self.lid_s)
            answer_at = asleep + timedelta(seconds=DARK_AFTER_S + 5)
        else:
            answer_at = self.wakes.get(CLOSE_LID)
        if answer_at is not None and now >= answer_at:
            planned.append(("model_response", answer_at, None, None))
            planned.append(("run_end", answer_at, None, None))
        return planned

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        await read_frame(reader)
        await write_frame(writer, {"type": "attached", "session": SESSION, "lines": []})
        line = await read_frame(reader)
        assert line is not None
        native_id = str(line["id"])
        await write_frame(writer, {"type": "ack", "id": native_id})
        self.lines.setdefault(native_id, self.clock.now())
        show: Frame = {
            "type": "show",
            "kind": "reply",
            "text": REPLY,
            "maybe_duplicate": False,
        }
        await write_frame(writer, show)
        while (frame := await read_frame(reader)) is not None:
            if frame == {"type": "bye"}:
                break
        writer.close()


def _events(session: str, planned: list[Planned]) -> tuple[Event, ...]:
    return tuple(
        _event(session, seq, kind, cause or "", _payload(session, kind), at, own_id)
        for seq, (kind, at, cause, own_id) in enumerate(planned, 1)
    )


def _payload(session: str, kind: str) -> JsonObject | None:
    # The Wi-Fi line's reply ended in the failure the network gave it.
    wifi = session == SESSION and kind == "model_response"
    return UNAVAILABLE if wifi else None


def _old_job_events() -> list[Planned]:
    old = WALL - timedelta(days=1)
    return [
        ("run_started", old, "job-brief", None),
        ("model_request", old, None, None),
        ("model_response", old, None, None),
        ("run_end", old, None, None),
    ]


def _phone_id(n: str) -> str:
    return inbound_event_id("telegram", f"tg-{n}")


def _run(session: str, cause: str, kinds: tuple[str, ...]) -> tuple[Event, ...]:
    return tuple(_event(session, seq, kind, cause) for seq, kind in enumerate(kinds, 1))


def _event(
    session: str,
    seq: int,
    kind: str,
    cause: str,
    payload: JsonObject | None = None,
    at: datetime = WALL,
    own_id: str | None = None,
) -> Event:
    return Event(
        session_id=session,
        seq=seq,
        pos=seq,
        event_id=own_id or event_id_for(session, seq),
        type=kind,
        v=1,
        payload=payload or {},
        at=f"{at:%Y-%m-%dT%H:%M:%S}.{at.microsecond // 1000:03d}Z",
        run_id="run-1",
        step=None,
        duration_ms=None,
        cause=cause,
    )


def _occurrence(at: datetime, session: str = JOB_SESSION) -> OccurrenceRow:
    return OccurrenceRow(
        key=f"{JOB_ID}@{at:%Y-%m-%dT%H:%M:%SZ}",
        job_id=JOB_ID,
        due_at=f"{at:%Y-%m-%dT%H:%M:%S.000Z}",
        state="running",
        reason=None,
        mode="on_time",
        session_id=session,
        deliver_to="telegram",
        jobs_hash="a" * 64,
        job_hash="b" * 64,
        job_json="{}",
        claimed_at=AT,
        ended_at=None,
    )


def _from_terminal(native_id: str) -> InboxRow:
    inbound = dataclasses.replace(
        _from_phone("x"), channel="terminal", native_id=native_id, conversation="t"
    )
    return InboxRow(inbound, (SESSION, 1))


def _from_phone(n: str) -> Inbound:
    return Inbound(
        channel="telegram",
        native_id=f"tg-{n}",
        conversation="chat-1",
        sender=Sender("made-up-sender", True),
        kind="message",
        text=f"A made-up message {n}.",
        sent_at=AT,
        received_at=AT,
    )


def _play(
    folder: Path, mac: MadeUpMac, quiet: bool = True
) -> tuple[Played, list[Step]]:
    written: list[Step] = []

    async def play() -> Played:
        path = folder / "t.sock"
        server = await asyncio.start_unix_server(mac.serve, path)
        att = Attended(
            clock=mac.session_clock(),
            connect=at_socket(path),
            read=mac.read,
            ready=mac.ready,
            tell=mac.tell,
            idle_s=mac.idle_s,
            sleep_now=mac.sleep_now,
            power_log=mac.power_log,
            wifi_on=mac.wifi_on,
            service_log=mac.service_log,
            zone=UTC,
            put_job=mac.put_job,
            read_clocks=mac.read_clocks,
            quiet=lambda: quiet,
        )
        try:
            return await asyncio.wait_for(
                play_attended(att, STAMP, barrier_of(STAMP), written.append), 60.0
            )
        finally:
            server.close()

    return asyncio.run(play()), written


def _step[T](played: Played, kind: type[T], index: int = 0) -> T:
    return [step for step in played.steps if isinstance(step, kind)][index]


def test_a_whole_session_on_a_mac_that_does_each_step_breaks_no_rule(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    played, written = _play(short_tmp, mac)
    assert written == list(played.steps)
    assert [type(step) for step in played.steps] == [
        SleepAsked,
        LidClosed,
        ClocksOverLid,
        LidClosed,
        FromPhone,
        WifiDropped,
    ]
    asked = _step(played, SleepAsked)
    assert asked.status == 0 and asked.slept is not None
    # The sleep is asked once your hands have been still for 10 seconds.
    assert asked.still_s is not None and 10.0 <= asked.still_s <= 20.0
    assert asked.slept.sleep.reason == "Software Sleep pid=812"
    assert asked.slept.sleep.pid == 812
    job, chat = _step(played, LidClosed), _step(played, LidClosed, 1)
    assert (job.during, chat.during) == ("job", "chat")
    for lid in (job, chat):
        assert lid.run_seen and lid.call_open and lid.slept is not None
        assert lid.slept.seconds == SLEEP_S
    # You are told to close the lid only once this session's job has run,
    # not on the job's run from an earlier session.
    told_at = mac.wakes[CLOSE_LID] - timedelta(seconds=SLEEP_S + ASLEEP_AFTER_S)
    assert mac.job_at is not None and told_at >= mac.job_at
    # Both came while one run was open, and were answered by it.
    assert _step(played, FromPhone) == FromPhone(2, 2)
    assert played.quiet and played.barrier_ended
    assert list(mac.lines)[-1] == barrier_of(STAMP).native_id
    assert attended_wrong(played) == []


def test_a_job_s_call_answered_in_a_dark_wake_was_open_as_the_mac_slept(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.dark_wake = True
    played, _ = _play(short_tmp, mac)
    job = _step(played, LidClosed)
    assert job.call_open and job.slept is not None and job.slept.dark_wakes == 1
    assert attended_wrong(played) == []
    assert sleep_model_said(played.steps) == [
        "The sleep model was not measured: dark wakes came while the lid was shut (1)."
    ]


def test_a_lid_shut_past_the_wait_is_still_read_back_when_the_wait_paused(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.loop_pauses = True
    mac.lid_s = SLEEP_WAIT.total_seconds() + 60.0
    played, _ = _play(short_tmp, mac)
    for during in (0, 1):
        slept = _step(played, LidClosed, during).slept
        assert slept is not None and slept.seconds == mac.lid_s
    assert attended_wrong(played) == []


def test_phone_messages_answered_in_runs_of_their_own_are_both_waited_for(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.phone_gap_s = 60.0
    played, _ = _play(short_tmp, mac)
    assert _step(played, FromPhone) == FromPhone(2, 2)
    assert attended_wrong(played) == []


def test_lid_closes_after_the_model_calls_ended_are_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.short_calls = True
    played, _ = _play(short_tmp, mac)
    assert not _step(played, LidClosed).call_open
    assert not _step(played, LidClosed, 1).call_open
    assert attended_wrong(played) == [
        "the job run's model call ended before the lid closed",
        "the chat run's model call ended before the lid closed",
    ]


def test_the_clocks_are_read_from_the_timer_s_arming_to_the_wake(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    played, _ = _play(short_tmp, mac)
    lid, measured = _step(played, LidClosed), _step(played, ClocksOverLid)
    assert lid.slept is not None
    # The made-up Mac's clocks all move on, as it never really sleeps.
    assert set(measured.moved) == set(mac.read_clocks())
    assert SLEEP_S <= measured.moved["wall"] <= SLEEP_S + 20.0
    for moved in measured.moved.values():
        assert abs(moved - measured.moved["wall"]) <= 2.0
    assert abs(measured.timer_wall_s - 60.0) <= 2.0
    # The timer is armed as you are told to close the lid, which the Mac
    # does 3 seconds later.
    due_after_sleep = (measured.timer_due - lid.slept.sleep.at).total_seconds()
    assert abs(due_after_sleep - (60.0 - ASLEEP_AFTER_S)) <= 2.0


def test_the_wifi_drop_is_read_back_from_wifi_and_the_service_log(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    played, _ = _play(short_tmp, mac)
    dropped = _step(played, WifiDropped)
    assert mac.off is not None and dropped.off_at and dropped.on_at
    assert abs((dropped.off_at - mac.off[0]).total_seconds()) <= 5.0
    assert abs((dropped.on_at - mac.off[1]).total_seconds()) <= 5.0
    assert dropped.call_open
    assert dropped.poll_failures == (FAILED_LINE,)
    # The good poll's line came 20 seconds after Wi-Fi was on, and Telegram
    # held it 12: it was sent 8 seconds after.
    assert dropped.again_after_s is not None
    assert abs(dropped.again_after_s - 8.0) <= 3.0
    assert dropped.call_failures == ("unavailable",)
    assert dropped.line_ended
    # You hear that nothing more needs you as soon as Wi-Fi is seen on, not
    # after the good poll 20 seconds later or the quiet wait.
    told = {text: at for at, text in mac.told_at}
    assert (told[ALL_DONE] - dropped.on_at).total_seconds() < POWER_POLL_S


def test_each_prompt_comes_in_order_and_the_lid_only_once_a_run_asks(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    _play(short_tmp, mac)
    asked = [t for t in mac.told if t.startswith("You:")]
    # You press Enter before each step, so you are watching as it comes.
    assert asked[1:] == [
        ASK_SLEEP,
        BEFORE_JOB_LID,
        CLOSE_LID,
        BEFORE_CHAT_LID,
        CLOSE_LID_AND_SEND,
        BEFORE_WIFI,
        WIFI_OFF,
        ALL_DONE,
    ]
    # Each step's warning waits for your Enter.
    assert mac.readied == [READY, BEFORE_JOB_LID, BEFORE_CHAT_LID, BEFORE_WIFI]
    assert mac.job_at is not None and mac.job_at.second == 0


def test_a_refused_sleep_is_written_down_and_breaks_no_rule(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.sleepnow_status = 1
    played, _ = _play(short_tmp, mac)
    assert _step(played, SleepAsked) == SleepAsked(_still(played), 1, None)
    assert attended_wrong(played) == []
    # A refused sleep is not waited for: the job is put at once.
    assert mac.job_at is not None and mac.job_at - WALL < timedelta(minutes=5)


def _still(played: Played) -> float | None:
    return _step(played, SleepAsked).still_s


def test_the_sleep_is_asked_only_once_your_hands_are_still(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.hands_off_after_s = 40.0
    played, _ = _play(short_tmp, mac)
    told = next(at for at, text in mac.told_at if text == ASK_SLEEP)
    assert mac.sleep_asked_at is not None
    waited = (mac.sleep_asked_at - told).total_seconds()
    assert 50.0 <= waited <= 60.0
    assert attended_wrong(played) == []


def test_an_idle_time_unreadable_at_first_is_read_again(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.unreadable_reads = 30
    played, _ = _play(short_tmp, mac)
    still_s = _still(played)
    assert still_s is not None and still_s >= 10.0
    assert mac.sleep_asked_at is not None
    assert attended_wrong(played) == []


@pytest.mark.parametrize("idle", ["never_still", "unreadable"])
def test_hands_never_still_ask_no_sleep_and_are_named(
    short_tmp: Path, idle: str
) -> None:
    mac = MadeUpMac(ScaledClock())
    if idle == "never_still":
        mac.hands_off_after_s = None
    else:
        mac.unreadable_reads = 10**6
    played, _ = _play(short_tmp, mac)
    assert mac.sleep_asked_at is None
    assert _step(played, SleepAsked) == SleepAsked(None, None, None)
    assert attended_wrong(played) == [
        "your keyboard and trackpad were never still for 10 seconds,"
        " so no sleep was asked"
    ]
    # The wait for still hands lasts its two minutes, then the session goes on.
    told = {text: at for at, text in mac.told_at}
    waited = (told[BEFORE_JOB_LID] - told[ASK_SLEEP]).total_seconds()
    assert 120.0 <= waited <= 140.0
    assert mac.job_at is not None


def test_sleeps_never_read_back_are_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.sleeps = False
    played, _ = _play(short_tmp, mac)
    wrong = attended_wrong(played)
    assert "the sleep pmset sleepnow asked for was not read back from its log" in wrong
    assert "the lid close in the job run was not read back" in wrong
    assert "the lid close in the chat run was not read back" in wrong


def test_a_job_that_never_asks_its_model_is_named_and_the_session_goes_on(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.job_asks = False
    played, _ = _play(short_tmp, mac)
    assert _step(played, LidClosed) == LidClosed("job", False, None, False)
    assert not any(isinstance(step, ClocksOverLid) for step in played.steps)
    assert CLOSE_LID not in mac.told
    assert attended_wrong(played) == ["the job run never reached its model call"]


def test_chat_runs_that_never_ask_their_model_are_named_and_nothing_is_asked_of_you(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.chat_asks = False
    played, _ = _play(short_tmp, mac)
    assert _step(played, LidClosed, 1) == LidClosed("chat", False, None, False)
    assert not any(isinstance(step, FromPhone) for step in played.steps)
    assert CLOSE_LID_AND_SEND not in mac.told and WIFI_OFF not in mac.told
    # You still hear that nothing more needs you.
    assert mac.told[-1] == ALL_DONE
    dropped = _step(played, WifiDropped)
    assert (dropped.off_at, dropped.call_open, dropped.line_ended) == (
        None,
        False,
        True,
    )
    assert "the chat run never reached its model call" in attended_wrong(played)


def test_messages_from_your_phone_whose_runs_never_end_are_named(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.answers_phone = False
    played, _ = _play(short_tmp, mac)
    assert _step(played, FromPhone) == FromPhone(2, 0)
    assert attended_wrong(played) == ["2 messages from your phone were not answered"]


def test_one_message_from_your_phone_is_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.phone = 1
    played, _ = _play(short_tmp, mac)
    assert _step(played, FromPhone) == FromPhone(1, 1)
    assert attended_wrong(played) == ["1 messages came from your phone, fewer than 2"]


def test_more_messages_from_your_phone_all_answered_break_no_rule(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.phone = 4
    mac.phone_gap_s = 1.0
    played, _ = _play(short_tmp, mac)
    phone = _step(played, FromPhone)
    assert phone.messages >= 3 and phone.answered == phone.messages
    assert attended_wrong(played) == []


def test_wifi_that_never_goes_off_is_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.drops = False
    mac.call_ends_first = True
    played, _ = _play(short_tmp, mac)
    assert attended_wrong(played) == [
        "Wi-Fi was never seen off",
        "Wi-Fi was never seen on again",
        "no model call was open as Wi-Fi went off",
        "no poll of Telegram failed while Wi-Fi was off",
        "polling Telegram never worked again",
    ]


def test_wifi_whose_power_cannot_be_read_is_never_taken_as_off(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.wifi_reads = False
    played, _ = _play(short_tmp, mac)
    assert _step(played, WifiDropped).off_at is None
    assert "Wi-Fi was never seen off" in attended_wrong(played)


def test_a_trial_never_quiet_is_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    played, _ = _play(short_tmp, mac, quiet=False)
    assert not played.quiet and played.barrier_ended
    assert attended_wrong(played) == ["the trial was never quiet before the barrier"]


def test_a_wifi_line_whose_run_never_ends_is_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.wifi_line_ends = False
    played, _ = _play(short_tmp, mac)
    assert attended_wrong(played) == ["the line sent before the drop never ended"]


def test_a_barrier_that_never_ended_is_named() -> None:
    played = Played((), quiet=True, barrier_ended=False, talk=Talk())
    assert attended_wrong(played) == ["the barrier never ended"]


def test_polling_back_after_the_longest_backoff_and_long_poll_is_waited_for(
    short_tmp: Path,
) -> None:
    mac = MadeUpMac(ScaledClock())
    # The channel's longest wait between polls, then a poll held 50 seconds.
    mac.again_after_s = 300.0 + 50.0 + 5.0
    played, _ = _play(short_tmp, mac)
    again_after_s = _step(played, WifiDropped).again_after_s
    assert again_after_s is not None and abs(again_after_s - 343.0) <= 3.0
    assert attended_wrong(played) == []


def test_polling_that_never_works_again_is_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.polls_again = False
    played, _ = _play(short_tmp, mac)
    assert attended_wrong(played) == ["polling Telegram never worked again"]


def test_a_model_call_ended_before_the_drop_is_named(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    mac.call_ends_first = True
    played, _ = _play(short_tmp, mac)
    assert attended_wrong(played) == ["no model call was open as Wi-Fi went off"]


def test_the_report_holds_no_message_s_text_or_telegram_id(short_tmp: Path) -> None:
    mac = MadeUpMac(ScaledClock())
    played, _ = _play(short_tmp, mac)
    report = open_report(short_tmp / "store", "attended", WALL)
    written = step_writer(report)
    for step in played.steps:
        written(step)
    report.close()
    text = report.path.read_text()
    assert len(text.splitlines()) == len(played.steps)
    for secret in ("made-up message", "tg-", "lighthouse", REPLY, "made-up-sender"):
        assert secret not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert lines[0]["sleep"]["reason"] == "Software Sleep pid=812"
    assert lines[0]["still_s"] == _still(played)
    assert (lines[1]["step"], lines[1]["call_open"]) == ("lid_in_job_run", True)
    wifi = lines[-1]
    assert wifi["step"] == "wifi_dropped"
    assert wifi["poll_failures"] == [FAILED_LINE]
    assert wifi["call_failures"] == ["unavailable"]
    off_at = _step(played, WifiDropped).off_at
    assert off_at is not None and wifi["off_at"] == off_at.isoformat()


# What the session reads: pmset's log.

# A made-up stretch of the log: a sleep before `since`, a lid close, a
# wake request, a dark wake and its sleep, and the lid opened.
PMSET = (
    "2026-12-05 00:59:00 +0000 Sleep               \tEntering Sleep state due to"
    " 'Maintenance Sleep':TCPKeepAlive=active Using AC\n"
    "2026-12-05 01:00:05 +0000 Sleep               \tEntering Sleep state due to"
    " 'Clamshell Sleep':TCPKeepAlive=active Using BATT (Charge:80%) 2 secs\n"
    "2026-12-05 01:01:00 +0000 Wake Requests       \t[process=mDNSResponder"
    " request=Maintenance deltaSecs=7200]\n"
    "2026-12-05 01:02:00 +0000 DarkWake            \tDarkWake from Normal Sleep"
    " [CDN] : due to EC.RTC/Maintenance Using BATT (Charge:80%) 45 secs\n"
    "2026-12-05 01:02:45 +0000 Sleep               \tEntering Sleep state due to"
    " 'Maintenance Sleep':TCPKeepAlive=active Using BATT\n"
    "2026-12-05 01:05:05 +0000 Wake                \tWake from Normal Sleep"
    " [CDNVA] : due to EC.LidOpen/Lid Open Using BATT (Charge:79%) 3 secs\n"
)


def test_pmset_s_sleeps_and_wakes_are_read_from_their_own_lines() -> None:
    since = datetime(2026, 12, 5, 1, 0, 0, tzinfo=UTC)
    lines = power_lines(PMSET, since)
    assert [line.kind for line in lines] == ["Sleep", "DarkWake", "Sleep", "Wake"]
    assert lines[0] == PowerLine(
        "Sleep", datetime(2026, 12, 5, 1, 0, 5, tzinfo=UTC), "Clamshell Sleep", None
    )
    assert lines[1].reason == "EC.RTC/Maintenance"
    assert lines[3].reason == "EC.LidOpen/Lid Open"


def test_a_sleep_is_ended_by_a_full_wake_not_a_dark_one() -> None:
    since = datetime(2026, 12, 5, 1, 0, 0, tzinfo=UTC)
    slept = first_sleep(power_lines(PMSET, since))
    assert slept is not None
    assert slept.sleep.reason == "Clamshell Sleep"
    assert slept.wake.reason == "EC.LidOpen/Lid Open"
    assert (slept.dark_wakes, slept.seconds) == (1, 300.0)
    until_dark = PMSET.split("2026-12-05 01:02:45")[0]
    assert first_sleep(power_lines(until_dark, since)) is None


def test_a_full_wake_after_a_dark_one_ends_the_sleep() -> None:
    text = (
        "2026-12-05 01:00:05 +0000 Sleep               \tEntering Sleep state"
        " due to 'Clamshell Sleep':TCPKeepAlive=active Using BATT\n"
        "2026-12-05 01:02:00 +0000 DarkWake            \tDarkWake from Deep Idle"
        " [CDN] : due to EC.RTC/Maintenance Using BATT\n"
        "2026-12-05 01:05:05 +0000 Wake                \tDarkWake to FullWake"
        " from Deep Idle [CDNVA] : due to HID Activity Using BATT\n"
    )
    since = datetime(2026, 12, 5, 1, 0, 0, tzinfo=UTC)
    slept = first_sleep(power_lines(text, since))
    assert slept is not None
    assert (slept.wake.reason, slept.dark_wakes, slept.seconds) == (
        "HID Activity",
        1,
        300.0,
    )


def test_a_time_in_another_zone_is_read_as_its_instant() -> None:
    text = (
        "2026-12-04 17:00:05 -0800 Sleep               \tEntering Sleep state"
        " due to 'Software Sleep pid=9':x\n"
    )
    lines = power_lines(text, datetime(2026, 12, 5, 1, 0, 0, tzinfo=UTC))
    assert [(line.at, line.pid) for line in lines] == [
        (datetime(2026, 12, 5, 1, 0, 5, tzinfo=UTC), 9)
    ]


# What the session reads: the service log.

# A made-up stretch of the service log: a failure before `since`, one
# after, a line of another kind, and polling working again.
SERVICE_LOG = (
    "2026-12-05 01:00:00,100 WARNING lamplighter.adapters.telegram.channel:"
    " Polling Telegram failed: an old failure\n"
    "2026-12-05 01:10:00,250 WARNING lamplighter.adapters.telegram.channel:"
    " Polling Telegram failed: Telegram could not be reached.\n"
    "2026-12-05 01:11:00,000 INFO lamplighter.app.service:"
    " A service notice was sent to Telegram: made-up\n"
    "2026-12-05 01:12:30,500 INFO lamplighter.adapters.telegram.channel:"
    " Polling Telegram works again. Failed polls before it: 2."
    " Telegram held the poll that worked for 12.5 s.\n"
)


def test_the_service_log_s_poll_lines_are_read_with_their_times() -> None:
    lines = poll_lines(SERVICE_LOG, UTC, datetime(2026, 12, 5, 1, 5, tzinfo=UTC))
    assert lines == [
        PollFailed(
            datetime(2026, 12, 5, 1, 10, 0, 250000, tzinfo=UTC),
            "Telegram could not be reached.",
        ),
        PollAgain(datetime(2026, 12, 5, 1, 12, 18, tzinfo=UTC), 2),
    ]


def test_the_service_log_s_times_are_in_the_mac_s_zone() -> None:
    pacific = ZoneInfo("America/Los_Angeles")
    lines = poll_lines(SERVICE_LOG, pacific, datetime(2026, 12, 5, 9, 5, tzinfo=UTC))
    assert lines[0] == PollFailed(
        datetime(2026, 12, 5, 9, 10, 0, 250000, tzinfo=UTC),
        "Telegram could not be reached.",
    )
    assert len(lines) == 2


# What the session reads: the store.


FIRST = ("run_started", "model_request", "model_response", "run_end")


def test_a_run_is_read_from_its_start_to_its_end() -> None:
    events = (
        *_run(SESSION, "first", FIRST),
        *(
            dataclasses.replace(e, seq=e.seq + len(FIRST))
            for e in _run(SESSION, "second", ("run_started", "model_request"))
        ),
    )
    assert [e.type for e in run_of(events, "first")] == list(FIRST)
    second = run_of(events, "second")
    assert [e.seq for e in second] == [5, 6]
    assert run_of(events, "none") == []


def test_only_a_reply_that_ended_in_error_names_a_failure() -> None:
    ok: JsonObject = {"end": {"kind": "stop", "reason": "end_turn"}}
    run = (
        _event(SESSION, 1, "model_response", "c", UNAVAILABLE),
        _event(SESSION, 2, "model_response", "c", ok),
    )
    assert call_failures(run) == ["unavailable"]


def test_the_job_s_run_is_that_of_its_occurrence_due_at_the_minute_put() -> None:
    at = datetime(2026, 12, 5, 1, 2, tzinfo=UTC)
    events = _run(JOB_SESSION, "job-brief", ("run_started", "model_request"))
    old = _run(OLD_JOB_SESSION, "job-brief", FIRST)
    saved = Saved(
        events={JOB_SESSION: events, OLD_JOB_SESSION: old},
        # Newest first, as the ledger gives them.
        occurrences=(
            _occurrence(at),
            _occurrence(at - timedelta(days=1), OLD_JOB_SESSION),
        ),
    )
    assert [e.type for e in job_run(saved, JOB_ID, at)] == [
        "run_started",
        "model_request",
    ]
    earlier = at - timedelta(days=1)
    assert [e.session_id for e in job_run(saved, JOB_ID, earlier)] == [
        OLD_JOB_SESSION
    ] * len(FIRST)
    assert job_run(saved, JOB_ID, at + timedelta(minutes=1)) == []
    assert job_run(saved, "another", at) == []
    assert job_run(Saved(events={}), JOB_ID, at) == []


def test_a_call_is_open_at_a_time_by_its_events_saved_times() -> None:
    request, response = WALL, WALL + timedelta(seconds=30)
    run = (
        _event(SESSION, 1, "run_started", "c", at=request),
        _event(SESSION, 2, "model_request", "c", at=request),
        _event(SESSION, 3, "model_response", "c", at=response),
    )
    assert not call_open_at(run, request - timedelta(seconds=1))
    assert call_open_at(run, request)
    assert call_open_at(run, response - timedelta(seconds=1))
    assert not call_open_at(run, response)


def _phone_run(*planned: Planned) -> Saved:
    first, second = (InboxRow(_from_phone(n), (PHONE_SESSION, 1)) for n in "01")
    events = {PHONE_SESSION: _events(PHONE_SESSION, list(planned))}
    return Saved(events=events, inbox=(first, second))


def test_a_phone_message_is_answered_once_the_run_that_took_it_ended() -> None:
    started = ("run_started", WALL, _phone_id("0"), None)
    took_first = ("user_message", WALL, None, _phone_id("0"))
    # The second came while the first's run was open, and joined it.
    took_second = ("user_message", WALL, None, _phone_id("1"))
    ended = ("run_end", WALL, None, None)
    saved = _phone_run(started, took_first, took_second, ended)
    first, second = saved.inbox
    assert phone_messages(saved, frozenset()) == [first, second]
    assert phone_messages(saved, frozenset({"tg-0"})) == [second]
    assert answered(saved, first) and answered(saved, second)
    open_run = _phone_run(started, took_first, took_second)
    assert not answered(open_run, first) and not answered(open_run, second)
    not_taken = _phone_run(started, took_first, ended)
    assert not answered(not_taken, second)
    # A run that ended before the message came is not its run.
    taken_after = _phone_run(started, took_first, ended, took_second)
    assert not answered(taken_after, second)
    assert not answered(saved, InboxRow(_from_phone("0"), None))


def test_a_phone_message_with_a_row_unsent_is_not_answered() -> None:
    started = ("run_started", WALL, _phone_id("0"), None)
    took = ("user_message", WALL, None, _phone_id("0"))
    saved = _phone_run(started, took, ("run_end", WALL, None, None))
    out = Outbound(out_id_for(PHONE_SESSION, 2), PHONE_SESSION, "reply", REPLY)
    states = (("sent", True), ("sending", False), ("pending", False))
    for state, said in (*states, ("given_up", False)):
        with_row = dataclasses.replace(saved, outbox=(OutboxRow(out, state),))
        assert answered(with_row, saved.inbox[0]) is said


# The Mac side: the jobs file, the rules and the sleep model.


def test_the_once_job_is_one_the_service_reads() -> None:
    # 17:07 on the US west coast is 01:07 the next day in UTC.
    at = datetime(2026, 12, 4, 17, 7, tzinfo=ZoneInfo("America/Los_Angeles"))
    read = read_jobs_file(once_job(at).encode(), LIMITS)
    assert isinstance(read, JobsFile)
    assert read.zone == "UTC"
    assert [(job.id, job.once, job.channel) for job in read.jobs] == [
        (JOB_ID, "2026-12-05 01:07", "telegram")
    ]


def test_what_was_typed_before_a_prompt_is_dropped() -> None:
    lead, follow = os.openpty()
    # A selector, not `select.select`, which refuses a descriptor past 1023.
    with (
        open(follow, encoding="utf-8") as terminal,
        selectors.DefaultSelector() as ready,
    ):
        ready.register(terminal, selectors.EVENT_READ)
        os.write(lead, b"\n\n")
        drop_typed_ahead(terminal)
        assert ready.select(0.2) == []
        os.write(lead, b"\n")
        assert len(ready.select(2.0)) == 1
    os.close(lead)


def test_a_stdin_that_is_no_terminal_is_left_alone(tmp_path: Path) -> None:
    piped = tmp_path / "in.txt"
    piped.write_text("\n")
    with piped.open(encoding="utf-8") as stdin:
        drop_typed_ahead(stdin)
        assert stdin.readline() == "\n"


def test_the_barrier_has_an_id_of_its_own() -> None:
    assert barrier_of(STAMP).native_id == f"attended-{STAMP}-barrier"


def test_a_step_with_nothing_wrong_names_nothing() -> None:
    assert step_wrong(SleepAsked(10.0, None, None)) == [
        "pmset sleepnow did not end within 30 seconds"
    ]
    assert step_wrong(SleepAsked(None, None, None)) == [
        "your keyboard and trackpad were never still for 10 seconds,"
        " so no sleep was asked"
    ]
    assert step_wrong(FromPhone(2, 1)) == [
        "1 messages from your phone were not answered"
    ]
    assert step_wrong(FromPhone(3, 3)) == []
    assert step_wrong(FromPhone(3, 2)) == [
        "1 messages from your phone were not answered"
    ]
    assert step_wrong(FromPhone(2, 2)) == []
    stuck = WifiDropped(WALL, WALL, True, ("made-up",), 8.0, (), line_ended=False)
    assert step_wrong(stuck) == ["the line sent before the drop never ended"]


def _slept(seconds: float, at_s: float = 10.0) -> Slept:
    asleep = WALL + timedelta(seconds=at_s)
    return Slept(
        PowerLine("Sleep", asleep, "Clamshell Sleep", None),
        PowerLine("Wake", asleep + timedelta(seconds=seconds), "Lid Open", None),
        0,
    )


def _measured(sleep_s: float, **off: float) -> ClocksOverLid:
    # Over 400 seconds of the wall clock with a sleep of `sleep_s`, as the
    # model says, but for the clocks moved by `off`.
    wall = 400.0
    moved = {
        "wall": wall,
        "service_monotonic": wall,
        "time_monotonic": wall - sleep_s,
        "clock_monotonic": wall,
        "clock_monotonic_raw": wall,
    }
    for name, by in off.items():
        moved[name] += by
    return ClocksOverLid(moved, 60.0 + sleep_s, WALL + timedelta(seconds=60))


def _lid(slept: Slept | None) -> LidClosed:
    return LidClosed("job", True, slept, True)


def test_the_sleep_model_is_said_to_hold_when_it_does() -> None:
    steps = [_lid(_slept(300.0)), _measured(300.0)]
    assert sleep_model_said(steps) == ["The sleep model holds over the lid close."]


def test_each_difference_from_the_sleep_model_is_said() -> None:
    steps = [_lid(_slept(300.0)), _measured(300.0, clock_monotonic=-300.0)]
    assert sleep_model_said(steps) == [
        "The sleep model differs: clock_monotonic moved 100.0 s, the wall clock 400.0 s"
    ]


def test_a_sleep_with_dark_wakes_is_not_judged() -> None:
    dark = dataclasses.replace(_slept(300.0), dark_wakes=2)
    steps = [_lid(dark), _measured(300.0, time_monotonic=40.0)]
    assert sleep_model_said(steps) == [
        "The sleep model was not measured: dark wakes came while the lid was shut (2)."
    ]


def test_a_lid_close_not_read_back_leaves_the_sleep_model_unmeasured() -> None:
    unread = "The sleep model was not measured: the lid close was not read back."
    assert sleep_model_said([_lid(None), _measured(300.0)]) == [unread]
    assert sleep_model_said([_lid(_slept(300.0))]) == [unread]
    chat = dataclasses.replace(_lid(_slept(300.0)), during="chat")
    assert sleep_model_said([chat, _measured(300.0)]) == [unread]


def test_clocks_that_move_as_the_model_says_differ_in_nothing() -> None:
    assert sleep_model_differs(_measured(300.0), _slept(300.0)) == []


def test_clocks_within_two_seconds_of_the_model_differ_in_nothing() -> None:
    measured = _measured(300.0, clock_monotonic=1.5, time_monotonic=-1.5)
    near = dataclasses.replace(measured, timer_wall_s=361.5)
    assert sleep_model_differs(near, _slept(300.0)) == []


def test_each_clock_off_the_model_is_named() -> None:
    measured = _measured(300.0, clock_monotonic_raw=-300.0, time_monotonic=300.0)
    assert sleep_model_differs(measured, _slept(300.0)) == [
        "clock_monotonic_raw moved 100.0 s, the wall clock 400.0 s",
        "time_monotonic moved 400.0 s, awake 100.0 s",
    ]


def test_a_timer_that_fired_on_time_through_a_sleep_is_named() -> None:
    measured = dataclasses.replace(_measured(300.0), timer_wall_s=60.0)
    assert sleep_model_differs(measured, _slept(300.0)) == [
        "the timer took 60.0 s, not 360.0 s"
    ]


def test_a_lid_closed_after_the_timer_was_due_says_nothing_of_the_timer() -> None:
    measured = dataclasses.replace(_measured(300.0), timer_wall_s=60.0)
    assert sleep_model_differs(measured, _slept(300.0, at_s=90.0)) == []
