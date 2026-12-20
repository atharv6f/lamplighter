"""Sample the Mac app every few minutes for a long session, then sum the samples up.

Run on the Mac, it finds the app's process by its program's path and, at each
sample, reads its memory, processor time, open files and threads through
`ps`, `lsof` and `footprint`. It only reads: it never signals or changes the
app. Each sample is one line of numbers in the file given, and the summary
is the last line, so a long session is judged from that file alone.

    python -m scripts.trial.app_samples own samples.jsonl \\
        --footprint-field "total footprint" --hours 24

Ctrl-C ends the session early, and the summary is still written.
"""

import argparse
import json
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lamplighter.ports import JsonObject
from scripts.trial.macos import Run, open_files_in, rss_in, run_command
from scripts.trial.soak_samples import footprint_of

# The program inside each app, as `ps` shows its path.
PROGRAMS = {
    "own": "/Lamplighter.app/Contents/MacOS/Lamplighter",
    "trial": "/Lamplighter Trial.app/Contents/MacOS/Lamplighter Trial",
}
# Memory taken in the first hour is the app filling its caches; growth is
# counted from the first sample after it.
SETTLED = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class AppSample:
    """One sample, in UTC; its numbers are None when the app is not running."""

    at: datetime
    pid: int | None
    footprint: int | None
    rss_kib: int | None
    cpu_seconds: float | None
    open_files: int | None
    threads: int | None


def app_pid(run: Run, program: str) -> int | None:
    """Give the id of the running process whose program's path ends with `program`."""
    listed = run(["ps", "-ax", "-o", "pid=,comm="], 10.0).output
    for line in listed.splitlines():
        pid, _, path = line.strip().partition(" ")
        if path.strip().endswith(program) and pid.isdigit():
            return int(pid)
    return None


def cpu_seconds_in(answer: str) -> float | None:
    """Read `ps -o time= -p <pid>`: the processor time used, as `[[h:]m:]s.ss`."""
    text = answer.strip()
    if not text:
        return None
    seconds = 0.0
    try:
        for part in text.split(":"):
            seconds = seconds * 60 + float(part)
    except ValueError:
        return None
    return seconds


def threads_in(answer: str) -> int | None:
    """Read `ps -M -p <pid>`: one line per thread under the column names."""
    lines = [line for line in answer.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    return len(lines) - 1


def take_app_sample(run: Run, program: str, field: str, at: datetime) -> AppSample:
    """Read one sample of the app at `at`, which is in UTC.

    `field` names the field of footprint's file that holds the physical
    footprint in bytes. Raises ValueError for an `at` in another zone or none.
    """
    if at.utcoffset() != timedelta(0):
        raise ValueError(f"a sample's time is in UTC, not {at}")
    pid = app_pid(run, program)
    if pid is None:
        return AppSample(at, None, None, None, None, None, None)
    process = str(pid)
    rss = rss_in(run(["ps", "-o", "rss=", "-p", process], 10.0).output)
    cpu = cpu_seconds_in(run(["ps", "-o", "time=", "-p", process], 10.0).output)
    threads = threads_in(run(["ps", "-M", "-p", process], 10.0).output)
    # -n and -P keep lsof from looking up names, -w from warning of a volume
    # it cannot read.
    listed = run(["lsof", "-w", "-n", "-P", "-p", process], 30.0).output
    footprint = footprint_of(run, pid, field)
    return AppSample(at, pid, footprint, rss, cpu, open_files_in(listed, pid), threads)


def app_sample_line(sample: AppSample) -> JsonObject:
    """Give the sample's line of the file: numbers and times only."""
    return {
        "kind": "sample",
        "at": sample.at.isoformat(),
        "pid": sample.pid,
        "footprint": sample.footprint,
        "rss_kib": sample.rss_kib,
        "cpu_seconds": sample.cpu_seconds,
        "open_files": sample.open_files,
        "threads": sample.threads,
    }


def summary_line(samples: Sequence[AppSample]) -> JsonObject:
    """Sum the samples up: growth after the first hour, the most seen, processor use.

    Growth and processor use are taken over the one process seen last, so a
    restart of the app does not count as growth; `restarts` says how often
    the process changed and `missing` how many samples found no app.
    """
    running = [s for s in samples if s.pid is not None]
    last = [s for s in running if s.pid == running[-1].pid] if running else []
    settled = [s for s in last if s.at - last[0].at >= SETTLED]
    return {
        "kind": "summary",
        "samples": len(samples),
        "missing": len(samples) - len(running),
        "restarts": sum(
            1 for a, b in zip(running, running[1:], strict=False) if a.pid != b.pid
        ),
        "hours": _hours(last),
        "footprint_growth_after_first_hour": _growth([s.footprint for s in settled]),
        "footprint_most": _most([s.footprint for s in last]),
        "open_files_first": last[0].open_files if last else None,
        "open_files_last": last[-1].open_files if last else None,
        "open_files_most": _most([s.open_files for s in last]),
        "threads_first": last[0].threads if last else None,
        "threads_last": last[-1].threads if last else None,
        "threads_most": _most([s.threads for s in last]),
        "cpu_percent_average": _cpu_percent(last),
    }


def _hours(samples: Sequence[AppSample]) -> float | None:
    if not samples:
        return None
    return round((samples[-1].at - samples[0].at).total_seconds() / 3600, 2)


def _growth(values: Sequence[int | None]) -> int | None:
    known = [v for v in values if v is not None]
    return known[-1] - known[0] if known else None


def _most(values: Sequence[int | None]) -> int | None:
    known = [v for v in values if v is not None]
    return max(known) if known else None


def _cpu_percent(samples: Sequence[AppSample]) -> float | None:
    """Give the processor time used between the first and last sample, per wall time."""
    timed = [s for s in samples if s.cpu_seconds is not None]
    if len(timed) < 2:
        return None
    first, last = timed[0], timed[-1]
    wall = (last.at - first.at).total_seconds()
    if wall <= 0 or first.cpu_seconds is None or last.cpu_seconds is None:
        return None
    return round(100 * (last.cpu_seconds - first.cpu_seconds) / wall, 2)


@dataclass(frozen=True, slots=True)
class Session:
    """What a sampling session runs on: the Mac's commands, a clock and a wait."""

    run: Run
    now: Callable[[], datetime]
    wait: Callable[[float], None]


def sample_for(
    session: Session, program: str, field: str, until: datetime, every: float, out: Path
) -> list[AppSample]:
    """Sample the app every `every` seconds until `until`, adding each line to `out`.

    Ctrl-C ends the sampling early; the samples taken so far are given back.
    """
    samples: list[AppSample] = []
    try:
        while True:
            sample = take_app_sample(session.run, program, field, session.now())
            samples.append(sample)
            _add_line(out, app_sample_line(sample))
            if sample.at + timedelta(seconds=every) > until:
                return samples
            session.wait(every)
    except KeyboardInterrupt:
        return samples


def _add_line(out: Path, line: JsonObject) -> None:
    with out.open("a") as file:
        file.write(json.dumps(line) + "\n")


def main(arguments: Sequence[str]) -> int:
    """Sample the app named for the hours given, then write the summary."""
    parser = argparse.ArgumentParser(prog="python -m scripts.trial.app_samples")
    parser.add_argument("app", choices=sorted(PROGRAMS))
    parser.add_argument("out", type=Path)
    # The field of footprint's file that holds the physical footprint, as
    # the trial's `check` session lists its fields.
    parser.add_argument("--footprint-field", required=True)
    parser.add_argument("--hours", type=float, default=24.0)
    parser.add_argument(
        "--every", type=float, default=600.0, help="seconds between samples"
    )
    args = parser.parse_args(arguments)
    session = Session(run_command, lambda: datetime.now(UTC), time.sleep)
    until = session.now() + timedelta(hours=args.hours)
    samples = sample_for(
        session, PROGRAMS[args.app], args.footprint_field, until, args.every, args.out
    )
    summary = summary_line(samples)
    _add_line(args.out, summary)
    print(json.dumps(summary))
    return 0 if samples else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
