"""You deleting your chat in the app once it is idle, as the service table plays it.

At each start of the service the app connects, says hello, and opens its watch
after the newest place it applied, which it keeps across the service's kills,
as the app keeps it on disk, or from the log's start before it applied any, so
it never misses the chat. The first chat it sees is yours. Once that chat is
idle and has its newest place, the app deletes it, with the place it saw as the
one the chat must still be at. A delete whose answer a kill cut off is sent
again with the same request id at the next start. One the service refuses,
because the chat moved on or still had work open, such as its reply not yet
sent to the phone, is sent again under a new request id a few seconds later, as
you would press it again.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from lamplighter.ports import Clock, owner_wire
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal, Watch
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    Session,
    SessionChange,
    SessionDeleteReturns,
    WatchChangesParams,
)

# The refusals that say "not now": the chat moved on, had work open, or a
# turn went on past the delete's wait for quiet lanes.
_NOT_NOW = frozenset(
    {"changed_since_shown", "not_settled", "run_open", "work_going_on"}
)
# How long you wait before you press delete again.
AGAIN_S = 5.0


@dataclass
class ChatDeleter:
    """You in the app, through every process of a run.

    `before` is awaited once the chat is due to be deleted and before the delete
    is sent. `chat` is the chat you delete, once seen, `shown` it as you last
    saw it, and `pos` the newest place applied. `tries` counts the deletes the
    service refused, so each new try has a request id of its own. `deleted` is
    the delete's answer once the service gave it, and `wrong` each way the
    service did what the contract does not say.
    """

    before: Callable[[], Awaitable[None]]
    chat: str | None = None
    shown: Session | None = None
    pos: int | None = None
    tries: int = 0
    deleted: SessionDeleteReturns | None = None
    wrong: list[str] = field(default_factory=list[str])

    def request_id(self) -> str:
        """Give the request id of the delete now due, the same at each send."""
        return f"delete-chat-{self.tries}"


async def delete_chat(connect: NewConnection, clock: Clock, you: ChatDeleter) -> None:
    """Delete your chat once it is idle, until it is deleted or the process ends."""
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
    reading = asyncio.ensure_future(_read_changes(watch, you))
    try:
        while not reading.done() and you.deleted is None:
            if not await _deleted_when_due(connection, you):
                return
            await clock.sleep(AGAIN_S)
    finally:
        reading.cancel()


async def _read_changes(watch: Watch, you: ChatDeleter) -> None:
    # Your chat as each change shows it, until the connection ends.
    while True:
        message = await watch.stream.next()
        if message is None:
            return
        if isinstance(message, WatchChangesParams):
            for change in message.changes:
                if isinstance(change, SessionChange):
                    _seen(you, change.session)
            you.pos = message.pos


def _seen(you: ChatDeleter, session: Session) -> None:
    # Your chat is the first session seen with no parent. Once it is
    # deleted, a session of the same id is a new chat, which stays.
    if you.deleted is not None:
        return
    if you.chat is None and session.parent is None:
        you.chat = session.id
    if session.id == you.chat:
        you.shown = session


async def _deleted_when_due(connection: OwnerLink, you: ChatDeleter) -> bool:
    # The delete, when the chat is idle and not yet deleted. False once
    # the connection has ended with the delete still owed.
    shown = you.shown
    if you.deleted is not None or shown is None or shown.state != "idle":
        return True
    if shown.newest_pos is None:
        return True
    await you.before()
    found = await connection.act(
        "session.delete",
        {
            "session": shown.id,
            "expect": shown.newest_pos,
            "request_id": you.request_id(),
        },
    )
    if isinstance(found, Refusal):
        return _refused(you, found)
    deleted = owner_wire.read_result(SessionDeleteReturns, found)
    assert isinstance(deleted, SessionDeleteReturns), deleted
    you.deleted = deleted
    return True


def _refused(you: ChatDeleter, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. A chat not ready to go is tried again a little
    # later, under a new request id. Any other refusal is wrong.
    if refused.reason == "not_ready" and refused.effect == "unknown":
        return False
    if refused.reason in _NOT_NOW:
        you.tries += 1
        return True
    you.wrong.append(f"the delete was refused: {refused.reason}")
    return True
