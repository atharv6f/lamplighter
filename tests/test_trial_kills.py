"""The `kills` session's plan and play, on a made-up trial behind a real socket.

The made-up trial acks and answers each line, saves each line's run as
ended in a made-up store, and stands in for launchd: a kill or a kickstart
gives a new pid, one more run, and a new line in the file of starts. Time
runs 500 times faster than the session's seconds.
"""

import asyncio
import dataclasses
import json
import plistlib
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.app.launchd import plist_path, unit
from lamplighter.app.socket_client import NO_STATUS, read_frame, write_frame
from lamplighter.ports import Event, event_id_for, inbound_event_id
from lamplighter.ports.jobs_file import JobsFile, read_jobs_file
from scripts.trial.kills_plan import (
    JOBS_FILE,
    KICKSTARTS_AT_S,
    KILL_WINDOW_S,
    KILLS_AT_S,
    MOVED_S,
    draw_kills,
)
from scripts.trial.macos import runs_in
from scripts.trial.report import open_report
from scripts.trial.restarts import Restart, restart_wrong
from scripts.trial.sessions.kills import START_S, Played, Trial, play_kills
from scripts.trial.sessions.kills_on_mac import (
    barrier_of,
    is_quiet,
    is_working,
    kills_wrong,
    last_start,
    put_jobs,
    restart_writer,
    write_checked,
    write_played,
    your_instance_in_the_way,
)
from scripts.trial.socket_client import Line, Talk
from tests.invariants import OutboxRow, Saved
from tests.service_table.scripted_terminal import Frame, at_socket
from tests.test_invariants import clean
from tests.test_job_runs import LIMITS

SESSION = "sess-kills"
STAMP = "20261205T000000Z"
AT = "2026-11-26T07:35:12.345Z"
REPLY = "A made-up answer to the line."
WALL = datetime(2026, 12, 5, 1, 0, 0, tzinfo=UTC)


class ScaledClock:
    """A clock whose seconds pass 500 times faster than real ones, for tasks at once.

    A fake clock that moves only when slept on would add up the sleeps of
    the chat and the faults, which wait side by side.
    """

    SCALE = 500.0

    def __init__(self) -> None:
        self._began = time.monotonic()

    @property
    def seconds(self) -> float:
        return (time.monotonic() - self._began) * self.SCALE

    def monotonic(self) -> float:
        return self.seconds

    def now(self) -> datetime:
        return WALL + timedelta(seconds=self.seconds)

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds / self.SCALE)

    async def sleep_until(self, when: datetime) -> None:
        await self.sleep((when - self.now()).total_seconds())


class MadeUpTrial:
    """The trial's service on a socket, its store, and launchd.

    `opens_after` is how many asks of the status say no run is open before
    one says it is. `restarts_after_kill` is False for a launchd that never
    starts the service again, `writes_starts` False for a service that
    never writes its start, and `reaches` False for a process gone before
    its kill. `sent_at` holds when each line first came, in the clock's
    seconds, `written` each restart the session gave as it ended, and
    `written_before` how many it had given as each kill or kickstart came.
    Each line is answered with `REPLY`.
    """

    def __init__(self, clock: ScaledClock) -> None:
        self.clock = clock
        self.pid = 100
        self.runs = 1
        self.starts: list[tuple[datetime, int]] = [(clock.now(), self.pid)]
        self.lines: list[str] = []
        self.asks = 0
        self.opens_after = 0
        self.restarts_after_kill = True
        self.writes_starts = True
        self.sent_at: list[float] = []
        self.quiet = True
        self.killed: list[tuple[float, int]] = []
        self.reaches = True
        self.written: list[Restart] = []
        self.written_before: list[int] = []

    def read(self) -> Saved:
        events: list[Event] = []
        for native_id in self.lines:
            cause = inbound_event_id("terminal", native_id)
            for kind in ("run_started", "run_end"):
                events.append(_event(len(events) + 1, kind, cause))
        return Saved(events={SESSION: tuple(events)})

    def printed(self) -> str:
        return f"state = running\n\tpid = {self.pid}\n\truns = {self.runs}\n"

    async def run_open(self) -> bool:
        self.asks += 1
        return self.asks > self.opens_after

    def kill(self, pid: int) -> bool:
        assert pid == self.pid
        self.written_before.append(len(self.written))
        self.killed.append((self.clock.seconds, pid))
        if self.reaches and self.restarts_after_kill:
            self._start()
        return self.reaches

    def kickstart(self, pid: int) -> bool:
        assert pid == self.pid
        self.written_before.append(len(self.written))
        self._start()
        return True

    def _start(self) -> None:
        self.pid += 1
        self.runs += 1
        if self.writes_starts:
            self.starts.append((self.clock.now() + timedelta(seconds=2), self.pid))

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        await read_frame(reader)
        await write_frame(writer, {"type": "attached", "session": SESSION, "lines": []})
        line = await read_frame(reader)
        assert line is not None
        native_id = str(line["id"])
        await write_frame(writer, {"type": "ack", "id": native_id})
        if native_id not in self.lines:
            self.lines.append(native_id)
            self.sent_at.append(self.clock.seconds)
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


def _event(seq: int, kind: str, cause: str) -> Event:
    return Event(
        session_id=SESSION,
        seq=seq,
        pos=seq,
        event_id=event_id_for(SESSION, seq),
        type=kind,
        v=1,
        payload={},
        at=AT,
        run_id=f"run-{(seq + 1) // 2}",
        step=None,
        duration_ms=None,
        cause=cause,
    )


def _play(folder: Path, made_up: MadeUpTrial, seed: int = 7) -> Played:
    plan = draw_kills(seed, STAMP)

    async def play() -> Played:
        path = folder / "t.sock"
        server = await asyncio.start_unix_server(made_up.serve, path)
        trial = Trial(
            clock=made_up.clock,
            connect=at_socket(path),
            read=made_up.read,
            printed=made_up.printed,
            last_start=lambda: made_up.starts[-1],
            run_open=made_up.run_open,
            kill=made_up.kill,
            kickstart=made_up.kickstart,
            quiet=lambda: made_up.quiet,
        )
        try:
            return await asyncio.wait_for(
                play_kills(
                    trial, plan, barrier_of(plan, STAMP), made_up.written.append
                ),
                60.0,
            )
        finally:
            server.close()

    return asyncio.run(play())


def test_a_seed_draws_the_same_plan_every_time() -> None:
    assert draw_kills(3, STAMP) == draw_kills(3, STAMP)
    three, four = draw_kills(3, STAMP), draw_kills(4, STAMP)
    assert three.kill_windows != four.kill_windows
    assert [line.text for line in three.lines] != [line.text for line in four.lines]


def test_each_kill_s_window_is_two_minutes_from_a_moved_start() -> None:
    starts: set[float] = set()
    for seed in range(50):
        windows = draw_kills(seed, STAMP).kill_windows
        for at, (start, end) in zip(KILLS_AT_S, windows, strict=True):
            assert at <= start <= at + MOVED_S
            assert end - start == 120.0
            starts.add(start)
    assert len(starts) == 200


def test_each_kill_s_window_holds_a_line_s_start() -> None:
    for seed in range(50):
        plan = draw_kills(seed, STAMP)
        for start, end in plan.kill_windows:
            assert any(start <= line.at_s <= end for line in plan.lines)


def test_kills_are_more_than_ten_minutes_apart_and_kickstarts_fifteen() -> None:
    # The service empties its file of starts once it has been up 10
    # minutes, so no two kills count together towards safe mode.
    for seed in range(50):
        windows = draw_kills(seed, STAMP).kill_windows
        for (_, end), (start, _) in zip(windows, windows[1:], strict=False):
            assert start - end >= 11 * 60
    last_end = KILLS_AT_S[-1] + MOVED_S + KILL_WINDOW_S
    assert KICKSTARTS_AT_S[0] - last_end >= 15 * 60
    assert KICKSTARTS_AT_S[1] - KICKSTARTS_AT_S[0] >= 15 * 60


def test_a_line_every_three_minutes_each_with_its_own_id() -> None:
    lines = draw_kills(1, STAMP).lines
    assert [line.at_s for line in lines] == [n * 180.0 for n in range(33)]
    ids = [line.native_id for line in lines]
    assert len(set(ids)) == len(ids)
    assert all(STAMP in native_id for native_id in ids)


def test_the_jobs_file_is_one_the_service_reads() -> None:
    read = read_jobs_file(JOBS_FILE.encode(), LIMITS)
    assert isinstance(read, JobsFile)
    assert [(job.id, job.every_minutes, job.channel) for job in read.jobs] == [
        ("kills-line", 5, "telegram")
    ]


def test_a_whole_session_on_a_trial_that_restarts_breaks_no_rule(
    short_tmp: Path,
) -> None:
    made_up = MadeUpTrial(ScaledClock())
    played = _play(short_tmp, made_up)
    assert [r.kind for r in played.restarts] == ["kill"] * 4 + ["kickstart"] * 2
    assert all(r.run_open is True for r in played.restarts[:4])
    assert (played.lines_ended, played.lines) == (33, 33)
    assert played.quiet and played.barrier_ended
    assert len(played.talk.taken) == 34
    assert kills_wrong(played, made_up.starts[0][0]) == []
    assert made_up.written == list(played.restarts)
    # Each restart was given before the next began.
    assert made_up.written_before == [0, 1, 2, 3, 4, 5]


def test_each_kill_lands_in_its_window_once_a_run_is_open(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    made_up.opens_after = 1_000_000
    played = _play(short_tmp, made_up, seed=7)
    windows = draw_kills(7, STAMP).kill_windows
    assert [r.run_open for r in played.restarts[:4]] == [False] * 4
    for (killed_at, _), (_, end) in zip(made_up.killed, windows, strict=True):
        # No run opened, so each kill waited out its window.
        assert end <= killed_at <= end + 20.0
    wrong = kills_wrong(played, made_up.starts[0][0])
    assert [w for w in wrong if w.endswith("landed with no run open")] == [
        f"the kill at {r.at:%H:%M:%S} landed with no run open"
        for r in played.restarts[:4]
    ]


def test_a_kill_waits_in_its_window_for_a_run_to_open(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    # The status says no run is open for the window's first 40 asks, one
    # a second.
    made_up.opens_after = 40
    played = _play(short_tmp, made_up, seed=7)
    start, end = draw_kills(7, STAMP).kill_windows[0]
    killed_at = made_up.killed[0][0]
    assert played.restarts[0].run_open is True
    assert start + 35.0 <= killed_at < end


def test_a_kill_that_finds_the_process_gone_is_named(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    made_up.reaches = False
    played = _play(short_tmp, made_up)
    first = played.restarts[0]
    assert (first.old_pid, first.new_pid) == (None, None)
    wrong = kills_wrong(played, made_up.starts[0][0])
    assert f"no running process took the kill at {first.at:%H:%M:%S}" in wrong


def test_a_kill_with_no_new_process_is_named(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    made_up.restarts_after_kill = False
    played = _play(short_tmp, made_up)
    first = played.restarts[0]
    assert first.new_pid is None
    wrong = kills_wrong(played, made_up.starts[0][0])
    assert f"no new process followed the kill at {first.at:%H:%M:%S}" in wrong


def test_a_trial_never_quiet_is_named(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    made_up.quiet = False
    played = _play(short_tmp, made_up)
    assert not played.quiet
    assert "the trial was never quiet before the barrier" in kills_wrong(
        played, made_up.starts[0][0]
    )


START = datetime(2026, 12, 5, 1, 0, 0)
# The first line of a status, as the service writes it.
UP_LINE = "Up since 2026-12-05 01:00 (2 min)."


def _restart(
    started_after_s: float | None = 3.0,
    runs_after: int = 2,
    old_pid: int | None = 100,
    new_pid: int | None = 101,
    kind: str = "kill",
) -> Restart:
    started = (
        None if started_after_s is None else START + timedelta(seconds=started_after_s)
    )
    run_open = True if kind == "kill" else None
    return Restart(kind, START, run_open, old_pid, new_pid, 1, runs_after, started)


def test_a_start_soon_after_its_kill_breaks_no_rule() -> None:
    assert restart_wrong(_restart(), START - timedelta(minutes=15)) == []


def test_a_start_more_than_thirty_seconds_after_its_kill_is_named() -> None:
    late = _restart(started_after_s=31.0)
    assert restart_wrong(late, None) == [
        "the start after the kill at 01:00:00 came more than 30 seconds later"
    ]


def test_a_kickstart_s_start_may_come_after_its_polite_stop() -> None:
    assert restart_wrong(_restart(55.0, kind="kickstart"), None) == []
    assert restart_wrong(_restart(61.0, kind="kickstart"), None) == [
        "the start after the kickstart at 01:00:00 came more than 60 seconds later"
    ]


def test_a_start_within_ten_seconds_of_the_one_before_is_named() -> None:
    assert restart_wrong(_restart(), START - timedelta(seconds=6)) == [
        "the start after the kill at 01:00:00 came within 10 seconds of the one before"
    ]


def test_runs_that_did_not_go_up_by_one_are_named() -> None:
    assert restart_wrong(_restart(runs_after=3), None) == [
        "launchd's runs went from 1 to 3 over the kill at 01:00:00"
    ]


def test_a_start_not_in_the_file_of_starts_is_named() -> None:
    assert restart_wrong(_restart(started_after_s=None), None) == [
        "the start after the kill at 01:00:00 is not the last line of starts"
    ]


def test_a_kill_with_nothing_running_is_named() -> None:
    assert restart_wrong(_restart(old_pid=None, new_pid=None), None) == [
        "no running process took the kill at 01:00:00"
    ]


def test_the_wait_for_a_start_is_a_minute() -> None:
    assert START_S == 60.0


def test_the_barrier_has_an_id_of_its_own() -> None:
    plan = draw_kills(2, STAMP)
    barrier = barrier_of(plan, STAMP)
    assert barrier == Line(f"kills-{STAMP}-barrier", barrier.text)
    assert barrier.native_id not in {line.native_id for line in plan.lines}


def test_a_status_with_a_working_line_shows_a_run_open() -> None:
    assert is_working(f"{UP_LINE}\nWorking: kills-line, step 2, for 1 min.")
    assert not is_working(f"{UP_LINE}\nNothing is running.")
    assert not is_working(None)


def test_quiet_needs_no_row_left_to_send(short_tmp: Path) -> None:
    saved, _ = clean()
    question, reply = saved.outbox
    assert is_quiet(saved)
    waiting = dataclasses.replace(
        saved, outbox=(question, OutboxRow(reply.out, "sending"))
    )
    assert not is_quiet(waiting)


def test_the_last_start_is_the_last_line_that_reads(short_tmp: Path) -> None:
    (short_tmp / "starts").write_bytes(
        b"2026-12-05T00:50:00.000Z 100\n2026-12-05T00:59:00.000Z 101\nnot a start\n"
    )
    assert last_start(short_tmp, WALL) == (WALL - timedelta(minutes=1), 101)
    assert last_start(short_tmp / "none", WALL) is None


def test_lines_that_never_ended_and_a_barrier_that_never_did_are_named() -> None:
    played = Played((), 30, 33, True, False, Talk())
    assert kills_wrong(played, None) == [
        "3 lines never ended",
        "the barrier never ended",
    ]


def test_the_report_holds_no_line_s_text_or_reply(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    played = _play(short_tmp, made_up)
    report = open_report(short_tmp / "store", "kills", WALL)
    written = restart_writer(report, made_up.starts[0][0])
    for restart in played.restarts:
        written(restart)
    write_played(report, played)
    write_checked(report, made_up.read(), played)
    report.close()
    written = report.path.read_text()
    plan = draw_kills(7, STAMP)
    assert all(line.text not in written for line in plan.lines)
    assert REPLY not in written
    assert written.count('"restart": ') == 6


def _your_instance(
    home: Path, clone: Path, status: str | None, answers: bool = True
) -> str | None:
    # Your instance's settings name a store whose socket answers `status`,
    # or takes the ask and never answers.
    store = home / "store"
    store.mkdir()
    clone.mkdir(exist_ok=True)
    (clone / "lamplighter.toml").write_text(f'[store]\ndir = "{store}"\n')

    async def answer(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        await read_frame(reader)
        if answers:
            await write_frame(writer, {"type": "status", "text": status})
        else:
            await reader.read()
        writer.close()

    async def ask() -> str | None:
        server = await asyncio.start_unix_server(answer, store / "service.sock")
        try:
            return await your_instance_in_the_way(home, home / "trial", 65_536)
        finally:
            server.close()

    return asyncio.run(ask())


def _installed_from(home: Path, clone: Path) -> None:
    # Your installed service's plist names the clone it starts in.
    plist = plist_path(home, unit("main", "service"))
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"WorkingDirectory": str(clone)}))


def test_your_instance_with_a_run_open_is_in_the_way(short_tmp: Path) -> None:
    working = f"{UP_LINE}\nWorking: the chat, step 1, for 0 min."
    assert _your_instance(short_tmp, short_tmp / "trial", working) == (
        "Your own instance has a run open. Try again once it has ended."
    )


def test_your_instance_with_nothing_running_is_not_in_the_way(short_tmp: Path) -> None:
    idle = f"{UP_LINE}\nNothing is running."
    assert _your_instance(short_tmp, short_tmp / "trial", idle) is None


def test_your_settings_are_read_in_the_clone_your_service_runs(
    short_tmp: Path,
) -> None:
    # The trial's clone has no settings of yours: your service runs another.
    yours = short_tmp / "service-clone"
    _installed_from(short_tmp, yours)
    working = f"{UP_LINE}\nWorking: the chat, step 1, for 0 min."
    assert _your_instance(short_tmp, yours, working) is not None


def test_your_instance_that_gives_no_status_is_in_the_way(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("lamplighter.app.socket_client.STATUS_S", 0.05)
    found = _your_instance(short_tmp, short_tmp / "trial", None, answers=False)
    assert found == f"Your own instance: {NO_STATUS}"


def test_settings_of_yours_that_cannot_be_read_are_in_the_way(
    short_tmp: Path,
) -> None:
    (short_tmp / "lamplighter.toml").write_text("[store\n")
    found = asyncio.run(your_instance_in_the_way(short_tmp, short_tmp, 65_536))
    assert found is not None and "could not be read" in found


def test_a_plist_of_yours_that_cannot_be_read_is_in_the_way(short_tmp: Path) -> None:
    _installed_from(short_tmp, short_tmp)
    plist_path(short_tmp, unit("main", "service")).write_text("not a plist")
    found = asyncio.run(your_instance_in_the_way(short_tmp, short_tmp, 65_536))
    assert found is not None and "could not be read" in found


def test_no_settings_of_yours_is_no_run_open(short_tmp: Path) -> None:
    assert asyncio.run(your_instance_in_the_way(short_tmp, short_tmp, 65_536)) is None


def test_the_jobs_file_is_written_for_you_alone(short_tmp: Path) -> None:
    put_jobs(short_tmp / "store")
    path = short_tmp / "store" / "jobs.toml"
    assert path.read_text() == JOBS_FILE
    assert path.stat().st_mode & 0o777 == 0o600
    assert (short_tmp / "store").stat().st_mode & 0o777 == 0o700


def test_launchd_s_runs_are_read_from_its_own_line() -> None:
    printed = "gui/501/local.lamplighter.trial = {\n\tstate = running\n\truns = 12\n"
    assert runs_in(printed + "\tpid = 300\n") == 12
    assert runs_in("\tlast runs = 4 ago\n") is None


def test_a_new_process_that_never_writes_its_start_is_named(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    made_up.writes_starts = False
    played = _play(short_tmp, made_up)
    assert all(restart.started_at is None for restart in played.restarts)
    wrong = kills_wrong(played, made_up.starts[0][0])
    assert wrong[0].endswith("is not the last line of starts")


def test_each_line_is_sent_at_its_time(short_tmp: Path) -> None:
    made_up = MadeUpTrial(ScaledClock())
    _play(short_tmp, made_up)
    gaps = [b - a for a, b in zip(made_up.sent_at, made_up.sent_at[1:], strict=False)]
    # The barrier, last, comes once the trial is quiet, not at a line's time.
    assert all(160.0 <= gap <= 200.0 for gap in gaps[:-1])


def test_each_start_is_judged_against_the_start_before_it() -> None:
    first = _restart()
    second = Restart(
        "kill",
        START + timedelta(seconds=5),
        True,
        101,
        102,
        2,
        3,
        START + timedelta(seconds=8),
    )
    played = Played((first, second), 33, 33, True, True, Talk())
    assert kills_wrong(played, START - timedelta(minutes=15)) == [
        "the start after the kill at 01:00:05 came within 10 seconds of the one before"
    ]


def test_each_restart_s_gaps_are_written_from_the_start_before(
    short_tmp: Path,
) -> None:
    report = open_report(short_tmp / "store", "kills", WALL)
    written = restart_writer(report, START - timedelta(minutes=15))
    written(_restart())
    later = dataclasses.replace(
        _restart(), at=START + timedelta(minutes=15), started_at=None
    )
    written(later)
    written(dataclasses.replace(later, started_at=later.at + timedelta(seconds=4)))
    report.close()
    lines = [json.loads(line) for line in report.path.read_text().splitlines()]
    gaps = [(line["after_kill_s"], line["after_last_start_s"]) for line in lines]
    # A restart with no start read leaves the start before it as the last.
    assert gaps == [(3.0, 903.0), (None, None), (4.0, 901.0)]
