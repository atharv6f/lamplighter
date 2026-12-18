"""The trial's chat on the owner link, for a script: each line sent until its run ends.

The script talks to the service as `lamplighter chat` does: it says hello,
opens a watch, and sends its first made-up line with `session.start` and
each later one with `session.send`, with the line's id as the request id.
The service answers a request sent again with the same id as it did the
first time, so a line is saved once however often it is sent.

Each reply or notice the watch brings in the chat's session, or in a
sub-run's child of it, is noted as shown, and its receipt is sent with
`delivery.shown`, as a client that draws it does. On the Mac that receipt
is what marks a reply sent. A line is done once the store says the run
it started has ended and nothing of its session is left to send.

A try that the service ends first, because the trial was killed or was
down, or that waits too long, is made again after 10 seconds. The talk
keeps the place its watch reached and the receipts still owed, so the
next try misses nothing and owes nothing twice. The text of a line stays
in memory.
"""

import asyncio
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Protocol

from lamplighter.app.link_chat_lines import reply_text
from lamplighter.core import MAC_CHANNEL
from lamplighter.ports import (
    Clock,
    Outbound,
    inbound_event_id,
    owner_wire,
    session_id_for,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import (
    OwnerLink,
    Refusal,
    StreamMessage,
    WatchStream,
)
from lamplighter.ports.owner_records import (
    ClientInfo,
    DeliveryShownParams,
    ItemChange,
    LinkHelloParams,
    PermissionMode,
    ReplyItem,
    SessionChange,
    SessionGetParams,
    SessionGetReturns,
    SessionSendParams,
    SessionStartParams,
    WatchCaughtUpParams,
    WatchChangesParams,
)
from tests.invariants import Saved, of

# The channel a line typed on the link is saved on.
CHANNEL = MAC_CHANNEL
RESEND_S = 10.0
MOST_SENDS = 30
# How long one try waits for its run to end: a local model's run of a few
# tool calls ends well inside it.
TRY_S = 300.0
# How often a try reads the store while the watch brings nothing.
POLL_S = 1.0
# A row still to be sent, or being sent.
_UNSENT = ("pending", "sending")
_HELLO = LinkHelloParams(
    protocols=(1,), client=ClientInfo(name="trial script", version="1")
)


@dataclass(frozen=True, slots=True)
class Line:
    """One made-up line, with the id it keeps on every try."""

    native_id: str
    text: str


@dataclass
class Talk:
    """The mode one of the script's sessions starts in, and what it saw there.

    `session_id` is None until the first line is sent. `taken` is each line
    id the service took, once, and `shown` each reply or notice the watch
    brought, in order, a second showing marked. The rest is the talk's own
    keeping across tries: `after_pos` is the newest place its watch
    applied, `drawn` each row it noted, `owed` each receipt the service has
    not answered yet, and `parents` each session's parent, as far as known.
    `mode` is the mode its session starts in, None for the owner's default.
    """

    session_id: str | None = None
    taken: list[str] = field(default_factory=list[str])
    shown: list[Outbound] = field(default_factory=list[Outbound])
    after_pos: int | None = None
    drawn: set[str] = field(default_factory=set[str])
    owed: list[str] = field(default_factory=list[str])
    parents: dict[str, str | None] = field(default_factory=dict[str, str | None])
    mode: PermissionMode | None = None


class Connection(OwnerLink, Protocol):
    """One connection to the owner link, which the script ends itself."""

    async def close(self) -> None:
        """End the connection and its watch."""
        ...


# A new connection to the service each time, opened at its first call.
type Connect = Callable[[], Connection]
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
        if await _try(connect(), clock, read, talk, line):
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
    each poll that brings nothing. The chat ends once every line it sent
    is taken into its session and the session has no run open and nothing
    left to send, or after `most_s`, or when the connection ends. It gives
    the lines sent; the caller reads from `talk` and the store how far it
    got.
    """
    link = connect()
    try:
        stream = await _opened(link, talk)
        if stream is None:
            return []
        sent: list[Line] = []
        if await _typed(link, talk, first, sent):
            await _converse(link, stream, clock, read, talk, next_line, most_s, sent)
        return sent
    finally:
        await link.close()


async def _converse(
    link: OwnerLink,
    stream: WatchStream,
    clock: Clock,
    read: ReadStore,
    talk: Talk,
    next_line: NextLine,
    most_s: float,
    sent: list[Line],
) -> None:
    session_id = talk.session_id
    assert session_id is not None, "a chat converses once its first line is sent"
    end = clock.monotonic() + most_s
    async with aclosing(_polled(stream, clock)) as polled:
        async for message in polled:
            if message is not None:
                if not await _applied(link, talk, message):
                    return
                continue
            saved = read()
            line = next_line(saved, session_id, sent)
            if line is not None and not await _typed(link, talk, line, sent):
                return
            if line is None and chat_quiet(saved, session_id, sent, talk):
                return
            if clock.monotonic() >= end:
                return


def chat_quiet(saved: Saved, session_id: str, sent: Sequence[Line], talk: Talk) -> bool:
    """Say whether every line sent is taken into the session, with no run open.

    A line is taken once the service answered its act and its inbox row
    names the session, as a message, an answer or one used up. Nothing of
    the session may be left to send.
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
    return starts == len(of(events, "run_end")) and not _unsent(saved, session_id)


def line_done(saved: Saved, session_id: str, native_id: str) -> bool:
    """Say whether a line's run has ended, with no row of its session left to send.

    A reply on the Mac is marked sent only by a receipt, which this client
    sends once it has noted the reply, so a sent reply is one already noted.
    """
    events = saved.events.get(session_id, ())
    cause = inbound_event_id(CHANNEL, native_id)
    started = [e.seq for e in of(events, "run_started") if e.cause == cause]
    if not started:
        return False
    ended = any(e.seq > started[0] for e in of(events, "run_end"))
    return ended and not _unsent(saved, session_id)


def _unsent(saved: Saved, session_id: str) -> bool:
    return any(
        row.out.session_id == session_id and row.state in _UNSENT
        for row in saved.outbox
    )


async def _try(
    link: Connection, clock: Clock, read: ReadStore, talk: Talk, line: Line
) -> bool:
    try:
        stream = await _opened(link, talk)
        if stream is None:
            return False
        # A line the service took is not sent again: this try only reads on.
        if line.native_id not in talk.taken and not await _typed(link, talk, line, []):
            return False
        return await _read_until_done(link, stream, clock, read, talk, line)
    finally:
        await link.close()


async def _opened(link: OwnerLink, talk: Talk) -> WatchStream | None:
    # The watch's stream once the service took the connection, with every
    # receipt still owed sent, or None when it did not.
    if isinstance(await link.hello(_HELLO), Refusal):
        return None
    watch = await link.watch(talk.after_pos)
    if isinstance(watch, Refusal):
        return None
    if talk.after_pos is None or watch.snapshot.start_over:
        # A first watch starts from now, as nothing of the talk came before.
        # A place the service no longer has is lost: a reply in that gap is
        # never noted, and the checker names it.
        talk.after_pos = watch.snapshot.head_pos
    if not await _receipts_owed(link, talk):
        return None
    return watch.stream


async def _typed(link: OwnerLink, talk: Talk, line: Line, sent: list[Line]) -> bool:
    # Send one line: until one is taken, the line starts the talk's
    # session, named by its request id, so a start sent again after a cut
    # names the same one. False when the service did not take it on this
    # connection.
    if not talk.taken:
        talk.session_id = session_id_for(CHANNEL, line.native_id)
        start = SessionStartParams(
            text=line.text, private=False, mode=talk.mode, request_id=line.native_id
        )
        found = await link.act("session.start", owner_wire.to_wire(start))
    else:
        assert talk.session_id is not None, "a line taken named the session"
        send = SessionSendParams(
            session=talk.session_id, text=line.text, request_id=line.native_id
        )
        found = await link.act("session.send", owner_wire.to_wire(send))
    if isinstance(found, Refusal):
        return False
    if line.native_id not in talk.taken:
        talk.taken.append(line.native_id)
    sent.append(line)
    return True


async def _read_until_done(
    link: OwnerLink,
    stream: WatchStream,
    clock: Clock,
    read: ReadStore,
    talk: Talk,
    line: Line,
) -> bool:
    end = clock.monotonic() + TRY_S
    session_id = talk.session_id
    assert session_id is not None, "a line is read for once it was sent"
    async with aclosing(_polled(stream, clock)) as polled:
        async for message in polled:
            if message is not None:
                if not await _applied(link, talk, message):
                    return False
            elif line_done(read(), session_id, line.native_id):
                return True
            if clock.monotonic() >= end:
                return False
    return False


async def _polled(
    stream: WatchStream, clock: Clock
) -> AsyncGenerator[StreamMessage | None]:
    # Each message, or None once a poll passes with none, until the stream
    # ends. A read left waiting keeps its place in the stream.
    reading = asyncio.ensure_future(stream.next())
    try:
        while True:
            waiting = asyncio.ensure_future(clock.sleep(POLL_S))
            await asyncio.wait({reading, waiting}, return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
            if not reading.done():
                yield None
                continue
            message = reading.result()
            if message is None:
                return
            yield message
            reading = asyncio.ensure_future(stream.next())
    finally:
        reading.cancel()


async def _applied(link: OwnerLink, talk: Talk, message: StreamMessage) -> bool:
    # Apply one message of the stream. False once the connection has ended.
    if isinstance(message, WatchCaughtUpParams):
        talk.after_pos = max(talk.after_pos or 0, message.pos)
        return True
    if not isinstance(message, WatchChangesParams):
        return True
    for change in message.changes:
        if isinstance(change, SessionChange):
            talk.parents[change.session.id] = change.session.parent
        elif (
            isinstance(change, ItemChange)
            and isinstance(change.item, ReplyItem)
            and not await _reply_seen(link, talk, change.session, change.item)
        ):
            return False
    # Only once all of it is applied, so a cut part way through has the
    # service send it again.
    talk.after_pos = max(talk.after_pos or 0, message.pos)
    return True


async def _reply_seen(
    link: OwnerLink, talk: Talk, session_id: str, item: ReplyItem
) -> bool:
    # Note a reply or notice of the talk's chat, once, and send its receipt.
    # A held one is never shown.
    if item.held or item.out_id is None or item.out_id in talk.drawn:
        return True
    root = await _root_of(link, talk, session_id)
    if root is None:
        return False
    if root != talk.session_id:
        return True
    talk.drawn.add(item.out_id)
    talk.shown.append(
        Outbound(
            out_id=item.out_id,
            session_id=session_id,
            kind=item.reply_kind,
            # Shown as the terminal shows it, with the footer under the words.
            text=reply_text(item),
            maybe_duplicate=item.maybe_repeat,
        )
    )
    talk.owed.append(item.out_id)
    return await _receipts_owed(link, talk)


async def _root_of(link: OwnerLink, talk: Talk, session_id: str) -> str | None:
    # The session a sub-run's child answers to, read from the service for
    # a session no change named yet. A session the service does not give
    # is its own root. None once the connection has ended.
    while True:
        if session_id == talk.session_id:
            return session_id
        if session_id not in talk.parents:
            parent = await _parent_read(link, session_id)
            if isinstance(parent, Refusal):
                return None
            talk.parents[session_id] = parent
        parent = talk.parents[session_id]
        if parent is None:
            return session_id
        session_id = parent


async def _parent_read(link: OwnerLink, session_id: str) -> str | None | Refusal:
    asked = owner_wire.to_wire(SessionGetParams(session=session_id))
    found = await link.read("session.get", asked)
    if isinstance(found, Refusal):
        # A session the service does not give is no part of the talk's chat.
        return None if found.reason == "no_such" else found
    read = owner_wire.read_result(SessionGetReturns, found)
    assert isinstance(read, SessionGetReturns), read
    return read.session.parent


async def _receipts_owed(link: OwnerLink, talk: Talk) -> bool:
    # Each receipt not answered yet, in the order noted, each with the same
    # request id at every send. False once the connection has ended.
    while talk.owed:
        out_id = talk.owed[0]
        params = DeliveryShownParams(out_id=out_id, request_id=f"shown-{out_id}")
        found: JsonObject | Refusal = await link.act(
            "delivery.shown", owner_wire.to_wire(params)
        )
        if isinstance(found, Refusal):
            return False
        talk.owed.pop(0)
    return True
