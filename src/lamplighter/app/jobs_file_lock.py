"""The jobs file's place in the store, the lock beside it, and a whole write of it.

A run's job proposal writes the same file under the same lock
(`adapters/job_proposal.py`), so a change of yours and a proposal take
turns, and neither saves over the other's.
"""

import fcntl
import os
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from lamplighter.adapters.drive import replace_flushed

JOBS_FILE = "jobs.toml"
LAST_GOOD_FILE = "jobs.last_good.toml"
_LOCK = f"{JOBS_FILE}.lock"


@contextmanager
def jobs_file_held(folder: Path) -> Generator[None]:
    """Hold the lock beside the jobs file, from a read of it to its write.

    The wait blocks the loop, but only for the other side's few writes.
    Raises OSError when the lock cannot be opened.
    """
    lock = os.open(folder / _LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def write_jobs_file(folder: Path, text: str) -> None:
    """Replace the jobs file whole, so a kill leaves the old text or the new.

    Raises OSError when it cannot be written.
    """
    replace_flushed(folder / JOBS_FILE, text.encode("utf-8"))
