"""Serves one client of the owner link on its socket connection.

Three tasks share a connection. The reader reads lines and hands each on by
kind: a read runs as a task of its own, at most eight at once; an act joins
the connection's queue, which one task takes in the order sent. The writer
is the only code that writes to the socket, so two lines never mix, and it
cuts the client off when a line does not go out within its bound. Once cut
off it still takes every line queued for it, so no task that waits to queue
one is ever held.

No line goes out longer than the frame `link.hello` gives. A handler keeps
its answer inside it, by its page and its cut texts, so a longer one is a
bug: the client gets `too_large` in its place, with what the call changed,
and the log says which call it was. A stream message that long ends the
connection as a fault, since nothing could be answered in its place.

The watch is held here, because it belongs to the connection: `watch.open`
starts a task that copies the stream's messages to the writer, and
`watch.close` or the end of the connection ends it. A stream that ends on
the service's side, as one does for a client too slow to keep up, ends the
connection, and the client opens a new watch from its place.

An exception in any of these tasks is a bug in the link or a failed store.
It ends the connection, and `serve` raises it once the connection is shut.
"""

import asyncio
import contextlib
import dataclasses
import logging
from typing import cast

from lamplighter.adapters.owner_rpc import (
    NotARequest,
    Notification,
    Request,
    Unreadable,
    answer,
    error,
    line_of,
    not_a_request,
    parse,
)
from lamplighter.adapters.stream_lines import read_line, within_bound
from lamplighter.ports import Clock, owner_records, owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import (
    FRAME_BYTES,
    OwnerLink,
    Refusal,
    Watch,
    refusal,
)
from lamplighter.ports.owner_records import FailureEffect

# How many reads of one connection may be at work at once. A ninth waits.
READS_AT_ONCE = 8
# How many lines may wait for the writer. A full queue holds the stream's
# copy task back, so the stream's own queue fills and drops signals.
WAITING_LINES = 64
# The end of the writer's queue. Every real line ends in a line feed.
_DONE = b""
_log = logging.getLogger(__name__)


class OwnerConnection:
    """One client's connection to the owner link, from its first line to its end."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        link: OwnerLink,
        clock: Clock,
    ) -> None:
        """Serve `link` on the stream; its limit bounds a line's length."""
        self._reader = reader
        self._writer = writer
        self._link = link
        self._clock = clock
        self._lines: asyncio.Queue[bytes] = asyncio.Queue(WAITING_LINES)
        self._acts: asyncio.Queue[Request | None] = asyncio.Queue()
        self._read_slots = asyncio.Semaphore(READS_AT_ONCE)
        self._reads: set[asyncio.Task[None]] = set()
        self._greeted = False
        self._watch: Watch | None = None
        self._copying: asyncio.Task[None] | None = None
        self._cut_off = False
        # The first exception any task of the connection raised.
        self._fault: Exception | None = None

    async def serve(self, first_line: bytes) -> None:
        """Answer every line, the first one given, until either side ends.

        When the client leaves, the act at work finishes alone. When the
        service ends the connection by cancelling it, the act at work is
        cancelled too, as a kill would end it.
        """
        writing = asyncio.create_task(self._write_all())
        acting = asyncio.create_task(self._act_all())
        try:
            await self._read_all(first_line)
        finally:
            # The service ends its connections first, so a cancel finds
            # this one waiting for its act.
            try:
                await self._end(acting)
            except asyncio.CancelledError:
                writing.cancel()
                raise
            await self._lines.put(_DONE)
            await writing
        if self._fault is not None:
            raise self._fault

    async def _read_all(self, line: bytes) -> None:
        while line and not self._cut_off:
            if not await self._take(line):
                return
            line = await read_line(self._reader)

    async def _take(self, line: bytes) -> bool:
        """Hand one line on, and say whether the connection goes on."""
        found = parse(line)
        if isinstance(found, Unreadable):
            return False
        if isinstance(found, NotARequest):
            await self._lines.put(line_of(not_a_request(found)))
            return True
        if isinstance(found, Notification):
            # The link takes no notification from a client. It is passed over
            # with a line in the log, cut short since a client chose it.
            _log.warning("Passed over a notification for %.80r.", found.method)
            return True
        if not self._greeted and found.method != "link.hello":
            first = refusal(
                "bad_request", "The first call on a connection is link.hello."
            )
            await self._lines.put(line_of(error(found.id, first)))
            return False
        await self._hand_on(found)
        return True

    async def _hand_on(self, request: Request) -> None:
        row = owner_records.CALLS.get(request.method)
        kind = row.kind if row is not None else "read"
        if kind == "act":
            self._acts.put_nowait(request)
        elif kind == "read":
            await self._read_slots.acquire()
            task = asyncio.create_task(self._read_one(request))
            self._reads.add(task)
            task.add_done_callback(self._reads.discard)
        else:
            await self._answer_in_order(request)

    async def _answer_in_order(self, request: Request) -> None:
        # `link.hello` and the watch's calls are answered before the next
        # line is read, so what follows sees the connection they leave.
        if request.method == "watch.open" and self._watch is not None:
            open_one = refusal(
                "already_watching", "This connection already has a watch open."
            )
            await self._lines.put(line_of(error(request.id, open_one)))
            return
        # `watch.close` passes the link's gates like any call, and closes
        # the watch only when the link gives a result.
        answered = await answer(self._link, request)
        line, whole = _answer_line(request, answered.message, "none")
        # What the client is told is what the connection keeps: a result
        # refused as too large greets nothing and closes or opens no watch.
        took = whole and "result" in answered.message
        if request.method == "link.hello":
            self._greeted = self._greeted or took
        if request.method == "watch.close" and took:
            await self._close_watch()
        # The snapshot is queued before its stream is copied, so a client
        # always has the snapshot before the first change.
        await self._lines.put(line)
        if answered.watch is not None and not took:
            await answered.watch.stream.close()
        elif answered.watch is not None:
            self._watch = answered.watch
            self._copying = asyncio.create_task(self._copy(answered.watch))

    async def _read_one(self, request: Request) -> None:
        try:
            answered = await answer(self._link, request)
            await self._lines.put(_answer_line(request, answered.message, "none")[0])
        except Exception as fault:
            self._failed(fault)
        finally:
            self._read_slots.release()

    async def _act_all(self) -> None:
        while (request := await self._acts.get()) is not None:
            try:
                answered = await answer(self._link, request)
                # A result means the act was saved, whatever its size.
                line = _answer_line(request, answered.message, "done")[0]
                await self._lines.put(line)
            except Exception as fault:
                # The acts behind it are dropped when the connection ends.
                self._failed(fault)
                return

    async def _copy(self, watch: Watch) -> None:
        try:
            while (message := await watch.stream.next()) is not None:
                method = _METHODS[type(message)]
                params = cast(JsonObject, owner_wire.to_wire(message))
                line = line_of({"jsonrpc": "2.0", "method": method, "params": params})
                if len(line) > FRAME_BYTES + 1:
                    raise ValueError(
                        f"A {method} message is {len(line) - 1} bytes, over the "
                        f"frame of {FRAME_BYTES}."
                    )
                await self._lines.put(line)
        except Exception as fault:
            self._failed(fault)
            return
        # The stream ended on the service's side. The client learns it as
        # the end of the connection, and opens a new watch from its place.
        self._shut()

    async def _close_watch(self) -> None:
        watch, copying = self._watch, self._copying
        self._watch, self._copying = None, None
        # The copy is stopped first, so it never takes the end that `close`
        # gives the stream for one that ended on the service's side.
        if copying is not None:
            copying.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await copying
        if watch is not None:
            await watch.stream.close()

    def _failed(self, fault: Exception) -> None:
        if self._fault is None:
            self._fault = fault
        self._shut()

    def _shut(self) -> None:
        # The reader waits on the socket; ending the socket ends the reader,
        # and the reader's end shuts the rest of the connection.
        self._cut_off = True
        self._writer.transport.abort()

    async def _write_all(self) -> None:
        while (line := await self._lines.get()) != _DONE:
            # Once cut off, `_write` finds the socket closing and writes nothing.
            if not await self._write(line):
                self._shut()

    async def _write(self, line: bytes) -> bool:
        if self._writer.is_closing():
            return False
        try:
            self._writer.write(line)
            drained = await within_bound(self._writer.drain(), self._clock)
        except OSError:
            return False
        return drained and not self._writer.is_closing()

    async def _end(self, acting: asyncio.Task[None]) -> None:
        """Stop the watch and the reads, and let the act at work finish alone."""
        await self._close_watch()
        for task in list(self._reads):
            task.cancel()
        await asyncio.gather(*self._reads, return_exceptions=True)
        # The act at work is never cut between its checks and its save; the
        # acts that wait behind it are dropped.
        while not self._acts.empty():
            self._acts.get_nowait()
        self._acts.put_nowait(None)
        try:
            # A cancelled act gives nothing to wait for but its end.
            await asyncio.wait((acting,))
        except asyncio.CancelledError:
            # The service ends the connection as the act finishes alone.
            acting.cancel()
            await asyncio.wait((acting,))
            raise


_METHODS: dict[type, str] = {
    record: name for name, record in owner_records.MESSAGES.items()
}


def _answer_line(
    request: Request, message: JsonObject, effect_of_result: FailureEffect
) -> tuple[bytes, bool]:
    """Give the line of an answer, and whether it is the answer itself.

    An answer over the frame is refused as `too_large` in its place. A
    result's effect is `effect_of_result`; a refusal keeps its own.
    """
    line = line_of(message)
    # The frame does not count the line's feed.
    if len(line) <= FRAME_BYTES + 1:
        return line, True
    _log.error(
        "The answer to %.80r is %d bytes, over the frame of %d; it was refused.",
        request.method,
        len(line) - 1,
        FRAME_BYTES,
    )
    effect = effect_of_result if "result" in message else _refused_effect(message)
    return line_of(error(request.id, _too_large(len(line) - 1, effect))), False


def _refused_effect(message: JsonObject) -> FailureEffect:
    # Every error that reaches here is a refusal, whose data is `ErrorData`.
    data = cast(JsonObject, cast(JsonObject, message["error"])["data"])
    return cast(FailureEffect, data["effect"])


def _too_large(size: int, effect: FailureEffect) -> Refusal:
    done = "It was done, but its answer" if effect == "done" else "The answer"
    text = (
        f"{done} is {size:,} bytes, over the {FRAME_BYTES:,} a line may hold. "
        "Ask for a smaller page."
    )
    return dataclasses.replace(refusal("too_large", text), effect=effect)
