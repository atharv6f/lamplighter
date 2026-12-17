"""Reading lines from, and writing to, a client of the service's socket.

Both wires on the socket, the chat's first-frame wire and the owner link,
use these, so the two keep one rule for a line and one bound on a write.
"""

import asyncio
import contextlib
from collections.abc import Awaitable

from lamplighter.ports import Clock

# A client that has not taken a frame within this many seconds is cut off,
# so one stuck client can never hold up the service.
WRITE_BOUND_S = 5.0


async def within_bound(work: Awaitable[None], clock: Clock) -> bool:
    """Say whether `work` ended within WRITE_BOUND_S on `clock`; cancel it if not."""
    done = asyncio.ensure_future(work)
    bound = asyncio.ensure_future(clock.sleep(WRITE_BOUND_S))
    try:
        await asyncio.wait({done, bound}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        # Stopped as the service stops, the work stops too. Cancelling it
        # also marks an error it ended with in that same moment as seen, so
        # asyncio does not log the error as lost.
        done.cancel()
        raise
    finally:
        bound.cancel()
    if not done.done():
        done.cancel()
        return False
    done.result()
    return True


async def read_line(reader: asyncio.StreamReader) -> bytes:
    """Give the next line with its ending, or nothing at the end or past the limit."""
    try:
        return await reader.readuntil(b"\n")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
        # The stream's limit refuses a line longer than it allows, and then
        # the end of the line cannot be found, so the connection ends.
        return b""


async def close_writer(writer: asyncio.StreamWriter, clock: Clock) -> None:
    """End a connection, at once when the other end does not read what is left."""
    writer.close()
    # The other end may have gone first: the connection is ended either way.
    with contextlib.suppress(OSError):
        if not await within_bound(writer.wait_closed(), clock):
            writer.transport.abort()
