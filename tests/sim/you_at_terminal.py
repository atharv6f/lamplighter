"""You at the terminal through a stretch: you type your lines at their times and answer.

You open a chat on a session of your own at each start of the service,
every ten minutes after, and at each time a line of yours is due, as you
would with `lamplighter chat`. In it you type each line that is due, in
order, and wait for its ack, then read what is shown until a minute
passes with nothing new, and leave, reading what is shown until the
service ends the chat. A line whose ack you did not get,
because the service stopped or was killed first, you type again at your
next chat with the same id, which the inbox's key makes a no-op when the
first was saved. Then, for each job's session that the `attached` frame
says has a result waiting, and each session you have a line due in, you
attach to it, do the same, and leave, as with `lamplighter chat --session`.

Each question shown is handed to `asked`, which gives the lines you type
for it: at once, later, or none.

When the service dies, your chat reads what it wrote before it died, as
`lamplighter chat` reads a socket to its end: `read_left` does so, since
a death stops the loop your terminal runs in too.
"""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import cast

from lamplighter.app.safe_mode import SAFE_NOTICE
from lamplighter.app.socket_client import write_frame
from lamplighter.ports import Clock
from tests.service_table.scripted_terminal import (
    OPEN_EVERY_S,
    Connect,
    Frame,
    leave,
    next_frame,
    say_hello,
    waiting_sessions,
)
from tests.sim.memory_terminal import unread_lines


@dataclass(frozen=True, slots=True)
class Typed:
    """One thing you type: from when, in which session, and its frame.

    `session` is None for your own session. The frame is a `line`, with
    its id, or a `stop`.
    """

    at: datetime
    session: str | None
    frame: Frame


@dataclass
class YouAtTerminal:
    """You at the terminal through every process of a stretch.

    `to_type` holds what you have yet to type, or to type again, oldest
    first. `shown` is told of each `show` frame and the session it came
    in. `asked` is given each question shown, with its session, and gives
    what you type for it. `session_id` is your own session, once the
    service has given it. `open_chat` is the reader of the chat you have
    open now, with its session.
    """

    to_type: list[Typed]
    shown: Callable[[str, Frame], None]
    asked: Callable[[str, Frame], list[Typed]]
    session_id: str | None = None
    open_chat: tuple[asyncio.StreamReader, str] | None = None
    lines: int = 0
    typed: list[Typed] = field(default_factory=list[Typed])

    def line(self, at: datetime, session: str | None, text: str) -> Typed:
        """Give a new line of yours, with an id of its own."""
        self.lines += 1
        return Typed(
            at, session, {"type": "line", "id": f"line-{self.lines}", "text": text}
        )

    def add(self, typed: list[Typed]) -> None:
        """Keep more to type, in the order of their times."""
        self.to_type = sorted([*self.to_type, *typed], key=lambda each: each.at)


async def use_terminal(connect: Connect, clock: Clock, you: YouAtTerminal) -> None:
    """Open a chat at once, every ten minutes after and when a line is due."""
    # A chat of a process that ended is gone, with whatever it held.
    you.open_chat = None
    while True:
        await _open_chats(connect, clock, you)
        await clock.sleep(_until_next(clock, you))


def _until_next(clock: Clock, you: YouAtTerminal) -> float:
    # The seconds until your next chat: ten minutes, or less when a line
    # falls due before then. A line already due that a chat could not type,
    # as when the service is down, waits for the next chat.
    now = clock.now()
    later = [(each.at - now).total_seconds() for each in you.to_type if each.at > now]
    return min([OPEN_EVERY_S, *later])


async def _open_chats(connect: Connect, clock: Clock, you: YouAtTerminal) -> None:
    attached = await _attached(connect, you.session_id)
    if attached is None:
        return
    reader, writer, first = attached
    you.session_id = str(first["session"])
    you.open_chat = (reader, you.session_id)
    await _talk(reader, writer, clock, you, None)
    for frame in await leave(reader, writer, clock):
        _read(frame, you, str(you.session_id))
    you.open_chat = None
    others = waiting_sessions(first)
    others += [
        str(each.session)
        for each in _due(you, clock.now())
        if each.session is not None and each.session not in others
    ]
    for session_id in others:
        await _in_session(connect, clock, you, session_id)


async def _in_session(
    connect: Connect, clock: Clock, you: YouAtTerminal, session_id: str
) -> None:
    attached = await _attached(connect, session_id)
    if attached is None:
        return
    reader, writer, _ = attached
    you.open_chat = (reader, session_id)
    await _talk(reader, writer, clock, you, session_id)
    for frame in await leave(reader, writer, clock):
        _read(frame, you, session_id)
    you.open_chat = None


def read_left(you: YouAtTerminal) -> None:
    """Read what the service wrote to your open chat before it died, if one is open.

    Only what it showed is read: a line whose ack is left unread you type
    again at your next chat, as you would not know it was taken.
    """
    if you.open_chat is None:
        return
    reader, session_id = you.open_chat
    you.open_chat = None
    for line in unread_lines(reader):
        frame = json.loads(line)
        if isinstance(frame, dict):
            # JSON gives only text keys and JSON values.
            _read(cast(Frame, frame), you, session_id)


async def _attached(
    connect: Connect, session_id: str | None
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, Frame] | None:
    # A service in safe mode refuses every chat with its notice, and you
    # try again at your next chat, once you have resumed it. Any other
    # refusal is the service going wrong.
    reached = await say_hello(connect, session_id)
    if reached is None:
        return None
    reader, writer, first = reached
    if first == {"type": "refused", "text": SAFE_NOTICE}:
        writer.close()
        return None
    assert first.get("type") == "attached", f"the service refused you: {first}"
    return reader, writer, first


def _due(you: YouAtTerminal, now: datetime) -> list[Typed]:
    return [each for each in you.to_type if each.at <= now]


async def _talk(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    clock: Clock,
    you: YouAtTerminal,
    session: str | None,
) -> None:
    # Type what is due in this session, and read what is shown, until a
    # minute passes with nothing new. An answer to a question shown is due
    # at once, so it is typed in the same chat, unless the question is
    # read as you leave: then at your next chat. The session is None for
    # your own.
    shown_in = session or str(you.session_id)
    while True:
        due = [each for each in _due(you, clock.now()) if each.session == session]
        if due:
            if not await _typed(reader, writer, clock, you, due[0], shown_in):
                return
            continue
        frame = await next_frame(reader, clock)
        if frame is None:
            return
        _read(frame, you, shown_in)


async def _typed(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    clock: Clock,
    you: YouAtTerminal,
    typed: Typed,
    shown_in: str,
) -> bool:
    # Type one thing and, for a line, wait for its ack. Say whether it was
    # taken. A stop has no ack: once written, it is typed.
    if not await write_frame(writer, typed.frame):
        return False
    if typed.frame["type"] == "line":
        while (frame := await next_frame(reader, clock)) is not None:
            if frame == {"type": "ack", "id": typed.frame["id"]}:
                break
            _read(frame, you, shown_in)
        else:
            return False
    you.to_type.remove(typed)
    you.typed.append(typed)
    return True


def _read(frame: Frame, you: YouAtTerminal, session_id: str) -> None:
    if frame.get("type") != "show":
        return
    you.shown(session_id, frame)
    if frame.get("kind") == "approval_request":
        you.add(you.asked(session_id, frame))
