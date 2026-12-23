"""The lock that lets one process at a time write a service's sign-in.

Every write of a sign-in, a refresh, a new one or a sign-out, holds
it, across every process of the harness on this Mac. It is an `flock` on
an empty file, which the OS drops when its process dies, so a kill never
leaves it held.
"""

import fcntl
import os
from pathlib import Path

from lamplighter.ports import Clock, Failure

_TRY_EVERY_SECONDS = 0.1
_MOST_SECONDS = 30


async def take_file_lock(
    folder: str, server: str, clock: Clock, source: str
) -> int | Failure:
    """Hold `<folder>/<server>.lock`, and give the file to `release_file_lock` after.

    It tries without blocking every 100 ms, so the loop never waits on
    the lock, and gives up after 30 seconds. `source` names who asked, for a
    failure.
    """
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        held = os.open(Path(folder) / f"{server}.lock", os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as error:
        return Failure(
            "unavailable",
            "none",
            f"The lock of {server}'s sign-in could not be opened: {error.strerror}.",
            source,
        )
    started = clock.monotonic()
    while True:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return held
        except BlockingIOError:
            if clock.monotonic() - started >= _MOST_SECONDS:
                os.close(held)
                return Failure(
                    "unavailable",
                    "none",
                    f"Another Lamplighter process is signing in to {server}.",
                    source,
                )
        try:
            await clock.sleep(_TRY_EVERY_SECONDS)
        except BaseException:
            # A cancel while waiting must not leave the file open.
            os.close(held)
            raise


def release_file_lock(held: int) -> None:
    """Let the next process take the lock. Closing the file drops it."""
    os.close(held)
