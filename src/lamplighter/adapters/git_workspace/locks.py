"""The two file locks of the git workspace: a workspace's, then its stage's.

A lock is a lock on a file, so the service and a command in another
process are kept in one order too. The workspace's lock is always taken
before the stage's, never the other way, so two writers cannot each hold
one and wait for the other.
"""

import asyncio
import contextlib
import fcntl
import os
from collections.abc import AsyncGenerator


@contextlib.asynccontextmanager
async def held(path: str) -> AsyncGenerator[None]:
    """Hold the exclusive lock of the file at `path` until the block ends.

    The wait runs in a thread, so a lock another process holds never stops
    the event loop. The file is made when it is missing, and kept.
    """
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        await asyncio.to_thread(fcntl.flock, descriptor, fcntl.LOCK_EX)
        yield
    finally:
        # Closing the file lets the lock go, also when the wait was cancelled.
        os.close(descriptor)
