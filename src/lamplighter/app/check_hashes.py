"""The hash of each check and wake test file the jobs name, as a claim keeps them.

A tick's claim and a run you start by hand keep the same hashes, so a
run is judged by the check its row was written with.
"""

import hashlib
from collections.abc import Callable
from pathlib import Path

from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.ports import CLAIMS, JobsFile


def check_hashes(
    folder: Path,
    in_force: JobsFile | None,
    read: Callable[[Path], bytes | None | OSError],
) -> dict[str, str | None]:
    """Give the hash of each check and wake test file the jobs name, by name.

    `read` gives a file's bytes, None for one that is not there, or why it
    could not be read. A file not read has the hash None, as one not there,
    since no run could use it.
    """
    jobs = in_force.jobs if in_force is not None else ()
    # The same names `tick` asks for: the claims check has no file.
    names = {job.check for job in jobs if job.check != CLAIMS} | {
        job.wake_test for job in jobs if job.wake_test is not None
    }
    found: dict[str, str | None] = {}
    for name in sorted(names):
        data = read(folder / CHECKS_FOLDER / f"{name}.sh")
        found[name] = (
            hashlib.sha256(data).hexdigest() if isinstance(data, bytes) else None
        )
    return found


def file_bytes(path: Path) -> bytes | None | OSError:
    """Give a file's bytes, None when it is not there, or why it could not be read."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        return error
