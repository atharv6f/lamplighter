"""An app on the Mac at the owner link, as the service table makes it up.

At each start of the service the app connects, says hello, opens its
watch, then reads the notices already saved. It draws each notice it has
not drawn yet, and says so with `delivery.shown`, as the app does for
every message it shows that carries an out id. It keeps the out ids it has
drawn, and the receipts answered, across the service's kills, as the app
keeps them on disk. A receipt whose answer a kill cut off is sent again,
with the same request id, at the next start.

It reaches the service through the link's own connections in memory, so
it needs no socket.
"""

from dataclasses import dataclass, field

from lamplighter.ports import owner_wire
from lamplighter.ports.owner_link import NewConnection, OwnerLink, Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    LinkHelloReturns,
    NoticeChange,
    NoticeListReturns,
    WatchChangesParams,
)


@dataclass
class LinkClient:
    """One app on the Mac, through every process of a run.

    `drawn` holds each out id it has drawn, in the order it drew them,
    `answered` each one whose receipt the service answered, and `wrong`
    each way it met the service doing what the contract does not say.
    """

    name: str
    drawn: list[str] = field(default_factory=list[str])
    answered: set[str] = field(default_factory=set[str])
    wrong: list[str] = field(default_factory=list[str])

    def request_id(self, out_id: str) -> str:
        """Give the id of this app's receipt for `out_id`, the same at each send."""
        return f"{self.name}-shown-{out_id}"


async def use_link(connect: NewConnection, you: LinkClient) -> None:
    """Show every notice, and say so, until the connection ends with the process."""
    connection = connect()
    hello = await connection.hello(
        LinkHelloParams(protocols=(1,), client=ClientInfo(name=you.name, version="1"))
    )
    if not isinstance(hello, LinkHelloReturns):
        you.wrong.append(f"{you.name}: hello was refused: {hello.reason}")
        return
    # The watch opens first, so a notice saved while the list is read
    # still comes on the stream.
    watch = await connection.watch(None)
    if isinstance(watch, Refusal):
        you.wrong.append(f"{you.name}: the watch was refused: {watch.reason}")
        return
    if not await _listed_drawn(connection, you):
        return
    while True:
        message = await watch.stream.next()
        if message is None:
            return
        if not isinstance(message, WatchChangesParams):
            continue
        notices = [c.notice for c in message.changes if isinstance(c, NoticeChange)]
        if not await _all_drawn(connection, you, [n.out_id for n in notices]):
            return


async def _listed_drawn(connection: OwnerLink, you: LinkClient) -> bool:
    # Every page of the saved notices, and a receipt still owed from the
    # last process. False once the connection has ended.
    if not await _all_drawn(connection, you, list(you.drawn)):
        return False
    cursor: str | None = None
    while True:
        params = {} if cursor is None else {"cursor": cursor}
        found = await connection.read("notice.list", params)
        if isinstance(found, Refusal):
            return _ended(you, found)
        page = owner_wire.read_result(NoticeListReturns, found)
        assert isinstance(page, NoticeListReturns), page
        if not await _all_drawn(connection, you, [n.out_id for n in page.notices]):
            return False
        if page.next is None:
            return True
        cursor = page.next


async def _all_drawn(
    connection: OwnerLink, you: LinkClient, out_ids: list[str | None]
) -> bool:
    # Each in turn, as the app draws them. A notice with no out id has no
    # receipt to give.
    for out_id in out_ids:
        if out_id is not None and not await _drawn(connection, you, out_id):
            return False
    return True


async def _drawn(connection: OwnerLink, you: LinkClient, out_id: str) -> bool:
    # Says the notice was shown, once its answer comes. False once the
    # connection has ended, with the receipt still owed.
    if out_id in you.answered:
        return True
    if out_id not in you.drawn:
        you.drawn.append(out_id)
    found = await connection.act(
        "delivery.shown", {"out_id": out_id, "request_id": you.request_id(out_id)}
    )
    if isinstance(found, Refusal):
        return _ended(you, found)
    you.answered.add(out_id)
    return True


def _ended(you: LinkClient, refused: Refusal) -> bool:
    # A connection the process's end cut is not wrong: the app tries again
    # at the next start. Any other refusal is.
    if refused.reason != "not_ready" or refused.effect != "unknown":
        you.wrong.append(f"{you.name}: refused with {refused.reason}")
    return False
