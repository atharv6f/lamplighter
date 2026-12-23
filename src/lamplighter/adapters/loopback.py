"""The one-shot listener a browser sign-in sends its answer back to.

It listens on this Mac's loopback only, answers the first `GET` of its path
with a fixed page and closes, and gives 404 to anything else. Nothing a
request sends is shown: the caller reads only the answer's parameters.
"""

import asyncio
import errno
import socket
from typing import Literal
from urllib.parse import parse_qsl, urlsplit

from lamplighter.ports import Failure

# A request line and its headers above this are not a browser's callback.
_MOST_HEAD_BYTES = 16_384
_PAGE = b"You can close this tab and go back to Lamplighter.\n"
_TRIES_FOR_ONE_PORT = 5
_HEAD_SECONDS = 10


class Loopback:
    """Listens for one sign-in's answer at `http://<host>:<port><path>`."""

    def __init__(self, path: str) -> None:
        """Listen nowhere yet. Use `opened` to make one that listens."""
        self.port = 0
        self._path = path
        self._servers: list[asyncio.Server] = []
        self._answer: asyncio.Future[list[tuple[str, str]]] = (
            asyncio.get_running_loop().create_future()
        )

    @classmethod
    async def opened(
        cls,
        host: Literal["127.0.0.1", "localhost"],
        port: int,
        path: str,
        source: str,
    ) -> "Loopback | Failure":
        """Listen on `host` at `port`, or at a free port when `port` is 0.

        `localhost` listens on 127.0.0.1 and ::1 at one port, since a
        browser may send `localhost` to either. `path` is where the answer
        comes, and `source` names who asked, for a failure.
        """
        addresses = ["127.0.0.1"] if host == "127.0.0.1" else ["127.0.0.1", "::1"]
        for _ in range(_TRIES_FOR_ONE_PORT):
            loopback = cls(path)
            failed = await loopback._listen(addresses, port)
            if failed is None:
                return loopback
            # A free port taken on the second address is tried again.
            if port != 0 or failed.errno != errno.EADDRINUSE:
                break
        where = "" if port == 0 else f" port {port}"
        return Failure(
            "unavailable",
            "none",
            f"The sign-in could not listen on {host}{where} for its answer.",
            source,
        )

    async def _listen(self, addresses: list[str], port: int) -> OSError | None:
        try:
            for address in addresses:
                family = socket.AF_INET6 if ":" in address else socket.AF_INET
                server = await asyncio.start_server(
                    self._handle, address, port, family=family, limit=_MOST_HEAD_BYTES
                )
                self._servers.append(server)
                # The free port the first address got is the second's too.
                port = server.sockets[0].getsockname()[1]
        except OSError as error:
            await self.close()
            return error
        self.port = port
        return None

    async def answer(self, seconds: float) -> list[tuple[str, str]] | None:
        """Give the callback's parameters in order, or None after `seconds`."""
        try:
            async with asyncio.timeout(seconds):
                return await asyncio.shield(self._answer)
        except TimeoutError:
            return None

    async def close(self) -> None:
        """Stop listening."""
        for server in self._servers:
            server.close()
        for server in self._servers:
            await server.wait_closed()

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            # A connection that sends nothing must not hold the close.
            async with asyncio.timeout(_HEAD_SECONDS):
                head = await _head(reader)
            target = _callback_target(head, self._path)
            if target is None or self._answer.done():
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
            else:
                self._answer.set_result(target)
                for server in self._servers:
                    server.close()
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n"
                    + f"Content-Length: {len(_PAGE)}\r\n".encode("ascii")
                    + b"Connection: close\r\n\r\n"
                    + _PAGE
                )
            await writer.drain()
        except (OSError, ValueError, TimeoutError):
            # A browser that went away, or a request too long or too slow,
            # needs no answer.
            pass
        finally:
            writer.close()


async def _head(reader: asyncio.StreamReader) -> bytes:
    head = bytearray()
    while not head.endswith(b"\r\n\r\n"):
        line = await reader.readline()
        if not line:
            break
        head += line
        if len(head) > _MOST_HEAD_BYTES:
            return b""
    return bytes(head)


def _callback_target(head: bytes, path: str) -> list[tuple[str, str]] | None:
    """Give the parameters of a `GET` of `path`, or None for any other request."""
    first = head.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
    words = first.split(" ")
    if len(words) != 3 or words[0] != "GET" or not words[2].startswith("HTTP/1."):
        return None
    parts = urlsplit(words[1])
    if parts.path != path or parts.scheme or parts.netloc:
        return None
    return parse_qsl(parts.query, keep_blank_values=True)
