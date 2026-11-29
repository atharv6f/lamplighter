"""You at a terminal chat on the service's socket, as the service table makes you up.

You open a chat on a session of your own at each start of the service,
and every ten minutes after, as you would with `lamplighter chat`. Your
session holds no lines: you open it to read the lines the `attached`
frame begins with. For each one that names a job's session with a
result waiting, you leave, attach to that session, read what it shows
until a minute passes with nothing new, and leave again, as you would
with `lamplighter chat --session`. That is how a private job's notice or
reply, which goes only to a terminal, is seen.

The socket is the real one the service opens, so its frames are the
ones a chat in its own process reads.
"""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.socket_terminal import MAX_LINE_BYTES, VERSION
from lamplighter.app.socket_client import read_frame, write_frame
from lamplighter.ports import Clock, JsonValue

type Frame = dict[str, JsonValue]

OPEN_EVERY_S = 600.0
# How long you wait with nothing new shown before you leave a job's session.
READ_S = 60.0
_WAITING = re.compile(r"has a result waiting\. .* --session (\S+)\]$")


@dataclass
class TerminalYou:
    """You at the terminal through every process of a run.

    `session_id` is your own session, once the service has given it.
    `shown` is told of each `show` frame and the session it came in.
    """

    shown: Callable[[str, Frame], None]
    session_id: str | None = None


async def use_terminal(path: Path, clock: Clock, you: TerminalYou) -> None:
    """Open a chat at once and every ten minutes after, until the process ends."""
    while True:
        await _open_chat(path, clock, you)
        await clock.sleep(OPEN_EVERY_S)


async def _open_chat(path: Path, clock: Clock, you: TerminalYou) -> None:
    attached = await _attach(path, you.session_id)
    if attached is None:
        return
    _, writer, first = attached
    you.session_id = str(first["session"])
    await _leave(writer)
    for session_id in _waiting_sessions(first):
        await _read_session(path, clock, you, session_id)


async def _read_session(
    path: Path, clock: Clock, you: TerminalYou, session_id: str
) -> None:
    attached = await _attach(path, session_id)
    if attached is None:
        return
    reader, writer, _ = attached
    while (frame := await _next_frame(reader, clock)) is not None:
        if frame.get("type") == "show":
            you.shown(session_id, frame)
    await _leave(writer)


async def _attach(
    path: Path, session_id: str | None
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, Frame] | None:
    # The connection and its `attached` frame, or None when the service is
    # not there or ends the connection first, as it does when it stops.
    try:
        reader, writer = await asyncio.open_unix_connection(path, limit=MAX_LINE_BYTES)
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
    # Your own session and a job's are neither on Telegram nor attached
    # elsewhere, so a refusal is the service going wrong.
    assert first.get("type") == "attached", f"the service refused you: {first}"
    return reader, writer, first


def _waiting_sessions(first: Frame) -> list[str]:
    lines = first.get("lines")
    assert isinstance(lines, list)
    found = (_WAITING.search(line) for line in lines if isinstance(line, str))
    return [match.group(1) for match in found if match is not None]


async def _next_frame(reader: asyncio.StreamReader, clock: Clock) -> Frame | None:
    # The next frame, or None at the end of the connection or once a minute
    # has passed on the clock with none.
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


async def _leave(writer: asyncio.StreamWriter) -> None:
    await write_frame(writer, {"type": "bye"})
    writer.close()
