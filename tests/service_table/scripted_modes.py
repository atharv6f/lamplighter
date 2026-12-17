"""You tightening a session's mode in the app, while its run is at work.

At each start of the service the app connects, says hello, and opens its
watch after the newest place it applied, which it keeps across the
service's kills, as the app keeps it on disk. The first chat it sees is
yours. When it sees a helper that chat started, it moves the chat to
`ask`. When it sees the chat ask you a question, it moves the chat to
`read_only`, and only then do you answer the question. Each move is sent
once, and again with the same request id at the next start when a kill cut
off its answer.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from lamplighter.ports import owner_wire
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    PermissionMode,
    Session,
    SessionChange,
    SessionSetModeReturns,
    WatchChangesParams,
)

# The two moves, in the order you make them.
MOVES: tuple[PermissionMode, ...] = ("ask", "read_only")


@dataclass
class ModeChanger:
    """You in the app, through every process of a run.

    `chat` is the session you tighten, once seen, and `pos` the newest
    place applied. `due` holds each move whose time has come, and
    `answered` each one the service answered. `wrong` holds each way the
    service did what the contract does not say.
    """

    chat: str | None = None
    pos: int | None = None
    due: list[PermissionMode] = field(default_factory=list[PermissionMode])
    answered: list[PermissionMode] = field(default_factory=list[PermissionMode])
    wrong: list[str] = field(default_factory=list[str])

    @property
    def read_only(self) -> bool:
        """Say whether the service answered the move to `read_only`."""
        return "read_only" in self.answered


async def change_modes(
    connect: NewConnection, you: ModeChanger, tightened: Callable[[], None]
) -> None:
    """Make each move as its time comes, until the connection ends with the process.

    `tightened` is called once the move to `read_only` is answered: you
    answer the question only then.
    """
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"hello was refused: {hello.reason}")
        return
    watch = await connection.watch(you.pos)
    if isinstance(watch, Refusal):
        you.wrong.append(f"the watch was refused: {watch.reason}")
        return
    for question in watch.snapshot.questions:
        _seen_asking(you, question.session)
    while await _moved(connection, you, tightened):
        message = await watch.stream.next()
        if message is None:
            return
        if isinstance(message, WatchChangesParams):
            for change in message.changes:
                if isinstance(change, SessionChange):
                    _seen(you, change.session)
            you.pos = message.pos


def _seen(you: ModeChanger, session: Session) -> None:
    # Your chat is the one session with no parent: the first seen, or the
    # parent of the first helper seen, since a watch opened with no place
    # starts at the newest event and a kill may have cut the app off before
    # it saw the chat. A helper of it makes the move to `ask` due, and a
    # question in it the move to `read_only`.
    if you.chat is None:
        you.chat = session.id if session.parent is None else session.parent
    if session.parent == you.chat:
        _due(you, "ask")
    if session.question is not None:
        _seen_asking(you, session.id)


def _seen_asking(you: ModeChanger, session_id: str) -> None:
    if session_id == you.chat:
        _due(you, "read_only")


def _due(you: ModeChanger, mode: PermissionMode) -> None:
    if mode not in you.due:
        you.due.append(mode)


async def _moved(
    connection: OwnerLink, you: ModeChanger, tightened: Callable[[], None]
) -> bool:
    # Each due move not yet answered, in order. False once the connection
    # has ended with a move still owed.
    for mode in MOVES:
        if mode not in you.due or mode in you.answered:
            continue
        found = await connection.act(
            "session.set_mode",
            {"session": you.chat, "mode": mode, "request_id": f"tighten-to-{mode}"},
        )
        if isinstance(found, Refusal):
            return _ended(you, found)
        moved = owner_wire.read_result(SessionSetModeReturns, found)
        assert isinstance(moved, SessionSetModeReturns), moved
        if moved.session.mode != mode:
            you.wrong.append(f"the move to {mode} left the chat {moved.session.mode}")
        you.answered.append(mode)
        if mode == "read_only":
            tightened()
    return True


def _ended(you: ModeChanger, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"refused with {refused.reason}")
    return False
