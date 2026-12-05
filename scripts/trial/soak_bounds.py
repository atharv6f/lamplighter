"""The soak's bounds on memory, open files, the log and the store, from its samples.

Each rule gives its number whether or not it meets its bound, so the
report holds every number. A rule that cannot measure its number fails
and says why.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.app.service_log import LOG_FILE, MOST_BYTES, OLD_FILES, OUT_FILE
from lamplighter.ports import JsonObject
from scripts.trial.soak_samples import Sample

MIB = 1024 * 1024
GIB = 1024 * MIB
# A process settles in its first hour, so it is judged from then on. Its
# start is taken as its first sample, at most 10 minutes after it.
SETTLED = timedelta(hours=1)
# The last process has a whole day with no kill. One that lived less than
# half of it after settling gives a slope of noise, or hides a crash.
LEAST_SPAN = timedelta(hours=12)
MOST_GROWTH_A_DAY = 32 * MIB
MOST_MORE_FILES = 5
# The service's log and its old files, as the service log's rotation keeps
# them.
MOST_LOG_FILES = 1 + OLD_FILES
MOST_OUT_BYTES = MIB
# The store's growth over the soak, at its rate for a year, stays under this.
MOST_STORE_A_YEAR = 10 * GIB
_DAY_S = 86_400.0
_SOAK_DAYS = 3
_LOG_NAMES = re.compile(rf"{re.escape(LOG_FILE)}(\.\d+)?")


@dataclass(frozen=True, slots=True)
class Judged:
    """One rule's number, its bound, and whether the number meets it.

    `value` is None when the number could not be measured, and `why` then
    says why. A number counted apart, which no bound judges, has no bound
    and passes. `details` say which times or sessions broke the rule: times,
    keys and ids only, never a message's text.
    """

    rule: str
    value: float | None
    bound: float | None
    passed: bool
    why: str | None = None
    details: tuple[str, ...] = ()


def settled(samples: Sequence[Sample]) -> list[Sample]:
    """Give the last process's samples from an hour after its first one.

    The last process is the one the last sample with a pid read. `samples`
    are in the order they were taken.
    """
    last = next((s.pid for s in reversed(samples) if s.pid is not None), None)
    own = [s for s in samples if last is not None and s.pid == last]
    return [s for s in own if s.at >= own[0].at + SETTLED]


def memory(samples: Sequence[Sample]) -> Judged:
    """The last process's footprint grows at most 32 MiB a day, from an hour in.

    The slope is fitted by least squares over its settled samples, which
    must span 12 hours. A fit over every process would be wrong: each kill
    starts a new one from a low footprint, so a leak would show as a saw
    that fits to a flat line.
    """
    read = [(s.at, s.footprint) for s in settled(samples) if s.footprint is not None]
    short = _too_short([at for at, _ in read])
    if short is not None:
        return _unmeasured("memory", MOST_GROWTH_A_DAY, f"footprints {short}")
    first = read[0][0]
    slope = _slope(
        [((at - first).total_seconds() / _DAY_S, float(bytes_)) for at, bytes_ in read]
    )
    return Judged("memory", slope, MOST_GROWTH_A_DAY, slope <= MOST_GROWTH_A_DAY)


def _too_short(times: Sequence[datetime]) -> str | None:
    if not times:
        return "were not read an hour in"
    span = max(times) - min(times)
    if span < LEAST_SPAN:
        return f"were read over only {span.total_seconds() / 3600:.1f} hours"
    return None


def _slope(points: Sequence[tuple[float, float]]) -> float:
    # The points span 12 hours, so their times are not all one.
    count = len(points)
    mean_x = sum(x for x, _ in points) / count
    mean_y = sum(y for _, y in points) / count
    spread = sum((x - mean_x) ** 2 for x, _ in points)
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / spread


def open_files(samples: Sequence[Sample]) -> Judged:
    """The last sample's open files are at most 5 more than an hour in.

    The count an hour in is the first read from then on, and the last
    sample's own must be read, 12 hours or more after it.
    """
    process = settled(samples)
    if not process or process[-1].open_files is None:
        return _unmeasured("open files", MOST_MORE_FILES, "the last count was not read")
    read = [(s.at, s.open_files) for s in process if s.open_files is not None]
    short = _too_short([read[0][0], read[-1][0]])
    if short is not None:
        return _unmeasured("open files", MOST_MORE_FILES, f"counts {short}")
    more = read[-1][1] - read[0][1]
    return Judged("open files", more, MOST_MORE_FILES, more <= MOST_MORE_FILES)


def log_files(logs: Path) -> list[Judged]:
    """The log and its old files are at most 4 of at most 5 MiB, and the out file 1 MiB.

    It is read once the service has stopped, so no file rotates meanwhile.
    The service always writes its log, so a folder without it says the
    path is wrong. The out file takes Python's own fatal errors, nothing
    rotates it, and it is made only when there is one.
    """
    out = logs / OUT_FILE
    out_bytes = out.stat().st_size if out.is_file() else 0
    judged_out = Judged(
        "out file", out_bytes, MOST_OUT_BYTES, out_bytes <= MOST_OUT_BYTES
    )
    if not (logs / LOG_FILE).is_file():
        why = f"no {LOG_FILE} in {logs}"
        return [
            _unmeasured("log files", MOST_LOG_FILES, why),
            _unmeasured("largest log file", MOST_BYTES, why),
            judged_out,
        ]
    rotated = [
        p for p in logs.iterdir() if _LOG_NAMES.fullmatch(p.name) and p.is_file()
    ]
    largest = max(path.stat().st_size for path in rotated)
    return [
        Judged(
            "log files", len(rotated), MOST_LOG_FILES, len(rotated) <= MOST_LOG_FILES
        ),
        Judged("largest log file", largest, MOST_BYTES, largest <= MOST_BYTES),
        judged_out,
    ]


def store(samples: Sequence[Sample]) -> Judged:
    """The store's growth over the soak, times 365 / 3, is under 10 GiB.

    The store is its database, its WAL file and its blobs, from the first
    sample to the last. A WAL that SQLite removed or emptied by the last
    sample lowers the growth by at most its own size.
    """
    if not samples:
        return _unmeasured("store", MOST_STORE_A_YEAR, "no samples")
    first, last = samples[0].sizes, samples[-1].sizes
    if first.database is None or last.database is None:
        return _unmeasured("store", MOST_STORE_A_YEAR, "the database was not there")
    grown = (
        last.database + last.wal + last.blobs - first.database - first.wal - first.blobs
    )
    a_year = grown * 365 / _SOAK_DAYS
    return Judged("store", a_year, MOST_STORE_A_YEAR, a_year < MOST_STORE_A_YEAR)


def _unmeasured(rule: str, bound: float, why: str) -> Judged:
    return Judged(rule, None, bound, False, why)


def judged_line(judged: Judged) -> JsonObject:
    """Give a rule's line of the report."""
    return {
        "kind": "rule",
        "rule": judged.rule,
        "value": judged.value,
        "bound": judged.bound,
        "passed": judged.passed,
        "why": judged.why,
        "details": list(judged.details),
    }
