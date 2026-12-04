"""The service's terminals in memory, for a simulated process that may hold no file.

The jumping loop refuses every real file but its own wake-up pipe, so a
simulated service cannot serve the socket. `MemoryTerminals` serves the
same frames, through the same `TerminalConnection`, over a pair of streams
in memory that `connect` makes for the chat.
"""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

from lamplighter.adapters.socket_terminal import (
    MAX_LINE_BYTES,
    SocketTerminals,
    TerminalConnection,
)
from lamplighter.ports import Clock, Failure, IdSource

type Handle = Callable[[TerminalConnection], Awaitable[None]]
type Ends = tuple[asyncio.StreamReader, asyncio.StreamWriter]


class MemoryTerminals(SocketTerminals):
    """Chats attach here through `connect`, with no socket file.

    It stands where the service's parts take `SocketTerminals`, so it is
    one, though it uses nothing of the socket: it replaces `open` and
    `close`, and the socket's path and peer check go unused, since the
    only one who connects is the simulation's own terminal. Like the
    socket:

    - `connect` fails with an `OSError` when no service takes chats:
      before `open`, and after `close`.
    - Each connection is handed to `handle`, and closed once `handle`
      returns.
    - `close` ends every open chat, and does not wait for the tasks that
      answer them.
    - What one side writes, the other reads in order, and after it the
      end once that side closes.
    - A write to a side that has closed breaks the connection, so the
      writer's drain raises, and a send there may have gone.

    Unlike a socket, a write is never held back, since a chat in the
    simulation always reads.
    """

    def __init__(self, clock: Clock, ids: IdSource) -> None:
        """Answer chats with frames on `clock`, and make ids from `ids`."""
        # The path and the user ids only name what this does not use.
        super().__init__(Path("in-memory"), clock, ids, own_uid=-1)
        self._chat_clock = clock
        self._chat_ids = ids
        self._handle: Handle | None = None
        self._open: set[TerminalConnection] = set()
        # Kept, since the loop holds only a weak reference to a task.
        self._answering: set[asyncio.Task[None]] = set()

    async def open(self, handle: Handle) -> Failure | None:
        """Start taking chats. It cannot fail, as there is no file to make."""
        self._handle = handle
        return None

    async def connect(self) -> Ends:
        """Give a new chat's reader and writer, with the service answering it."""
        handle = self._handle
        if handle is None:
            raise ConnectionRefusedError("The service takes no chats now.")
        chat_side, service_side = _connected_pair()
        connection = TerminalConnection(*service_side, self._chat_clock, self._chat_ids)
        self._open.add(connection)
        answering = asyncio.ensure_future(self._answer(connection, handle))
        self._answering.add(answering)
        answering.add_done_callback(self._answering.discard)
        return chat_side

    async def _answer(self, connection: TerminalConnection, handle: Handle) -> None:
        try:
            await handle(connection)
        finally:
            self._open.discard(connection)
            await connection.close()

    async def close(self) -> None:
        """Stop taking chats, and end every chat open now."""
        self._handle = None
        for connection in list(self._open):
            await connection.close()


def _connected_pair() -> tuple[Ends, Ends]:
    # Two ends whose writes reach each other's reader, as a socket's would.
    chat, service = _End(), _End()
    chat.peer, service.peer = service, chat
    return chat.streams(), service.streams()


class _End(asyncio.Transport):
    # One end of a connection in memory. Its protocol is the stream's own,
    # so the reader and writer behave as over a socket: a drain after the
    # end raises ConnectionResetError, and `wait_closed` waits for the end.

    def __init__(self) -> None:
        super().__init__()
        self.peer: _End | None = None
        self._loop = asyncio.get_running_loop()
        self._reader = asyncio.StreamReader(limit=MAX_LINE_BYTES, loop=self._loop)
        self._protocol = asyncio.StreamReaderProtocol(self._reader, loop=self._loop)
        self._closing = False

    def streams(self) -> Ends:
        self._protocol.connection_made(self)
        writer = asyncio.StreamWriter(self, self._protocol, self._reader, self._loop)
        return self._reader, writer

    def write(self, data: bytes | bytearray | memoryview) -> None:
        # As a socket's, a write after this side's close is dropped. The
        # data arrives at a later turn of the loop, as from a socket.
        if self._closing:
            return
        peer = self._peer()
        if peer._closing:
            # As on a socket, whose other side has gone: the pipe breaks,
            # and this side's connection is lost with the error, so a
            # drain raises and a read gives the error.
            self._closing = True
            self._loop.call_soon(self._protocol.connection_lost, BrokenPipeError())
            return
        self._loop.call_soon(peer._protocol.data_received, bytes(data))

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._loop.call_soon(self._protocol.connection_lost, None)
        # The other side reads the end after what this side wrote before,
        # since the loop keeps the order of its calls.
        self._loop.call_soon(self._peer()._protocol.eof_received)

    def _peer(self) -> "_End":
        assert self.peer is not None, "an end is used before it is connected"
        return self.peer

    def abort(self) -> None:
        # Nothing waits to be written, so aborting is closing.
        self.close()

    def is_closing(self) -> bool:
        return self._closing

    def pause_reading(self) -> None:
        # Nothing is held back in memory: a chat in the simulation reads.
        pass

    def resume_reading(self) -> None:
        pass
