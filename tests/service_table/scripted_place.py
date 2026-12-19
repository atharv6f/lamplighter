"""You naming your chat and moving it in the app, while its question is open.

At each start of the service the app connects, says hello, and opens its
watch after the newest place it applied, which it keeps across the
service's kills, as the app keeps it on disk, or from the log's start
before it applied any, so it never misses the chat. The first chat it sees
is yours. When it sees the chat ask you a question, it names the chat, moves
it to the Mac, then back to the phone, and only then do you answer the
question. Each act is sent once, and again with the same request id at the
next start when a kill cut off its answer.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from lamplighter.ports import owner_wire
from lamplighter.ports.owner_link import (
    NewConnection,
    OwnerLink,
    Refusal,
    Watch,
)
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    Place,
    Session,
    SessionChange,
    SessionMoveReturns,
    SessionRenameReturns,
    WatchChangesParams,
)

# The name you give your chat.
NAME = "Trip plan"
# The places you move it to, in order: away from the phone and back.
PLACES: tuple[Place, ...] = ("mac", "phone")


@dataclass
class PlaceChanger:
    """You in the app, through every process of a run.

    `chat` is the session you name and move, once seen, and `pos` the
    newest place applied. `asking` says you have seen it ask you a
    question. `named` says the service answered the name, and `moved`
    holds each place it answered a move to. `wrong` holds each way the
    service did what the contract does not say.
    """

    chat: str | None = None
    pos: int | None = None
    asking: bool = False
    named: bool = False
    moved: list[Place] = field(default_factory=list[Place])
    wrong: list[str] = field(default_factory=list[str])

    @property
    def done(self) -> bool:
        """Say whether the service answered the name and both moves."""
        return self.named and len(self.moved) == len(PLACES)


async def change_place(
    connect: NewConnection, you: PlaceChanger, changed: Callable[[], None]
) -> None:
    """Name and move your chat once it asks, until the connection ends with the process.

    `changed` is called once the last move is answered: you answer the
    question only then.
    """
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    watch = await connection.watch(you.pos or 0)
    if isinstance(watch, Refusal):
        you.wrong.append(f"the watch was refused: {watch.reason}")
        return
    asking = asyncio.Event()
    reading = asyncio.ensure_future(_read_changes(watch, you, asking))
    waiting = asyncio.ensure_future(asking.wait())
    try:
        await asyncio.wait((reading, waiting), return_when=asyncio.FIRST_COMPLETED)
        if you.asking and not you.done and await _changed(connection, you):
            changed()
    finally:
        reading.cancel()
        waiting.cancel()


async def _read_changes(watch: Watch, you: PlaceChanger, asking: asyncio.Event) -> None:
    # Your chat as each change shows it, until the connection ends.
    for question in watch.snapshot.questions:
        _seen_asking(you, question.session, asking)
    while True:
        message = await watch.stream.next()
        if message is None:
            return
        if isinstance(message, WatchChangesParams):
            for change in message.changes:
                if isinstance(change, SessionChange):
                    _seen(you, change.session, asking)
            you.pos = message.pos


def _seen(you: PlaceChanger, session: Session, asking: asyncio.Event) -> None:
    # Your chat is the first session seen with no parent.
    if you.chat is None and session.parent is None:
        you.chat = session.id
    if session.question is not None:
        _seen_asking(you, session.id, asking)


def _seen_asking(you: PlaceChanger, session_id: str, asking: asyncio.Event) -> None:
    if session_id == you.chat:
        you.asking = True
        asking.set()


async def _changed(connection: OwnerLink, you: PlaceChanger) -> bool:
    # The name, then each move not yet answered, in order. False once the
    # connection has ended with an act still owed.
    if not you.named:
        found = await connection.act(
            "session.rename",
            {"session": you.chat, "name": NAME, "request_id": "name-chat"},
        )
        if isinstance(found, Refusal):
            return _ended(you, found)
        named = owner_wire.read_result(SessionRenameReturns, found)
        assert isinstance(named, SessionRenameReturns), named
        you.named = True
    for place in PLACES[len(you.moved) :]:
        found = await connection.act(
            "session.move",
            {"session": you.chat, "to": place, "request_id": f"move-to-{place}"},
        )
        if isinstance(found, Refusal):
            return _ended(you, found)
        moved = owner_wire.read_result(SessionMoveReturns, found)
        assert isinstance(moved, SessionMoveReturns), moved
        if moved.session.reply_place != place or moved.session.name != NAME:
            you.wrong.append(
                f"the move to {place} left the chat at {moved.session.reply_place},"
                f" named {moved.session.name!r}"
            )
        you.moved.append(place)
    return True


def _ended(you: PlaceChanger, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"refused with {refused.reason}")
    return False
