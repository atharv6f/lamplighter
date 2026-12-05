"""A sample the soak takes every 10 minutes: the trial's process and its store's sizes.

Each sample is one line of the soak's report, so the rules on memory, open
files and the store's growth are judged from the report alone.
"""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import cast

from lamplighter.ports import JsonObject
from scripts.trial.macos import Run, footprint_file, open_files_in, rss_in

DATABASE = "state.db"
# SQLite's write-ahead log, beside the database.
WAL = "state.db-wal"
BLOBS = "blobs"


@dataclass(frozen=True, slots=True)
class Sizes:
    """The bytes of the store's database, its WAL file, its blobs and the log folder.

    The database is None when it is not there, which a running service's
    store never is. A WAL file or a folder not there is 0 bytes, as SQLite
    removes the WAL when its last connection closes.
    """

    database: int | None
    wal: int
    blobs: int
    logs: int


@dataclass(frozen=True, slots=True)
class Sample:
    """One sample, in UTC. A process's numbers are None when it could not be read."""

    at: datetime
    pid: int | None
    footprint: int | None
    rss_kib: int | None
    open_files: int | None
    sizes: Sizes
    slept: bool


@dataclass(frozen=True, slots=True)
class Sampled:
    """Where a sample is read from: the Mac's commands, the store and the log folder.

    `footprint_field` names the field of footprint's file that holds the
    process's physical footprint in bytes.
    """

    run: Run
    store: Path
    logs: Path
    footprint_field: str


def take_sample(where: Sampled, pid: int | None, at: datetime, slept: bool) -> Sample:
    """Read one sample of the process `pid` at `at`, which is in UTC.

    `slept` says whether the session put the Mac to sleep since the sample
    before: `pmset sleepnow` ended with 0. Raises
    ValueError for an `at` in another zone or none.
    """
    if at.utcoffset() != timedelta(0):
        raise ValueError(f"a sample's time is in UTC, not {at}")
    sizes = sizes_of(where.store, where.logs)
    if pid is None:
        return Sample(at, None, None, None, None, sizes, slept)
    process = str(pid)
    rss = rss_in(where.run(["ps", "-o", "rss=", "-p", process], 10.0).output)
    # -n and -P keep it from looking up names, which would wait while Wi-Fi
    # is off, and -w from warning of a volume it cannot read.
    listed = where.run(["lsof", "-w", "-n", "-P", "-p", process], 30.0).output
    footprint = footprint_of(where.run, pid, where.footprint_field)
    return Sample(at, pid, footprint, rss, open_files_in(listed, pid), sizes, slept)


def footprint_of(run: Run, pid: int, field: str) -> int | None:
    """Give the process's physical footprint in bytes, or None if it cannot be read."""
    text = footprint_file(run, pid)
    if text is None:
        return None
    try:
        written: object = json.loads(text)
    except ValueError:
        return None
    return footprint_in(written, field)


def footprint_in(written: object, field: str) -> int | None:
    """Give the whole number under `field` of footprint's file, if it holds one."""
    if not isinstance(written, dict):
        return None
    value = cast(dict[str, object], written).get(field)
    # A bool is an int to Python, and is no count of bytes.
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def sizes_of(store: Path, logs: Path) -> Sizes:
    """Give the bytes of the store's files and the log folder."""
    database = store / DATABASE
    return Sizes(
        _file_bytes(database) if database.exists() else None,
        _file_bytes(store / WAL),
        _folder_bytes(store / BLOBS),
        _folder_bytes(logs),
    )


def _file_bytes(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def _folder_bytes(folder: Path) -> int:
    total = 0
    for parent, _, names in os.walk(folder):
        # A file can go between the listing and its size, as the log
        # rotates and a blob is replaced.
        total += sum(_file_bytes(Path(parent) / name) for name in names)
    return total


def sample_line(sample: Sample) -> JsonObject:
    """Give the sample's line of the report: numbers and times only."""
    return {
        "kind": "sample",
        "at": sample.at.isoformat(),
        "pid": sample.pid,
        "footprint": sample.footprint,
        "rss_kib": sample.rss_kib,
        "open_files": sample.open_files,
        "database": sample.sizes.database,
        "wal": sample.sizes.wal,
        "blobs": sample.sizes.blobs,
        "logs": sample.sizes.logs,
        "slept": sample.slept,
    }
