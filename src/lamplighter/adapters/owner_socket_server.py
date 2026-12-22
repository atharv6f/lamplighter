"""The socket file in the store, where a client reaches the owner link."""

import asyncio
import os
import socket
import struct
import sys
from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters.owner_socket import OwnerConnection
from lamplighter.adapters.stream_lines import close_writer, read_line, within_bound
from lamplighter.ports import Clock, Failure
from lamplighter.ports.owner_link import FRAME_BYTES, NewConnection

SOCKET_FILE = "service.sock"
# macOS keeps a socket's path in a field of 104 bytes, the last one a zero.
MAX_PATH_BYTES = 103
_SOURCE = "OwnerLink/socket"
# The peer check of macOS: level 0 is SOL_LOCAL, option 1 is LOCAL_PEERCRED,
# and the answer is an `xucred` of 76 bytes whose version is 0.
_LOCAL_PEERCRED = (0, 1, 76)
_XUCRED = struct.Struct("=II")
_XUCRED_VERSION = 0
_UCRED = struct.Struct("=iII")


def read_peer_uid(connected: socket.socket) -> int | None:
    """Give the user id of the process at the other end, or None if unreadable."""
    try:
        if sys.platform == "darwin":
            level, option, size = _LOCAL_PEERCRED
            raw = connected.getsockopt(level, option, size)
            version, uid = _XUCRED.unpack_from(raw)
            return uid if version == _XUCRED_VERSION else None
        raw = connected.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _UCRED.size)
        _, uid, _ = _UCRED.unpack(raw)
        return uid
    except (OSError, struct.error):
        return None


class OwnerSocketServer:
    """The socket file in the store, where a client reaches the owner link.

    Callers can rely on this:

    - Only a process of `own_uid` gets an answer: any other is closed with
      nothing read and nothing written.
    - The socket's path is at most 103 bytes, or `open` refuses it.
    - An old file at the path is removed first, and `close` removes the
      file the service made.
    - Each connection is served by a new connection of `owner_link` once
      its peer is checked, and is closed once it is done.
    - `close` ends the work of every connection still being served, as a
      kill would, so nothing a connection asked for runs once the service
      has stopped.
    """

    def __init__(
        self,
        path: Path,
        clock: Clock,
        own_uid: int,
        owner_link: NewConnection,
        peer_uid: Callable[[socket.socket], int | None] = read_peer_uid,
    ) -> None:
        """Serve `owner_link` at `path`; `peer_uid` reads the other end's user id."""
        self._owner_link = owner_link
        self._path = path
        self._clock = clock
        self._own_uid = own_uid
        self._peer_uid = peer_uid
        self._server: asyncio.Server | None = None
        # The task serving each connection: closing a connection does not
        # end it, and an act it serves may wait for a turn to end.
        self._serving: set[asyncio.Task[None]] = set()

    async def open(self) -> Failure | None:
        """Make the socket file and start taking connections."""
        if len(os.fsencode(self._path)) > MAX_PATH_BYTES:
            return self._failed(
                f"The socket's path {self._path} is longer than {MAX_PATH_BYTES} bytes."
            )

        async def connected(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            serving = asyncio.current_task()
            if serving is None:
                raise ValueError("a connection is served in a task")
            self._serving.add(serving)
            try:
                await self._serve_one(reader, writer)
            finally:
                self._serving.discard(serving)

        try:
            self._path.unlink(missing_ok=True)
            self._server = await asyncio.start_unix_server(
                connected, self._path, limit=FRAME_BYTES
            )
        except OSError as error:
            return self._failed(
                f"The socket {self._path} could not be made: {error.strerror}."
            )
        return None

    async def _serve_one(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            connected = writer.get_extra_info("socket")
            if self._peer_uid(connected) != self._own_uid:
                return
            first = await read_line(reader)
            link = self._owner_link()
            await OwnerConnection(reader, writer, link, self._clock).serve(first)
        finally:
            await close_writer(writer, self._clock)

    async def close(self) -> None:
        """Stop taking connections, end each one's work, remove the socket file."""
        server = self._server
        if server is None:
            return
        self._server = None
        # asyncio removes the socket file it made, once it is closed.
        server.close()
        server.close_clients()
        if not await within_bound(server.wait_closed(), self._clock):
            # A client that does not read keeps its connection open.
            server.abort_clients()
            await server.wait_closed()
        await self._end_serving()

    async def _end_serving(self) -> None:
        # An act that waits for a turn would begin once the workers end, on
        # stores about to close. It is ended now, as a kill would end it.
        serving = set(self._serving)
        for task in serving:
            task.cancel()
        if serving:
            await asyncio.wait(serving)

    def _failed(self, message: str) -> Failure:
        return Failure(
            kind="unavailable", effect="none", message=message, source=_SOURCE
        )
