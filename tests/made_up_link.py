"""A made-up service on the owner link, in memory, for the trial scripts' tests.

It keeps what the trial's chat client reads of a real service: a hello it
takes or turns away, a watch whose stream replays every change after the
place the client names, acts that it notes and answers, and the parent of
each session it was told of. A test shows a reply into the stream, ends a
connection as a kill would, or gives the service's answer to each act.
What the client never reads, such as the hello's answer and the watch's
status, is left out.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from lamplighter.core.reply_footer import split_footer
from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import (
    Refusal,
    StreamMessage,
    Watch,
    connection_ended,
    refusal,
)
from lamplighter.ports.owner_records import (
    ItemChange,
    LinkHelloParams,
    LinkHelloReturns,
    MarkedText,
    ReplyItem,
    ReplyKind,
    Session,
    SessionGetReturns,
    WatchChangesParams,
    WatchOpenReturns,
)

AT = "2026-11-26T07:30:00.000Z"
# What the service does with one act on one connection: its answer, or
# None for the usual one, an act noted and answered.
type ActAnswer = Callable[
    ["MadeUpConnection", str, JsonObject], JsonObject | Refusal | None
]


@dataclass
class MadeUpLink:
    """One service, for every connection a test's client opens.

    `refuse_hellos` is how many hellos to turn away first. `answer` gives
    the service's answer to an act, or None for the usual one. `acts` is
    each act that reached the service, as its call and request id, a
    repeat included; `receipts` each receipt's out id; `hellos` how many
    hellos came, and `closes` how many connections the client closed.
    `parents` is each session `session.get` gives, with its parent.
    """

    refuse_hellos: int = 0
    answer: ActAnswer = lambda connection, call, params: None
    acts: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    receipts: list[str] = field(default_factory=list[str])
    hellos: int = 0
    closes: int = 0
    parents: dict[str, str | None] = field(default_factory=dict[str, str | None])
    watched_from: list[int | None] = field(default_factory=list[int | None])
    _changes: list[WatchChangesParams] = field(default_factory=list[WatchChangesParams])
    _open: list["MadeUpConnection"] = field(default_factory=list["MadeUpConnection"])

    def connect(self) -> "MadeUpConnection":
        """Give a new connection, as the script's connect does."""
        return MadeUpConnection(self)

    def lines(self) -> list[str]:
        """Give the request id of each start or send that came, in order."""
        return [request for call, request in self.acts if call.startswith("session.")]

    def show(
        self,
        session_id: str,
        text: str,
        out_id: str,
        kind: ReplyKind = "reply",
        maybe_repeat: bool = False,
        held: bool = False,
    ) -> None:
        """Bring a reply to every open watch, as the stream would.

        A footer under the text goes in its own field, as the service puts it.
        """
        words, footer = split_footer(text)
        item = ReplyItem(
            id=f"item-{out_id}",
            at=AT,
            reply_kind=kind,
            text=MarkedText(text=words, source="model", unseen=(), cut=False),
            footer=None
            if footer is None
            else MarkedText(text=footer, source="harness", unseen=(), cut=False),
            held=held,
            out_id=out_id,
            maybe_repeat=maybe_repeat,
        )
        change = WatchChangesParams(
            pos=len(self._changes) + 1,
            at=AT,
            changes=(ItemChange(session=session_id, item=item),),
        )
        self._changes.append(change)
        for connection in self._open:
            connection.arrived(change)

    def head(self) -> int:
        """Give the newest place of the stream."""
        return len(self._changes)

    def after(self, pos: int | None) -> list[WatchChangesParams]:
        """Give every change after `pos`; none for a watch from now."""
        return [] if pos is None else self._changes[pos:]

    def opened(self, connection: "MadeUpConnection") -> None:
        """Note a connection whose watch is open."""
        self._open.append(connection)

    def closed(self, connection: "MadeUpConnection") -> None:
        """Forget a connection that ended."""
        if connection in self._open:
            self._open.remove(connection)


class MadeUpConnection:
    """One connection to the made-up service."""

    def __init__(self, link: MadeUpLink) -> None:
        """Connect to `link`."""
        self._link = link
        self._messages: asyncio.Queue[StreamMessage | None] = asyncio.Queue()
        self.ended = False

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        """Take the hello, or turn it away while the test says to."""
        del params
        self._link.hellos += 1
        if self._link.refuse_hellos > 0:
            self._link.refuse_hellos -= 1
            return refusal("not_ready", "Made up: the service is starting.")
        # The client reads nothing of the answer.
        return cast(Any, None)

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Give `session.get` for a session the test named."""
        if self.ended:
            return connection_ended()
        assert call == "session.get", call
        session_id = str(params["session"])
        if session_id not in self._link.parents:
            return refusal("no_such", "Made up: no such session.")
        found = SessionGetReturns(
            session=_session(session_id, self._link.parents), at_pos=self._link.head()
        )
        return cast(JsonObject, owner_wire.to_wire(found))

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        """Note the act, and give the service's answer."""
        if self.ended:
            return connection_ended()
        self._link.acts.append((call, str(params.get("request_id"))))
        found = self._link.answer(self, call, params)
        if found is not None:
            return found
        if call == "delivery.shown":
            self._link.receipts.append(str(params["out_id"]))
        return {"kept": False}

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        """Open the watch, with every change after `after_pos` queued first."""
        if self.ended:
            return connection_ended()
        self._link.watched_from.append(after_pos)
        for change in self._link.after(after_pos):
            self._messages.put_nowait(change)
        self._link.opened(self)
        snapshot = WatchOpenReturns(
            head_pos=self._link.head(),
            start_over=False,
            # The client reads none of these.
            status=cast(Any, None),
            questions=(),
            attention=(),
            waiting=(),
            revs={},
        )
        return Watch(snapshot=snapshot, stream=_Stream(self._messages))

    def arrived(self, change: WatchChangesParams) -> None:
        """Queue a change for this connection's watch."""
        self._messages.put_nowait(change)

    def end(self) -> None:
        """End the connection, as a kill of the service does."""
        self.ended = True
        self._link.closed(self)
        self._messages.put_nowait(None)

    async def close(self) -> None:
        """End the connection from the client's side."""
        self._link.closes += 1
        if not self.ended:
            self.end()


class _Stream:
    def __init__(self, messages: asyncio.Queue[StreamMessage | None]) -> None:
        self._messages = messages
        self._closed = False

    async def next(self) -> StreamMessage | None:
        if self._closed:
            return None
        message = await self._messages.get()
        if message is None:
            self._closed = True
        return message

    async def close(self) -> None:
        self._closed = True


def _session(session_id: str, parents: dict[str, str | None]) -> Session:
    return Session(
        id=session_id,
        session_kind="chat" if parents[session_id] is None else "helper",
        began_on="mac",
        reply_place="mac",
        private=False,
        read_outside=False,
        mode="ask",
        parent=parents[session_id],
        started_at=AT,
        last_at=AT,
        state="idle",
    )
