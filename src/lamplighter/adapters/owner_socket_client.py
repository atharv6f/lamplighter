"""A client of the owner link over the service's socket. It implements the port.

The terminal chat and the tests use it. It sends each call as a JSON-RPC line
and matches each answer to its call by id, so several calls can be in flight
at once. What the service gives is read leniently, by the contract's growth
rules, so an older client keeps working against a newer service.
"""

import asyncio
import contextlib
import itertools
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.owner_rpc import line_of
from lamplighter.adapters.stream_lines import read_line
from lamplighter.ports import owner_records, owner_wire
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import (
    FRAME_BYTES,
    Refusal,
    StreamMessage,
    Watch,
    connection_ended,
    not_offered,
    refusal,
)
from lamplighter.ports.owner_records import (
    LinkHelloParams,
    LinkHelloReturns,
    WatchOpenReturns,
)


class BrokenAnswer(Exception):
    """The service sent what no version of the contract allows. A bug."""


class OwnerSocketClient:
    """One connection to the owner link, opened at the first call.

    Callers can rely on what `OwnerLink` promises, and on this:

    - A call made when the service is not there, after it has gone, or while
      it goes, gives `connection_ended()`. So does every call after it.
    - `close` ends the connection and any watch on it.
    """

    def __init__(self, path: Path) -> None:
        """Talk to the service whose socket is at `path`."""
        self._path = path
        self._ids = itertools.count(1)
        self._waiting: dict[int, asyncio.Future[JsonObject]] = {}
        self._writer: asyncio.StreamWriter | None = None
        self._reading: asyncio.Task[None] | None = None
        self._stream: _SocketStream | None = None
        self._greeted = False
        # Set for good once the connection has ended, from either side.
        self._ended = False
        # Calls made while the connection opens wait for it, so a client
        # never opens two.
        self._opening = asyncio.Lock()

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        """Send `link.hello`, and give the service's answer."""
        found = await self._call("link.hello", owner_wire.to_wire(params))
        if isinstance(found, Refusal):
            return found
        self._greeted = True
        return _read(LinkHelloReturns, found)

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Send a read, and give its result as plain JSON."""
        return await self._call_of("read", call, params)

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Send an act, and give its result once the service has saved it."""
        return await self._call_of("act", call, params)

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        """Open the connection's watch, and give its snapshot and stream."""
        # A second watch is refused here, as the service would refuse it,
        # so the open watch's stream keeps its messages.
        if self._stream is not None:
            return refusal(
                "already_watching", "This connection already has a watch open."
            )
        # The stream exists before the call goes out, so no message that
        # follows the snapshot's answer can be missed.
        stream = _SocketStream(self._close_watch)
        self._stream = stream
        found = await self._call("watch.open", {"after_pos": after_pos})
        if isinstance(found, Refusal):
            self._stream = None
            return found
        return Watch(snapshot=_read(WatchOpenReturns, found), stream=stream)

    async def close(self) -> None:
        """End the connection."""
        writer, reading = self._writer, self._reading
        self._writer, self._reading = None, None
        self._ended = True
        if writer is not None:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()
        if reading is not None:
            reading.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reading

    async def _call_of(
        self, kind: str, call: str, params: JsonObject
    ) -> JsonObject | Refusal:
        # On the wire a call is named, not said to be a read or an act, so
        # the port's rule that a read sent as an act is not offered is kept
        # here, after the service's first gate: before hello the call goes
        # out, and the service refuses it. A call this client does not know
        # may be a newer service's, and goes out as it is.
        row = owner_records.CALLS.get(call)
        if self._greeted and row is not None and row.kind != kind:
            return not_offered(call)
        return await self._call(call, params)

    async def _call(self, method: str, params: JsonObject) -> JsonObject | Refusal:
        writer = await self._open()
        # The reader marks the connection ended before it gives up the calls
        # that wait, so a call that passes this check is always given up.
        if writer is None or self._ended:
            return connection_ended()
        number = next(self._ids)
        answered = asyncio.get_running_loop().create_future()
        self._waiting[number] = answered
        request = {"jsonrpc": "2.0", "id": number, "method": method, "params": params}
        try:
            writer.write(line_of(request))
            await writer.drain()
            message = await answered
        except (OSError, ConnectionError):
            return connection_ended()
        finally:
            self._waiting.pop(number, None)
        return _result_of(message)

    async def _open(self) -> asyncio.StreamWriter | None:
        async with self._opening:
            if self._writer is None and not self._ended:
                try:
                    reader, writer = await asyncio.open_unix_connection(
                        self._path, limit=FRAME_BYTES
                    )
                except OSError:
                    self._ended = True
                    return None
                self._writer = writer
                self._reading = asyncio.create_task(self._read_all(reader))
            return self._writer

    async def _read_all(self, reader: asyncio.StreamReader) -> None:
        try:
            while line := await read_line(reader):
                found = json.loads(line)
                if not isinstance(found, dict):
                    return
                self._take(cast(dict[str, JsonValue], found))
        except (ValueError, RecursionError):
            # A line that is not a JSON object is the service's fault, and
            # nothing after it can be matched to a call, so the connection
            # ends, as it does for one that is JSON but not an object.
            pass
        finally:
            # The service has gone: every call still waiting is given up.
            self._ended = True
            if self._writer is not None:
                self._writer.close()
            for answered in self._waiting.values():
                if not answered.done():
                    answered.set_exception(ConnectionError("the service closed"))
            if self._stream is not None:
                self._stream.ended()

    def _take(self, message: dict[str, JsonValue]) -> None:
        number = message.get("id")
        if "method" in message:
            if self._stream is not None:
                self._stream.arrived(message)
            return
        answered = self._waiting.get(number) if isinstance(number, int) else None
        if answered is not None and not answered.done():
            answered.set_result(message)

    async def _close_watch(self) -> None:
        self._stream = None
        await self._call("watch.close", {})


class _SocketStream:
    """A watch's stream, filled by the client's reader from the stream's lines."""

    def __init__(self, close_on_service: Callable[[], Awaitable[None]]) -> None:
        self._close_on_service = close_on_service
        # A message that does not fit is queued as it is, so that the bug is
        # raised to the caller of `next` and not lost in the reader's task.
        self._messages: asyncio.Queue[StreamMessage | owner_wire.Unfit | None] = (
            asyncio.Queue()
        )
        self._closed = False

    def arrived(self, message: dict[str, JsonValue]) -> None:
        kind = owner_records.MESSAGES.get(str(message.get("method")))
        if kind is None:
            # A message a newer service added is passed over.
            return
        found = owner_wire.read_result(kind, message.get("params", {}))
        if isinstance(found, owner_wire.UnknownCase):
            return
        self._messages.put_nowait(found)

    def ended(self) -> None:
        self._messages.put_nowait(None)

    async def next(self) -> StreamMessage | None:
        if self._closed:
            return None
        message = await self._messages.get()
        if message is None:
            self._closed = True
        return _fits(message)

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._messages.put_nowait(None)
            await self._close_on_service()


def _result_of(message: JsonObject) -> JsonObject | Refusal:
    if "result" in message:
        return cast(JsonObject, message["result"])
    found = cast(dict[str, Any], message.get("error", {}))
    if "data" not in found:
        raise BrokenAnswer(f"an error with no refusal: {found}")
    return _read(Refusal, found["data"])


def _read[T](record_type: type[T], data: JsonValue) -> T:
    found = owner_wire.read_result(record_type, data)
    return _fits(found)


def _fits[T](found: T | owner_wire.Unfit | owner_wire.UnknownCase) -> T:
    if isinstance(found, (owner_wire.Unfit, owner_wire.UnknownCase)):
        raise BrokenAnswer(f"the service's answer does not fit: {found}")
    return found
