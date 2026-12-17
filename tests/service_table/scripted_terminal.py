"""You at a terminal chat on the service's socket, as the service table makes you up.

You open a chat on a session of your own at each start of the service,
and every ten minutes after, as you would with `lamplighter chat`. Your
session holds no lines: you open it to read the lines the `attached`
frame begins with. For each one that names a job's session with a
result waiting, you leave, attach to that session, read what it shows
until a minute passes with nothing new, and leave again, as you would
with `lamplighter chat --session`. That is how a private job's notice or
reply, which goes only to a terminal, is seen. When there is a run you
want undone, you ask for its undo on the owner link at each start and
every ten minutes after, as `lamplighter undo` does, and say yes to the
plan shown, until an undo ends.

You chat through `connect`: the real socket the service opens, so its
frames are the ones a chat in its own process reads, or the connection
in memory of `MemoryTerminals`, with the same frames. You undo through
the link's own connections in memory, as the apps do.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters.socket_terminal import MAX_LINE_BYTES, VERSION
from lamplighter.app.link_undo import UNDONE
from lamplighter.app.socket_client import read_frame, write_frame
from lamplighter.ports import Clock, JsonValue, owner_wire
from lamplighter.ports.owner_link import NewConnection, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    UndoApplyParams,
    UndoApplyReturns,
    UndoPlanParams,
    UndoPlanReturns,
)

type Frame = dict[str, JsonValue]
# Opens a connection to the service, or fails with an OSError when no
# service takes one.
type Connect = Callable[
    [], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]
]

OPEN_EVERY_S = 600.0
# How long you wait with nothing new shown before you leave a job's session.
READ_S = 60.0
# What you note when the plan shows nothing left to undo.
NOTHING_LEFT = "Nothing is left to undo."
_WAITING = re.compile(r"has a result waiting\. .* --session (\S+)\]$")


@dataclass
class TerminalYou:
    """You at the terminal through every process of a run.

    `session_id` is your own session, once the service has given it.
    `shown` is told of each `show` frame and the session it came in.
    `to_undo` gives the session and run you want undone now, if any, and
    `undo_ended` holds the text of each undo's end you were given: what
    was put back, or that the plan showed nothing left to undo.
    `undo_asks` counts the yeses you sent, each with its own request id.
    """

    shown: Callable[[str, Frame], None]
    to_undo: Callable[[], tuple[str, int] | None] = lambda: None
    session_id: str | None = None
    undo_ended: list[str] = field(default_factory=list[str])
    undo_asks: int = 0


def at_socket(path: Path) -> Connect:
    """Connect to the service's socket file at `path`."""

    async def connect() -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        return await asyncio.open_unix_connection(path, limit=MAX_LINE_BYTES)

    return connect


async def use_terminal(connect: Connect, clock: Clock, you: TerminalYou) -> None:
    """Open a chat at once and every ten minutes after, until the process ends."""
    while True:
        await _open_chat(connect, clock, you)
        await clock.sleep(OPEN_EVERY_S)


async def undo_at_terminal(
    owner_link: NewConnection, clock: Clock, you: TerminalYou
) -> None:
    """Ask for the undo you want, at once and every ten minutes after.

    This goes on until the process ends, and asks nothing while
    `to_undo` gives None.
    """
    while True:
        wanted = you.to_undo()
        if wanted is not None:
            await _undo(owner_link, you, *wanted)
        await clock.sleep(OPEN_EVERY_S)


async def _open_chat(connect: Connect, clock: Clock, you: TerminalYou) -> None:
    attached = await attach(connect, you.session_id)
    if attached is None:
        return
    reader, writer, first = attached
    own = you.session_id = str(first["session"])
    for frame in await leave(reader, writer, clock):
        _shown(you, own, frame)
    for session_id in waiting_sessions(first):
        await _read_session(connect, clock, you, session_id)


async def _read_session(
    connect: Connect, clock: Clock, you: TerminalYou, session_id: str
) -> None:
    attached = await attach(connect, session_id)
    if attached is None:
        return
    reader, writer, _ = attached
    while (frame := await next_frame(reader, clock)) is not None:
        _shown(you, session_id, frame)
    for frame in await leave(reader, writer, clock):
        _shown(you, session_id, frame)


def _shown(you: TerminalYou, session_id: str, frame: Frame) -> None:
    if frame.get("type") == "show":
        you.shown(session_id, frame)


async def attach(
    connect: Connect, session_id: str | None
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, Frame] | None:
    """Attach to `session_id`, or a new session for None, as a chat does.

    Gives the connection and its `attached` frame, or None when the service
    is not there or ends the connection first, as it does when it stops.
    """
    reached = await say_hello(connect, session_id)
    if reached is None:
        return None
    # Your own session and a job's are neither on Telegram nor attached
    # elsewhere, so a refusal is the service going wrong.
    assert reached[2].get("type") == "attached", (
        f"the service refused you: {reached[2]}"
    )
    return reached


async def say_hello(
    connect: Connect, session_id: str | None
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, Frame] | None:
    """Ask to attach to `session_id`, and give the service's first answer, whatever.

    Gives None when the service is not there or ends the connection first.
    """
    try:
        reader, writer = await connect()
    except OSError:
        return None
    hello: Frame = {
        "v": VERSION,
        "type": "hello",
        "session": session_id,
        "private": False,
    }
    first = await read_frame(reader) if await write_frame(writer, hello) else None
    if first is None:
        writer.close()
        return None
    return reader, writer, first


async def _undo(
    connect: NewConnection, you: TerminalYou, session_id: str, run: int
) -> None:
    # Ask the link for the run's plan and say yes to it, as `lamplighter
    # undo` does. A refusal, or the connection ending with the process,
    # you meet by asking again at your next chat. After a kill in an undo,
    # the next start finishes it, so your next ask finds nothing left to
    # undo, and that ends the undo too. One refusal that lasts, such as a
    # run still open, leaves the run's undo never ended.
    link = connect()
    hello = await link.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="terminal", version="1"))
    )
    if isinstance(hello, Refusal):
        return
    params = UndoPlanParams(session=session_id, run_number=run)
    found = await link.read("undo.plan", owner_wire.to_wire(params))
    if isinstance(found, Refusal):
        return
    planned = owner_wire.read_result(UndoPlanReturns, found)
    assert isinstance(planned, UndoPlanReturns), planned
    if not any(line.heading == "will_undo" for line in planned.plan.lines):
        you.undo_ended.append(NOTHING_LEFT)
        return
    you.undo_asks += 1
    go = UndoApplyParams(
        session=session_id,
        plan_hash=planned.plan.plan_hash,
        request_id=f"terminal-undo-{you.undo_asks}",
    )
    found = await link.act("undo.apply", owner_wire.to_wire(go))
    if isinstance(found, Refusal):
        return
    applied = owner_wire.read_result(UndoApplyReturns, found)
    assert isinstance(applied, UndoApplyReturns), applied
    you.undo_ended.append(
        UNDONE.format(undone=len(applied.undone), left=len(applied.left))
    )


def waiting_sessions(first: Frame) -> list[str]:
    """Give each job's session that the `attached` frame says has a result waiting."""
    lines = first.get("lines")
    assert isinstance(lines, list)
    found = (_WAITING.search(line) for line in lines if isinstance(line, str))
    return [match.group(1) for match in found if match is not None]


async def next_frame(reader: asyncio.StreamReader, clock: Clock) -> Frame | None:
    """Give the next frame, or None at the end or once a minute passes with none."""
    read = asyncio.ensure_future(read_frame(reader))
    quiet = asyncio.ensure_future(clock.sleep(READ_S))
    try:
        await asyncio.wait({read, quiet}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        quiet.cancel()
    if not read.done():
        read.cancel()
        return None
    return read.result()


async def leave(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, clock: Clock
) -> list[Frame]:
    """Say bye and read until the service ends the connection, as a chat does.

    Gives each frame read after the bye. The service counts a message as
    shown once it is written, so one written before it read the bye is
    shown too. Unlike a chat, which waits 10 seconds in all, this waits up
    to a minute for each frame: the service here always ends the chat at
    the bye, so the simulation cannot find a loss that only a slow service
    would cause.
    """
    await write_frame(writer, {"type": "bye"})
    frames: list[Frame] = []
    while (frame := await next_frame(reader, clock)) is not None:
        frames.append(frame)
    writer.close()
    return frames
