"""The parts the jobs' handlers read."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.core import JobsReading
from lamplighter.ports import JobLedger, JobLimits, RolloutLedger


@dataclass(frozen=True)
class JobsParts:
    """What the jobs' handlers read.

    `ledger` holds a row for every time a job was due, and names the job
    each job's session runs. `reading()` gives the jobs in force now, and
    the problem of a file that fails. `folder` is the store's, which holds
    the checks folder a job's first look is read from, and the jobs file a
    change of yours writes. `limits` are the ones the jobs file is read
    with, which a change must still read within. `rollout` says which
    config is in use, the one a job's next run takes.
    """

    ledger: JobLedger
    reading: Callable[[], JobsReading]
    folder: Path
    limits: JobLimits
    rollout: RolloutLedger
