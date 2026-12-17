"""The service's terminals in memory, for a simulated process that may hold no file.

The jumping loop refuses every real file but its own wake-up pipe, so a
simulated service cannot serve the socket. `MemoryTerminals` serves the
same frames, through the same `TerminalConnection`, over a pair of streams
in memory that `connect` makes for the chat.
"""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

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
    simulation always reads. `unread_lines` gives what a chat's reader
    has not read yet, as a socket keeps it after the writer dies.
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


def unread_lines(reader: asyncio.StreamReader) -> list[bytes]:
    """Give each whole line written to `reader` that has not been read from it.

    A line written arrives at a later turn of the loop, so one written
    just before a death has not arrived. It is given all the same: a
    socket holds what was written to it, for the chat to read after the
    service is gone.
    """
    assert isinstance(reader, _Reader), "the reader is not of a chat in memory"
    return reader.unread_lines()


class _Separator(Protocol):
    # What `readuntil` takes as the end of a piece: bytes, or the like.

    def __buffer__(self, flags: int, /) -> memoryview: ...

    def __len__(self) -> int: ...


class _Reader(asyncio.StreamReader):
    # A stream's reader that keeps what was written to it and not read yet,
    # arrived or not. Frames are read a line at a time, by `readuntil`.

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        super().__init__(limit=MAX_LINE_BYTES, loop=loop)
        self._unread = bytearray()

    def written(self, data: bytes) -> None:
        self._unread += data

    async def readuntil(
        self, separator: _Separator | tuple[_Separator, ...] = b"\n"
    ) -> bytes:
        read = await super().readuntil(separator)
        del self._unread[: len(read)]
        return read

    def unread_lines(self) -> list[bytes]:
        # The last piece is what follows the last line's end: part of a
        # line, or nothing.
        return bytes(self._unread).split(b"\n")[:-1]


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
        self._reader = _Reader(self._loop)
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
        peer._reader.written(bytes(data))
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
