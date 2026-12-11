"""A link served on a real Unix socket, in a thread of its own.

The laws run in the test's own event loop, so the server runs in another,
in a thread, and the two meet only through the socket, as the app and the
service do.
"""

import asyncio
import os
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from lamplighter.adapters import CountingIds, SystemClock
from lamplighter.adapters.socket_terminal import (
    SOCKET_FILE,
    SocketTerminals,
    TerminalConnection,
)
from lamplighter.ports.owner_link import NewConnection

# Far longer than any start or stop takes, so only a hang reaches it.
WAIT_S = 20


async def _no_chats(connection: TerminalConnection) -> None:
    # These tests serve the owner link alone; a chat's first frame ends it.
    return None


async def _end_the_rest() -> None:
    # A connection's last steps can outlast the server's close; they are
    # ended here, so the loop is not closed under them.
    rest = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
    for task in rest:
        task.cancel()
    await asyncio.gather(*rest, return_exceptions=True)


@contextmanager
def served(folder: Path, owner_link: NewConnection) -> Generator[Path]:
    """Serve the link at a socket in `folder` until the block ends; give its path."""
    path = folder / SOCKET_FILE
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    terminals = SocketTerminals(
        path, SystemClock(), CountingIds(), os.getuid(), owner_link=owner_link
    )
    try:
        opened = asyncio.run_coroutine_threadsafe(terminals.open(_no_chats), loop)
        assert opened.result(timeout=WAIT_S) is None
        yield path
        closed = asyncio.run_coroutine_threadsafe(terminals.close(), loop)
        closed.result(timeout=WAIT_S)
        ended = asyncio.run_coroutine_threadsafe(_end_the_rest(), loop)
        ended.result(timeout=WAIT_S)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=WAIT_S)
        loop.close()
