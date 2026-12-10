"""The `soak` session's loop, on a made-up trial and Mac with a fast clock."""

import asyncio
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.app.launchd import Ran
from scripts.trial.restarts import restart_wrong
from scripts.trial.sessions.kills import Trial
from scripts.trial.sessions.soak import (
    WIFI_TRIES,
    DropPlayed,
    Noted,
    Played,
    SleepPlayed,
    Soak,
    play_soak,
)
from scripts.trial.soak_plan import Fault, SoakLine, SoakPlan
from scripts.trial.soak_samples import Sample, Sizes
from scripts.trial.socket_client import Line
from tests.scaled_clock import WALL, ScaledClock
from tests.service_table.scripted_terminal import at_socket
from tests.test_trial_kills import MadeUpTrial

MINUTE = timedelta(minutes=1)
IDLE_S = 900.0
# An hour's soak: two lines, a kill, a sleep of 20 minutes and a drop of 5.
# The sleep starts between two samples: with a sample at its time, which
# of the two came first would be a race.
PLAN = SoakPlan(
    seed=7,
    began=WALL,
    ends=WALL + 60 * MINUTE,
    kills=(WALL + 10 * MINUTE,),
    sleeps=(Fault(WALL + 24 * MINUTE, 1_200.0),),
    drops=(Fault(WALL + 45 * MINUTE, 300.0),),
    lines=(
        SoakLine(WALL + 5 * MINUTE, "soak-t-0", "What is 0 times 3?"),
        SoakLine(WALL + 35 * MINUTE, "soak-t-1", "What is 1 times 3?"),
    ),
)
BARRIER = Line("soak-t-barrier", "This is the last line. Reply with done.")


class MadeUpMac:
    """The Mac's idle time, sleeps, Wi-Fi and samples, as the session sees them.

    `idle` gives each ask of the idle time in turn, then `IDLE_S`.
    `sleep_status` is what `pmset sleepnow` ends with. `off_status` is
    what turning Wi-Fi off ends with: not 0 leaves it on, unless
    `off_anyway`. `on_fails` is
    how many times turning it on fails before it works. `sample_s` is how
    long the first sample takes, in the clock's seconds, and a sample from
    `fails_from` on raises. `wifi_unread` is how many reads of Wi-Fi raise
    first. `logs_sleeps` False keeps sleeps out of the power log. `did`
    holds each thing done to the Mac, in order, with its time.
    """

    def __init__(self, clock: ScaledClock) -> None:
        self.clock = clock
        self.idle: list[float | None] = []
        self.sleep_status: int | None = 0
        self.off_status = 0
        self.off_anyway = False
        self.on_fails = 0
        self.sample_s = 0.0
        self.fails_from: datetime | None = None
        self.wifi_unread = 0
        self.logs_sleeps = True
        self.wifi = True
        self.slept_at: datetime | None = None
        self.did: list[tuple[str, datetime]] = []

    def idle_s(self) -> float | None:
        return self.idle.pop(0) if self.idle else IDLE_S

    def sleep_now(self) -> Ran:
        self.did.append(("sleep", self.clock.now()))
        if self.sleep_status == 0:
            self.slept_at = self.clock.now()
        return Ran(self.sleep_status, "")

    def let_sleep(self) -> None:
        self.did.append(("let sleep", self.clock.now()))

    def hold_awake(self) -> None:
        self.did.append(("hold awake", self.clock.now()))

    def set_wifi(self, on: bool) -> Ran:
        self.did.append(("wifi on" if on else "wifi off", self.clock.now()))
        if not on:
            self.wifi = self.off_status != 0 and not self.off_anyway
            return Ran(self.off_status, "")
        if self.on_fails > 0:
            self.on_fails -= 1
            return Ran(1, "")
        self.wifi = True
        return Ran(0, "")

    def wifi_on(self) -> bool | None:
        if self.wifi_unread > 0:
            self.wifi_unread -= 1
            raise RuntimeError("A made-up failure to read Wi-Fi.")
        return self.wifi

    def power_log(self) -> str:
        # The sleep the session asked for, and its wake once it is past.
        if self.slept_at is None or not self.logs_sleeps:
            return ""
        lines = [
            f"{self.slept_at:%Y-%m-%d %H:%M:%S} +0000 Sleep               \t"
            "Entering Sleep state due to 'Software Sleep pid=812':Using AC"
        ]
        now = self.clock.now()
        if now > self.slept_at:
            lines.append(
                f"{now:%Y-%m-%d %H:%M:%S} +0000 Wake                \t"
                "Wake from Normal Sleep [CDNVA] : due to RTC/Alarm Using AC"
            )
        return "\n".join(lines) + "\n"

    def sample(self, pid: int | None, at: datetime, slept: bool) -> Sample:
        if self.fails_from is not None and at >= self.fails_from:
            raise RuntimeError("A made-up failure to sample.")
        if self.sample_s:
            time.sleep(self.sample_s / self.clock.SCALE)
            self.sample_s = 0.0
        return Sample(at, pid, 1, 1, 1, Sizes(1, 0, 0, 0), slept)

    def done(self, what: str) -> list[datetime]:
        return [at for thing, at in self.did if thing == what]


def _play(
    folder: Path,
    mac: MadeUpMac,
    trial: MadeUpTrial,
    plan: SoakPlan = PLAN,
    noted: list[Noted] | None = None,
) -> Played:
    kept = noted if noted is not None else []

    async def play() -> Played:
        path = folder / "t.sock"
        server = await asyncio.start_unix_server(trial.serve, path)
        try:
            return await asyncio.wait_for(
                play_soak(_soak(path, mac, trial), plan, BARRIER, kept.append), 60.0
            )
        finally:
            server.close()

    return asyncio.run(play())


def _soak(path: Path, mac: MadeUpMac, trial: MadeUpTrial) -> Soak:
    return Soak(
        trial=Trial(
            clock=trial.clock,
            connect=at_socket(path),
            read=trial.read,
            printed=trial.printed,
            last_start=lambda: trial.starts[-1],
            run_open=trial.run_open,
            kill=trial.kill,
            kickstart=trial.kickstart,
            quiet=lambda: trial.quiet,
        ),
        idle_s=mac.idle_s,
        sleep_now=mac.sleep_now,
        let_sleep=mac.let_sleep,
        hold_awake=mac.hold_awake,
        set_wifi=mac.set_wifi,
        wifi_on=mac.wifi_on,
        power_log=mac.power_log,
        sample=mac.sample,
    )


def _made_up() -> tuple[MadeUpMac, MadeUpTrial]:
    clock = ScaledClock()
    return MadeUpMac(clock), MadeUpTrial(clock)


def _near(at: datetime | None, want: datetime) -> bool:
    # The fast clock moves on between two lines of the script, more so when
    # the machine is busy.
    return at is not None and abs((at - want).total_seconds()) < 120


def test_a_whole_soak_plays_every_line_fault_and_sample(short_tmp: Path) -> None:
    mac, trial = _made_up()
    noted: list[Noted] = []
    played = _play(short_tmp, mac, trial, noted=noted)
    assert (played.lines_ended, played.lines) == (2, 2)
    assert played.quiet and played.barrier_ended
    assert len(played.talk.taken) == 3
    # Each line comes at its time, and the barrier after the last.
    sent = [WALL + timedelta(seconds=s) for s in trial.sent_at]
    assert [_near(at, line.at) for at, line in zip(sent, PLAN.lines, strict=False)] == [
        True,
        True,
    ]
    assert len(sent) == 3 and sent[2] >= PLAN.ends
    [kill] = played.restarts
    assert kill.kind == "kill" and _near(kill.at, PLAN.kills[0])
    assert restart_wrong(kill, trial.starts[0][0]) == []
    [sleep] = played.sleeps
    assert _near(sleep.started_at, PLAN.sleeps[0].at)
    assert (sleep.waits, sleep.status) == (0, 0)
    assert sleep.slept is not None and _near(sleep.slept.wake.at, PLAN.sleeps[0].ends)
    [drop] = played.drops
    assert _near(drop.started_at, PLAN.drops[0].at)
    assert (drop.off_status, drop.off_seen, drop.on_status, drop.on_seen) == (
        0,
        False,
        0,
        True,
    )
    assert _near(mac.done("wifi on")[0], PLAN.drops[0].ends)
    # Every noted thing is in what was played, as each ended.
    assert [n for n in noted if not isinstance(n, Sample)] == [kill, sleep, drop]
    assert [n for n in noted if isinstance(n, Sample)] == list(played.samples)


def test_a_trial_never_quiet_says_so_and_still_sends_the_barrier(
    short_tmp: Path,
) -> None:
    mac, trial = _made_up()
    trial.quiet = False
    played = _play(short_tmp, mac, trial)
    assert not played.quiet and played.barrier_ended


def test_a_sample_every_10_minutes_says_whether_the_mac_slept(short_tmp: Path) -> None:
    mac, trial = _made_up()
    played = _play(short_tmp, mac, trial)
    times = [sample.at for sample in played.samples]
    assert len(times) == 7
    assert all(_near(at, WALL + n * 10 * MINUTE) for n, at in enumerate(times))
    # Each sample reads the pid running then: the kill at 10 minutes, which
    # comes with the second sample, starts 101.
    pids = [s.pid for s in played.samples]
    assert pids[0] == 100 and set(pids[2:]) == {101}
    # Only the first sample after the sleep began says the Mac slept.
    assert [s.slept for s in played.samples] == [
        False,
        False,
        False,
        True,
        False,
        False,
        False,
    ]


def test_a_sample_late_by_more_than_its_gap_takes_up_at_the_next(
    short_tmp: Path,
) -> None:
    mac, trial = _made_up()
    mac.sample_s = 25 * 60.0
    played = _play(short_tmp, mac, trial)
    times = [sample.at for sample in played.samples]
    wanted = [0, 30, 40, 50, 60]
    assert len(times) == len(wanted)
    assert all(
        _near(at, WALL + n * MINUTE) for n, at in zip(wanted, times, strict=True)
    )


def test_the_mac_may_sleep_by_itself_only_over_a_sleep(short_tmp: Path) -> None:
    mac, trial = _made_up()
    _play(short_tmp, mac, trial)
    order = [thing for thing, _ in mac.did if "sleep" in thing or "awake" in thing]
    assert order == ["let sleep", "sleep", "hold awake"]
    assert mac.done("hold awake")[0] >= PLAN.sleeps[0].ends


def test_a_fault_waits_for_the_mac_to_be_idle(short_tmp: Path) -> None:
    # A sleep of 40 minutes: 20 are left after one wait of 10.
    plan = replace(
        PLAN,
        ends=WALL + 80 * MINUTE,
        sleeps=(Fault(WALL + 20 * MINUTE, 2_400.0),),
        drops=(Fault(WALL + 70 * MINUTE, 300.0),),
    )
    mac, trial = _made_up()
    mac.idle = [IDLE_S - 301.0]
    played = _play(short_tmp, mac, trial, plan)
    [sleep] = played.sleeps
    assert sleep.waits == 1 and _near(sleep.started_at, WALL + 30 * MINUTE)
    assert _near(mac.done("sleep")[0], WALL + 30 * MINUTE)


def test_a_fault_never_idle_in_time_is_skipped(short_tmp: Path) -> None:
    mac, trial = _made_up()
    # The sleep waits once, then has 10 minutes left of 20; the drop waits
    # once, unread, and its 5 minutes are gone. Each asks again before it
    # is skipped.
    mac.idle = [0.0, 0.0, None]
    played = _play(short_tmp, mac, trial)
    assert played.sleeps == (SleepPlayed(PLAN.sleeps[0], None, 1, None, None),)
    assert played.drops == (DropPlayed(PLAN.drops[0], None, 1, None, None, None, None),)
    assert mac.done("sleep") == [] and mac.done("let sleep") == []
    assert mac.done("wifi off") == []
    assert not any(s.slept for s in played.samples)


def test_a_sleep_macos_refused_is_read_back_as_none(short_tmp: Path) -> None:
    mac, trial = _made_up()
    mac.sleep_status = 1
    played = _play(short_tmp, mac, trial)
    [sleep] = played.sleeps
    assert (sleep.status, sleep.slept) == (1, None)
    assert len(mac.done("hold awake")) == 1
    assert not any(s.slept for s in played.samples)


def test_a_drop_refused_is_not_waited_out(short_tmp: Path) -> None:
    mac, trial = _made_up()
    mac.off_status = 1
    played = _play(short_tmp, mac, trial)
    [drop] = played.drops
    assert (drop.off_status, drop.off_seen, drop.on_status, drop.on_seen) == (
        1,
        True,
        None,
        None,
    )
    assert mac.done("wifi on") == []


def test_a_drop_whose_command_failed_with_wifi_off_is_waited_out(
    short_tmp: Path,
) -> None:
    mac, trial = _made_up()
    mac.off_status, mac.off_anyway = 1, True
    played = _play(short_tmp, mac, trial)
    [drop] = played.drops
    assert (drop.off_status, drop.off_seen, drop.on_status, drop.on_seen) == (
        1,
        False,
        0,
        True,
    )
    assert _near(mac.done("wifi on")[0], PLAN.drops[0].ends)


def test_wifi_is_turned_on_again_until_it_is_on(short_tmp: Path) -> None:
    mac, trial = _made_up()
    mac.on_fails = 2
    played = _play(short_tmp, mac, trial)
    [drop] = played.drops
    assert (drop.on_status, drop.on_seen) == (0, True)
    assert len(mac.done("wifi on")) == 3


def test_wifi_that_never_comes_back_is_tried_a_set_number_of_times(
    short_tmp: Path,
) -> None:
    mac, trial = _made_up()
    mac.on_fails = WIFI_TRIES + 3
    played = _play(short_tmp, mac, trial)
    [drop] = played.drops
    assert (drop.on_status, drop.on_seen) == (1, False)
    assert len(mac.done("wifi on")) == WIFI_TRIES


def test_a_session_stopped_during_a_drop_turns_wifi_on_again(short_tmp: Path) -> None:
    mac, trial = _made_up()

    async def play() -> None:
        path = short_tmp / "t.sock"
        server = await asyncio.start_unix_server(trial.serve, path)
        soak = _soak(path, mac, trial)
        kept: list[Noted] = []
        task = asyncio.ensure_future(play_soak(soak, PLAN, BARRIER, kept.append))
        try:
            while not mac.done("wifi off"):
                await asyncio.sleep(0.01)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            server.close()

    asyncio.run(play())
    assert mac.wifi is True
    assert mac.did[-1][0] == "wifi on"
    assert mac.done("wifi on")[0] < PLAN.drops[0].ends


def test_a_sample_that_fails_ends_the_soak_at_once(short_tmp: Path) -> None:
    # It fails in the sleep: the sleep ends with the hold taken again, and
    # the drop after it never comes.
    mac, trial = _made_up()
    mac.fails_from = WALL + 25 * MINUTE
    with pytest.raises(ExceptionGroup):
        _play(short_tmp, mac, trial)
    assert mac.done("let sleep") and mac.done("hold awake")
    assert mac.done("hold awake")[-1] > mac.done("let sleep")[-1]
    assert mac.done("wifi off") == []


def test_wifi_is_turned_on_again_when_the_drop_fails_once_it_is_off(
    short_tmp: Path,
) -> None:
    mac, trial = _made_up()
    mac.wifi_unread = 1
    with pytest.raises(ExceptionGroup):
        _play(short_tmp, mac, trial)
    assert mac.done("wifi off") and mac.done("wifi on")
    assert mac.wifi


def test_a_sleep_never_in_the_log_is_read_back_as_none(short_tmp: Path) -> None:
    # The log is read for a while after the wake, then given up on.
    mac, trial = _made_up()
    mac.logs_sleeps = False
    played = _play(short_tmp, mac, trial)
    [sleep] = played.sleeps
    assert (sleep.status, sleep.slept) == (0, None)
