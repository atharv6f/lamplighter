"""The Mac app's long-session sampler: what it reads and how it sums samples up."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.app.launchd import Ran
from scripts.trial.app_samples import (
    PROGRAMS,
    AppSample,
    Session,
    app_pid,
    cpu_seconds_in,
    sample_for,
    summary_line,
    take_app_sample,
    threads_in,
)

PID = 5151
FIELD = "total footprint"
START = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
# Made-up answers in the shapes the Mac gives.
LISTED = f"""    1 /sbin/launchd
  700 /Applications/Made Up.app/Contents/MacOS/Made Up
 {PID} /made/up/build/Lamplighter Trial.app/Contents/MacOS/Lamplighter Trial
 5300 /made/up/build/Lamplighter.app/Contents/MacOS/Lamplighter Helper
 5252 /made/up/build/Lamplighter.app/Contents/MacOS/Lamplighter
"""
THREADS = f"""USER   PID   TT  %CPU STAT PRI     STIME     UTIME COMMAND
made  {PID}   ??   0.0 S    31T   0:00.10   0:00.20 /made/up/Lamplighter Trial
      {PID}         0.0 S    31T   0:00.00   0:00.00
      {PID}         0.0 S    31T   0:00.01   0:00.00
"""
LSOF = f"""COMMAND     PID  USER   FD   TYPE DEVICE SIZE/OFF NODE NAME
Lamplight  {PID} made   cwd    DIR   1,16      640    2 /
Lamplight  {PID} made   txt    REG   1,16    51744    3 /made/up/Lamplighter Trial
"""


class MadeUpMac:
    """Answers each command a sample runs, with the app's numbers the test sets."""

    def __init__(self) -> None:
        self.listed = LISTED
        self.footprint = 80_000_000
        self.cpu = "0:12.50"

    def run(self, line: Sequence[str], _seconds: float) -> Ran:
        answers: dict[tuple[str, ...], str] = {
            ("ps", "-ax", "-o", "pid=,comm="): self.listed,
            ("ps", "-o", "rss=", "-p", str(PID)): "  90000\n",
            ("ps", "-o", "time=", "-p", str(PID)): f"{self.cpu}\n",
            ("ps", "-M", "-p", str(PID)): THREADS,
            ("lsof", "-w", "-n", "-P", "-p", str(PID)): LSOF,
        }
        if line[0] == "footprint":
            Path(line[-1]).write_text(json.dumps({FIELD: self.footprint}))
            return Ran(0, "")
        return Ran(0, answers[tuple(line)])


def test_the_app_is_found_by_its_programs_path_alone() -> None:
    mac = MadeUpMac()

    assert app_pid(mac.run, PROGRAMS["trial"]) == PID
    assert app_pid(mac.run, PROGRAMS["own"]) == 5252
    mac.listed = "    1 /sbin/launchd\n"
    assert app_pid(mac.run, PROGRAMS["trial"]) is None


@pytest.mark.parametrize(
    ("answer", "seconds"),
    [
        ("0:12.50\n", 12.5),
        ("61:02.00", 3662.0),
        ("1:01:01.00", 3661.0),
        ("", None),
        ("x", None),
    ],
)
def test_processor_time_is_read_in_minutes_and_hours(
    answer: str, seconds: float | None
) -> None:
    assert cpu_seconds_in(answer) == seconds


def test_threads_are_the_lines_under_the_column_names() -> None:
    assert threads_in(THREADS) == 3
    assert threads_in("USER PID TT\n") is None


def test_a_sample_holds_the_apps_numbers_or_none_when_it_is_not_running() -> None:
    mac = MadeUpMac()

    sample = take_app_sample(mac.run, PROGRAMS["trial"], FIELD, START)
    assert sample == AppSample(START, PID, 80_000_000, 90000, 12.5, 2, 3)

    mac.listed = ""
    gone = take_app_sample(mac.run, PROGRAMS["trial"], FIELD, START)
    assert gone == AppSample(START, None, None, None, None, None, None)
    with pytest.raises(ValueError, match="UTC"):
        take_app_sample(mac.run, PROGRAMS["trial"], FIELD, START.replace(tzinfo=None))


def sample(minutes: int, pid: int | None, footprint: int, cpu: float) -> AppSample:
    """Give a sample `minutes` after the start, with 10 open files and 20 threads."""
    at = START + timedelta(minutes=minutes)
    if pid is None:
        return AppSample(at, None, None, None, None, None, None)
    return AppSample(at, pid, footprint, 1000, cpu, 10, 20)


def test_growth_is_counted_after_the_first_hour_of_the_last_process() -> None:
    samples = [
        sample(0, 1, 50, 0.0),
        # The first hour fills the caches; this growth is not counted.
        sample(30, 1, 400, 30.0),
        sample(60, 1, 500, 60.0),
        sample(120, 1, 530, 120.0),
        sample(130, None, 0, 0.0),
        # A restart begins again: its first hour is not counted either.
        sample(140, 2, 60, 0.0),
        sample(200, 2, 300, 36.0),
        sample(260, 2, 330, 72.0),
    ]

    summary = summary_line(samples)

    assert summary["samples"] == 8
    assert summary["missing"] == 1
    assert summary["restarts"] == 1
    assert summary["hours"] == 2.0
    assert summary["footprint_growth_after_first_hour"] == 30
    assert summary["footprint_most"] == 330
    assert summary["open_files_last"] == 10
    assert summary["threads_most"] == 20
    # 72 seconds of processor time over two hours.
    assert summary["cpu_percent_average"] == 1.0


def test_a_session_with_no_app_sums_up_to_nothing() -> None:
    summary = summary_line([sample(0, None, 0, 0.0)])

    assert summary["missing"] == 1
    assert summary["footprint_growth_after_first_hour"] is None
    assert summary["cpu_percent_average"] is None


def test_sampling_writes_a_line_each_time_until_the_end(tmp_path: Path) -> None:
    mac = MadeUpMac()
    clock = [START]
    waits: list[float] = []

    def wait(seconds: float) -> None:
        waits.append(seconds)
        clock[0] += timedelta(seconds=seconds)
        mac.footprint += 1000

    session = Session(mac.run, lambda: clock[0], wait)
    out = tmp_path / "samples.jsonl"
    until = START + timedelta(minutes=30)

    samples = sample_for(session, PROGRAMS["trial"], FIELD, until, 600.0, out)

    assert waits == [600.0, 600.0, 600.0]
    lines = [json.loads(line) for line in out.read_text().splitlines()]
    assert [line["footprint"] for line in lines] == [
        80_000_000,
        80_001_000,
        80_002_000,
        80_003_000,
    ]
    assert lines[-1]["at"] == "2026-12-20T08:30:00+00:00"
    assert len(samples) == 4


def test_ctrl_c_ends_sampling_with_the_samples_taken(tmp_path: Path) -> None:
    mac = MadeUpMac()

    def stopped(_seconds: float) -> None:
        raise KeyboardInterrupt

    session = Session(mac.run, lambda: START, stopped)
    out = tmp_path / "samples.jsonl"
    samples = sample_for(
        session, PROGRAMS["trial"], FIELD, START + timedelta(hours=1), 600.0, out
    )

    assert len(samples) == 1
    assert len(out.read_text().splitlines()) == 1
