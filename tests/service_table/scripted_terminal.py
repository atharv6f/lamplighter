"""You at the terminal, as the service table makes you up: you undo a run.

When there is a run you want undone, you ask for its undo on the owner
link at each start and every ten minutes after, as `lamplighter undo`
does, and say yes to the plan shown, until an undo ends. You undo through
the link's own connections in memory, as the apps do.

The socket parts below are the old terminal chat's, which the trial's
scripts still speak until they move to the link.
"""

import asyncio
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
# What you note when the plan shows nothing left to undo.
NOTHING_LEFT = "Nothing is left to undo."


@dataclass
class TerminalYou:
    """You at the terminal through every process of a run.

    `to_undo` gives the session and run you want undone now, if any, and
    `undo_ended` holds the text of each undo's end you were given: what
    was put back, or that the plan showed nothing left to undo.
    `undo_asks` counts the yeses you sent, each with its own request id.
    """

    to_undo: Callable[[], tuple[str, int] | None]
    undo_ended: list[str] = field(default_factory=list[str])
    undo_asks: int = 0


def at_socket(path: Path) -> Connect:
    """Connect to the service's socket file at `path`."""

    async def connect() -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        return await asyncio.open_unix_connection(path, limit=MAX_LINE_BYTES)

    return connect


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
