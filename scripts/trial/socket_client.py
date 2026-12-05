"""The frames `chat` sends, for a script: each line sent until its run ends.

The script sends each made-up line as `lamplighter chat --session` would,
and reads what the service shows until the store says the run the line
started has ended and every reply of its session is sent. Each try then
says bye and reads every frame until the service closes, so a frame
written before the store said sent is read too. A try that the service
ends first, because the trial was killed or was down, or that waits too
long, is made again after 10 seconds with the same line id, which the
inbox's key makes a no-op once the first was saved. The text of a line
stays in memory.
"""

import asyncio
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field

from lamplighter.app.socket_client import read_frame, write_frame
from lamplighter.ports import Clock, JsonValue, Outbound, inbound_event_id
from tests.invariants import Saved, of
from tests.service_table.scripted_terminal import Connect, Frame, say_hello

CHANNEL = "terminal"
RESEND_S = 10.0
MOST_SENDS = 30
# How long one try waits for its run to end: a local model's run of a few
# tool calls ends well inside it.
TRY_S = 300.0
# How often a try reads the store while the service shows nothing.
POLL_S = 1.0
# How long a try that said bye waits for the service to close.
CLOSE_S = 30.0
# A row still to be sent, or being sent.
_UNSENT = ("pending", "sending")
_KINDS = ("reply", "notice", "approval_request")


@dataclass(frozen=True, slots=True)
class Line:
    """One made-up line, with the id it keeps on every try."""

    native_id: str
    text: str


@dataclass
class Talk:
    """What the script saw in one of its sessions, over every try.

    `session_id` is None until the service gives one. `taken` is each line
    id the service acked, once, and `shown` each `show` frame, in order.
    """

    session_id: str | None = None
    taken: list[str] = field(default_factory=list[str])
    shown: list[Outbound] = field(default_factory=list[Outbound])


# Reads the store, read-only, while the service runs.
type ReadStore = Callable[[], Saved]
# What a chat types now, given the store, its session and the lines it
# sent so far, or None for nothing yet.
type NextLine = Callable[[Saved, str, Sequence[Line]], Line | None]


async def say(
    connect: Connect, clock: Clock, read: ReadStore, talk: Talk, line: Line
) -> bool:
    """Send `line` in the talk's session until its run ends. Say whether it did.

    It makes at most 30 tries, 10 seconds apart.
    """
    for tries in range(1, MOST_SENDS + 1):
        if await _try(connect, clock, read, talk, line):
            return True
        if tries < MOST_SENDS:
            await clock.sleep(RESEND_S)
    return False


async def converse(
    connect: Connect,
    clock: Clock,
    read: ReadStore,
    talk: Talk,
    first: Line,
    next_line: NextLine,
    most_s: float,
) -> list[Line]:
    """Send `first`, then each line `next_line` gives, until the chat is quiet.

    One connection is held for the whole chat, so a line can be typed while
    a run is open, as a yes typed while a call runs. The store is read on
    each poll that shows no frame. The chat ends once every line it sent
    is taken into its session and the session has no run open and nothing
    left to send, or after `most_s`. It gives the lines sent; the caller
    reads from `talk` and the store how far it got.
    """
    reached = await _attached(connect, talk)
    if reached is None:
        return []
    reader, writer, attached = reached
    sent: list[Line] = []
    try:
        if await _typed(writer, first, sent):
            await _converse(reader, writer, clock, read, talk, next_line, most_s, sent)
    finally:
        await write_frame(writer, {"type": "bye"})
        await _read_until_closed(reader, clock, talk, attached)
        writer.close()
    return sent


async def _converse(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    clock: Clock,
    read: ReadStore,
    talk: Talk,
    next_line: NextLine,
    most_s: float,
    sent: list[Line],
) -> None:
    session_id = talk.session_id
    assert session_id is not None, "a chat converses once it is attached"
    end = clock.monotonic() + most_s
    async with aclosing(_polled(reader, clock)) as polled:
        async for frame in polled:
            if frame is not None:
                _note(frame, talk, session_id)
                continue
            saved = read()
            line = next_line(saved, session_id, sent)
            if line is not None and not await _typed(writer, line, sent):
                return
            if line is None and chat_quiet(saved, session_id, sent, talk):
                return
            if clock.monotonic() >= end:
                return


async def _typed(writer: asyncio.StreamWriter, line: Line, sent: list[Line]) -> bool:
    frame: Frame = {"type": "line", "id": line.native_id, "text": line.text}
    if not await write_frame(writer, frame):
        return False
    sent.append(line)
    return True


def chat_quiet(saved: Saved, session_id: str, sent: Sequence[Line], talk: Talk) -> bool:
    """Say whether every line sent is taken into the session, with no run open.

    A line is taken once the service acked it and its inbox row names the
    session, as a message, an answer or one used up. Nothing of the session
    may be left to send.
    """
    taken = {
        row.inbound.native_id
        for row in saved.inbox
        if row.routed is not None and row.routed[0] == session_id
    }
    if any(
        line.native_id not in taken or line.native_id not in talk.taken for line in sent
    ):
        return False
    events = saved.events.get(session_id, ())
    starts = len(of(events, "run_started"))
    unsent = any(
        row.out.session_id == session_id and row.state in _UNSENT
        for row in saved.outbox
    )
    return starts == len(of(events, "run_end")) and not unsent


def line_done(saved: Saved, session_id: str, native_id: str) -> bool:
    """Say whether a line's run has ended, with no row of its session left to send.

    A reply is marked sent only once the frame that shows it is written,
    so its frame is already in the script's connection by then.
    """
    events = saved.events.get(session_id, ())
    cause = inbound_event_id(CHANNEL, native_id)
    started = [e.seq for e in of(events, "run_started") if e.cause == cause]
    if not started:
        return False
    ended = any(e.seq > started[0] for e in of(events, "run_end"))
    unsent = any(
        row.out.session_id == session_id and row.state in _UNSENT
        for row in saved.outbox
    )
    return ended and not unsent


async def _attached(
    connect: Connect, talk: Talk
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, str] | None:
    # The talk's session once the service attached to it, or None, with the
    # connection closed, when it turned the hello away.
    reached = await say_hello(connect, talk.session_id)
    if reached is None:
        return None
    reader, writer, hello = reached
    attached = hello.get("session")
    if hello.get("type") != "attached" or not isinstance(attached, str):
        writer.close()
        return None
    talk.session_id = attached
    return reader, writer, attached


async def _try(
    connect: Connect, clock: Clock, read: ReadStore, talk: Talk, line: Line
) -> bool:
    reached = await _attached(connect, talk)
    if reached is None:
        return False
    reader, writer, attached = reached
    try:
        frame: Frame = {"type": "line", "id": line.native_id, "text": line.text}
        if not await write_frame(writer, frame):
            return False
        return await _read_until_done(reader, clock, read, talk, attached, line)
    finally:
        await write_frame(writer, {"type": "bye"})
        await _read_until_closed(reader, clock, talk, attached)
        writer.close()


async def _read_until_done(
    reader: asyncio.StreamReader,
    clock: Clock,
    read: ReadStore,
    talk: Talk,
    session_id: str,
    line: Line,
) -> bool:
    # The ack is waited for even when an earlier try saved the line, so
    # `taken` holds every line the inbox has.
    end = clock.monotonic() + TRY_S
    async with aclosing(_polled(reader, clock)) as polled:
        async for frame in polled:
            if frame is not None:
                _note(frame, talk, session_id)
            elif line.native_id in talk.taken and line_done(
                read(), session_id, line.native_id
            ):
                return True
            if clock.monotonic() >= end:
                return False
    return False


async def _read_until_closed(
    reader: asyncio.StreamReader, clock: Clock, talk: Talk, session_id: str
) -> None:
    end = clock.monotonic() + CLOSE_S
    async with aclosing(_polled(reader, clock)) as polled:
        async for frame in polled:
            if frame is not None:
                _note(frame, talk, session_id)
            if clock.monotonic() >= end:
                return


async def _polled(
    reader: asyncio.StreamReader, clock: Clock
) -> AsyncGenerator[Frame | None]:
    # Each frame, or None once a poll passes with none, until the service
    # closes. A read left waiting keeps its place in the stream.
    reading = asyncio.ensure_future(read_frame(reader))
    try:
        while True:
            waiting = asyncio.ensure_future(clock.sleep(POLL_S))
            await asyncio.wait({reading, waiting}, return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
            if not reading.done():
                yield None
                continue
            frame = reading.result()
            if frame is None:
                return
            yield frame
            reading = asyncio.ensure_future(read_frame(reader))
    finally:
        reading.cancel()


def _note(frame: Frame, talk: Talk, session_id: str) -> None:
    acked = frame.get("id")
    if frame.get("type") == "ack" and isinstance(acked, str):
        if acked not in talk.taken:
            talk.taken.append(acked)
    elif frame.get("type") == "show":
        shown = _shown(session_id, frame)
        if shown is not None:
            talk.shown.append(shown)


def _shown(session_id: str, frame: dict[str, JsonValue]) -> Outbound | None:
    kind = frame.get("kind")
    text = frame.get("text")
    again = frame.get("maybe_duplicate")
    if kind not in _KINDS or not isinstance(text, str) or not isinstance(again, bool):
        return None
    return Outbound(
        # A frame holds no row's id: the service keeps it.
        out_id="",
        session_id=session_id,
        kind=kind,
        text=text,
        maybe_duplicate=again,
    )
