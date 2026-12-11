"""The service's side of the terminal's socket: the peer check, frames and chats."""

import asyncio
import json
import os
import socket
import struct
import sys
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.owner_socket import OwnerConnection
from lamplighter.adapters.stream_lines import close_writer, read_line, within_bound
from lamplighter.ports import (
    Capabilities,
    Clock,
    DeliveryReceipt,
    Failure,
    IdSource,
    Inbound,
    JsonValue,
    Outbound,
    Sender,
    is_id,
    utc_text,
)
from lamplighter.ports.owner_link import FRAME_BYTES, NewConnection

SOCKET_FILE = "service.sock"
# macOS keeps a socket's path in a field of 104 bytes, the last one a zero.
MAX_PATH_BYTES = 103
# A line from a chat is at most what one read of the terminal gives.
MAX_LINE_BYTES = 65_536
VERSION = 1
# The same channel as a chat in its own process, so a session carries on
# whichever way the terminal reached it.
CHANNEL = "terminal"
_TERMINAL = Capabilities(buttons=False, edits=False, leaves_mac=False)
_SOURCE = "Channel/socket"
_STOP = "stop"
# The peer check of macOS: level 0 is SOL_LOCAL, option 1 is LOCAL_PEERCRED,
# and the answer is an `xucred` of 76 bytes whose version is 0.
_LOCAL_PEERCRED = (0, 1, 76)
_XUCRED = struct.Struct("=II")
_XUCRED_VERSION = 0
_UCRED = struct.Struct("=iII")


@dataclass(frozen=True)
class Hello:
    """A chat's first frame: the session to attach to, or None for a new one."""

    v: int
    session: str | None
    private: bool


@dataclass(frozen=True)
class StatusAsk:
    """A first frame that asks only for the status text."""

    v: int


@dataclass(frozen=True)
class UndoAsk:
    """A first frame that asks for the plan of an undo, as `lamplighter undo` names it.

    `run` and `effect` are None when not named. `all` asks for every path
    of each item, not only the first ones.
    """

    v: int
    session: str
    run: int | None
    and_later: bool
    effect: int | None
    all: bool


@dataclass(frozen=True)
class CodeAsk:
    """A first frame that asks for a coding chat on a new session.

    `repo` names a repository of your settings, and `base` a branch or a
    commit of it, or is None for its default branch. `private` keeps the
    session, and so its copy, on this Mac.
    """

    v: int
    repo: str
    base: str | None
    private: bool


@dataclass(frozen=True)
class ReviewAsk:
    """A first frame that asks for a review of a pull request, on a new session.

    `repo` names a repository of your settings and `pull` the number of a
    pull request of it, from 1. `base` is the branch the review is made
    against, or None for the repository's default branch.
    """

    v: int
    repo: str
    pull: int
    base: str | None


@dataclass(frozen=True)
class CodeOnAsk:
    """A first frame that asks for a coding chat, on a new session, in an existing copy.

    `workspace` names the copy, and `private` keeps the new session on this
    Mac.
    """

    v: int
    workspace: str
    private: bool


@dataclass(frozen=True)
class HoldersAsk:
    """A first frame that asks which session's open run holds each copy."""

    v: int


@dataclass(frozen=True)
class DiscardAsk:
    """A first frame that asks the service to discard the copy `workspace` names.

    `commit` and `problem` are those of the copy's newest save as you were
    shown it, both None when it had no save, so a copy saved again since
    is not discarded on a yes you gave before.
    """

    v: int
    workspace: str
    commit: str | None
    problem: str | None


type FirstFrame = (
    Hello
    | StatusAsk
    | UndoAsk
    | CodeAsk
    | ReviewAsk
    | CodeOnAsk
    | HoldersAsk
    | DiscardAsk
)

_UNDO_KEYS = {"v", "type", "session", "run", "and_later", "effect", "all"}
_CODE_KEYS = {"v", "type", "repo", "base", "private"}
_REVIEW_KEYS = {"v", "type", "repo", "pull", "base"}


def read_peer_uid(connected: socket.socket) -> int | None:
    """Give the user id of the process at the other end, or None if unreadable."""
    try:
        if sys.platform == "darwin":
            level, option, size = _LOCAL_PEERCRED
            raw = connected.getsockopt(level, option, size)
            version, uid = _XUCRED.unpack_from(raw)
            return uid if version == _XUCRED_VERSION else None
        raw = connected.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _UCRED.size)
        _, uid, _ = _UCRED.unpack(raw)
        return uid
    except (OSError, struct.error):
        return None


class SocketChannel:
    """One attached chat's session. Satisfies Channel.

    Each `line` frame is a message and each `stop` frame a stop. The input
    ends at a `bye` frame, at the end of the connection, or at a frame that
    does not read, which also closes the connection. `ack` sends the line's
    id back, so the chat knows the line is saved. A `send` with the
    connection closed fails with nothing shown, so the row waits for the
    next chat.
    """

    def __init__(
        self,
        session_id: str,
        private: bool,
        connection: "TerminalConnection",
    ) -> None:
        """Speak for `session_id` on this connection."""
        self.session_id = session_id
        self._private = private
        self._connection = connection

    @property
    def capabilities(self) -> Capabilities:
        """Say that a terminal has no buttons, no edits, and stays on this Mac."""
        return _TERMINAL

    @property
    def closed(self) -> bool:
        """Say whether the chat at the other end has gone."""
        return self._connection.closed

    async def receive(self) -> AsyncGenerator[Inbound]:
        """Yield each line and each stop, until the input ends."""
        while (frame := await self._connection.read_frame()) is not None:
            kind = frame.get("type")
            if kind == "bye" and len(frame) == 1:
                return
            inbound = self._inbound(frame)
            if inbound is None:
                await self._connection.close()
                return
            yield inbound

    def _inbound(self, frame: dict[str, JsonValue]) -> Inbound | None:
        kind = frame.get("type")
        if kind == _STOP and len(frame) == 1:
            return self._made(self._connection.ids.new_id(), _STOP, _STOP)
        native_id, text = frame.get("id"), frame.get("text")
        if (
            kind != "line"
            or set(frame) != {"type", "id", "text"}
            or not isinstance(native_id, str)
            or not is_id(native_id)
            or not isinstance(text, str)
        ):
            return None
        return self._made(native_id, text, None)

    def line(self, native_id: str, text: str) -> Inbound:
        """Give a message of this chat with `text`, as a line typed now would be.

        The service puts it for the chat, as the first line of a review.
        """
        return self._made(native_id, text, None)

    def _made(self, native_id: str, text: str, command: str | None) -> Inbound:
        # As a chat in its own process makes them: the same sender, and
        # both times the moment the line arrived.
        now = utc_text(self._connection.clock.now())
        return Inbound(
            channel=CHANNEL,
            native_id=native_id,
            conversation=self.session_id,
            sender=Sender(id="local", verified=True),
            kind="message" if command is None else "command",
            text=text,
            sent_at=now,
            received_at=now,
            command=command,
            private=self._private,
        )

    async def ack(self, native_id: str) -> None:
        """Tell the chat that the line with this id is saved."""
        await self._connection.write({"type": "ack", "id": native_id})

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        """Show one message at the chat."""
        if self.closed:
            return Failure(
                kind="unavailable",
                effect="none",
                message="No terminal is attached to this session.",
                source=_SOURCE,
            )
        frame: dict[str, JsonValue] = {
            "type": "show",
            "kind": out.kind,
            "text": out.text,
            "maybe_duplicate": out.maybe_duplicate,
        }
        if not await self._connection.write(frame):
            # Part of the frame may have reached the chat.
            return Failure(
                kind="unavailable",
                effect="unknown",
                message="The terminal went away while a message was sent to it.",
                source=_SOURCE,
            )
        return DeliveryReceipt(at=utc_text(self._connection.clock.now()))

    async def show_progress(self, run_id: str, text: str) -> None:
        """Do nothing: a terminal shows a run's lines instead."""
        del run_id, text

    async def show_line(self, text: str) -> None:
        """Show one line of the service's own, such as a progress line."""
        await self._connection.write({"type": "line", "text": text})

    async def show_prompt(self) -> None:
        """Show the prompt, to say the agent waits for you."""
        await self._connection.write({"type": "prompt"})


class TerminalConnection:
    """One chat's connection, from its first frame until it ends."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        clock: Clock,
        ids: IdSource,
        first_line: bytes | None = None,
    ) -> None:
        """Read frames from `reader`, `first_line` first if given; write to `writer`."""
        self.clock = clock
        self.ids = ids
        self._reader = reader
        self._writer = writer
        self._first_line: bytes | None = first_line

    @property
    def closed(self) -> bool:
        """Say whether the connection has ended, from either side."""
        return self._writer.is_closing()

    async def first(self) -> FirstFrame | None:
        """Give the first frame as its type names it, or None when it does not read."""
        frame = await self.read_frame()
        if frame is None:
            return None
        v = frame.get("v")
        if type(v) is not int:
            return None
        if frame.get("type") == "status" and set(frame) == {"v", "type"}:
            return StatusAsk(v)
        if frame.get("type") == "holders" and set(frame) == {"v", "type"}:
            return HoldersAsk(v)
        kind = frame.get("type")
        ask = _ASKS.get(kind) if isinstance(kind, str) else None
        if ask is not None:
            return ask(v, frame)
        if kind != "hello":
            return None
        if v != VERSION:
            # Another version's hello may hold other fields: it is refused
            # for its version alone.
            return Hello(v, None, False)
        session, private = frame.get("session"), frame.get("private")
        if (
            set(frame) != {"v", "type", "session", "private"}
            or not (session is None or isinstance(session, str))
            or not isinstance(private, bool)
        ):
            return None
        return Hello(v, session, private)

    async def attach(
        self, session_id: str, private: bool, lines: tuple[str, ...]
    ) -> SocketChannel:
        """Say the chat is attached, with the lines to show first."""
        await self.write(
            {"type": "attached", "session": session_id, "lines": list(lines)}
        )
        return SocketChannel(session_id, private, self)

    async def refuse(self, text: str) -> None:
        """Say why the chat is not attached, and end the connection."""
        await self.write({"type": "refused", "text": text})
        await self.close()

    async def answer_status(self, text: str) -> None:
        """Give the status text, and end the connection."""
        await self.write({"type": "status", "text": text})
        await self.close()

    async def answer_holders(self, holders: dict[str, str]) -> None:
        """Give each copy an open run holds, by its id, with that run's session."""
        held: dict[str, JsonValue] = dict(holders)
        await self.write({"type": "holders", "holders": held})

    async def answer_discard(self, text: str) -> None:
        """Say the copy is discarded, and end the connection."""
        await self.write({"type": "discarded", "text": text})
        await self.close()

    async def show_undo(self, text: str, plan_hash: str) -> bool:
        """Show an undo's plan, with the hash its yes is bound to."""
        return await self.write(
            {"type": "undo_shown", "text": text, "plan_hash": plan_hash}
        )

    async def read_undo_go(self) -> str | None:
        """Give the plan hash of the chat's `undo_go`, or None at anything else."""
        frame = await self.read_frame()
        if frame is None:
            return None
        plan_hash = frame.get("plan_hash")
        if set(frame) != {"type", "plan_hash"} or frame.get("type") != "undo_go":
            return None
        return plan_hash if isinstance(plan_hash, str) else None

    async def end_undo(self, text: str) -> None:
        """Say how the undo ended, and end the connection."""
        await self.write({"type": "undo_done", "text": text})
        await self.close()

    async def read_frame(self) -> dict[str, JsonValue] | None:
        """Give the next frame, or None at the end or at a line that does not read."""
        line, self._first_line = self._first_line, None
        if line is None:
            line = await read_line(self._reader)
        # The socket takes the owner link's longer lines, so this wire keeps
        # its own bound. The line's ending is not counted.
        if not line or len(line) - 1 > MAX_LINE_BYTES:
            return None
        try:
            frame = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            return None
        if not isinstance(frame, dict):
            return None
        # JSON gives only text keys and JSON values.
        return cast(dict[str, JsonValue], frame)

    async def write(self, frame: dict[str, JsonValue]) -> bool:
        """Write one frame, and say whether it went out whole."""
        if self.closed:
            return False
        data = json.dumps(frame, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            self._writer.write(data)
            drained = await within_bound(self._writer.drain(), self.clock)
        except OSError:
            self._writer.close()
            return False
        if not drained:
            self._writer.transport.abort()
        # A drain also ends when another write cut the chat off, with this
        # frame perhaps not read.
        return drained and not self._writer.is_closing()

    async def close(self) -> None:
        """End the connection, at once when the chat does not read what is left."""
        await close_writer(self._writer, self.clock)


class SocketTerminals:
    """The socket file in the store, where a chat attaches to the running service.

    Callers can rely on this:

    - Only a process of `own_uid` gets an answer: any other is closed with
      nothing read and nothing written.
    - The socket's path is at most 103 bytes, or `open` refuses it.
    - An old file at the path is removed first, and `close` removes the
      file the service made.
    - Two wires share the socket, told apart by a connection's first line.
      A line that is a JSON object with `jsonrpc` starts the owner link,
      served by `owner_link`'s connection. Any other is the first frame of
      a chat, and that connection is handed to `handle`.
    - Each connection is served once its peer is checked, and is closed
      once it is done.
    """

    def __init__(
        self,
        path: Path,
        clock: Clock,
        ids: IdSource,
        own_uid: int,
        peer_uid: Callable[[socket.socket], int | None] = read_peer_uid,
        owner_link: NewConnection | None = None,
    ) -> None:
        """Serve at `path`; `peer_uid` reads the user id at the other end.

        With no `owner_link` the socket serves chats alone, and a JSON-RPC
        line is a first frame that does not read.
        """
        self._owner_link = owner_link
        self._path = path
        self._clock = clock
        self._ids = ids
        self._own_uid = own_uid
        self._peer_uid = peer_uid
        self._server: asyncio.Server | None = None

    async def open(
        self, handle: Callable[[TerminalConnection], Awaitable[None]]
    ) -> Failure | None:
        """Make the socket file and start taking connections."""
        if len(os.fsencode(self._path)) > MAX_PATH_BYTES:
            return self._failed(
                f"The socket's path {self._path} is longer than {MAX_PATH_BYTES} bytes."
            )

        async def connected(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            await self._serve_one(reader, writer, handle)

        try:
            self._path.unlink(missing_ok=True)
            self._server = await asyncio.start_unix_server(
                connected, self._path, limit=FRAME_BYTES
            )
        except OSError as error:
            return self._failed(
                f"The socket {self._path} could not be made: {error.strerror}."
            )
        return None

    async def _serve_one(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        handle: Callable[[TerminalConnection], Awaitable[None]],
    ) -> None:
        try:
            connected = writer.get_extra_info("socket")
            if self._peer_uid(connected) != self._own_uid:
                return
            first = await read_line(reader)
            if self._owner_link is not None and starts_owner_link(first):
                link = self._owner_link()
                await OwnerConnection(reader, writer, link, self._clock).serve(first)
                return
            await handle(
                TerminalConnection(reader, writer, self._clock, self._ids, first)
            )
        finally:
            await close_writer(writer, self._clock)

    async def close(self) -> None:
        """Stop taking connections, end every chat, and remove the socket file."""
        server = self._server
        if server is None:
            return
        self._server = None
        # asyncio removes the socket file it made, once it is closed.
        server.close()
        server.close_clients()
        if not await within_bound(server.wait_closed(), self._clock):
            # A chat that does not read keeps its connection open.
            server.abort_clients()
            await server.wait_closed()

    def _failed(self, message: str) -> Failure:
        return Failure(
            kind="unavailable", effect="none", message=message, source=_SOURCE
        )


def _undo_ask(v: int, frame: dict[str, JsonValue]) -> UndoAsk | None:
    if v != VERSION:
        # Another version's ask may hold other fields: it is refused for
        # its version alone.
        return UndoAsk(v, "", None, False, None, False)
    session, run, effect = frame.get("session"), frame.get("run"), frame.get("effect")
    and_later, every = frame.get("and_later"), frame.get("all")
    # JSON's true and false are Python's bool, which is an int: neither
    # names a run or an effect.
    if (
        set(frame) != _UNDO_KEYS
        or not isinstance(session, str)
        or not (run is None or (isinstance(run, int) and not isinstance(run, bool)))
        or not (
            effect is None or (isinstance(effect, int) and not isinstance(effect, bool))
        )
        or not isinstance(and_later, bool)
        or not isinstance(every, bool)
    ):
        return None
    return UndoAsk(v, session, run, and_later, effect, every)


def _code_ask(v: int, frame: dict[str, JsonValue]) -> CodeAsk | None:
    if v != VERSION:
        # Another version's ask may hold other fields: it is refused for
        # its version alone.
        return CodeAsk(v, "", None, False)
    repo, base, private = frame.get("repo"), frame.get("base"), frame.get("private")
    if (
        set(frame) != _CODE_KEYS
        or not isinstance(repo, str)
        or not (base is None or isinstance(base, str))
        or not isinstance(private, bool)
    ):
        return None
    return CodeAsk(v, repo, base, private)


def _review_ask(v: int, frame: dict[str, JsonValue]) -> ReviewAsk | None:
    if v != VERSION:
        # As with a code ask: refused for its version alone.
        return ReviewAsk(v, "", 1, None)
    repo, pull, base = frame.get("repo"), frame.get("pull"), frame.get("base")
    # JSON's true is Python's bool, which is an int: it numbers no pull
    # request.
    if (
        set(frame) != _REVIEW_KEYS
        or not isinstance(repo, str)
        or not isinstance(pull, int)
        or isinstance(pull, bool)
        or pull < 1
        or not (base is None or isinstance(base, str))
    ):
        return None
    return ReviewAsk(v, repo, pull, base)


def _code_on_ask(v: int, frame: dict[str, JsonValue]) -> CodeOnAsk | None:
    if v != VERSION:
        # As with a code ask: refused for its version alone.
        return CodeOnAsk(v, "", False)
    workspace, private = frame.get("workspace"), frame.get("private")
    if (
        set(frame) != {"v", "type", "workspace", "private"}
        or not isinstance(workspace, str)
        or not isinstance(private, bool)
    ):
        return None
    return CodeOnAsk(v, workspace, private)


def _discard_ask(v: int, frame: dict[str, JsonValue]) -> DiscardAsk | None:
    if v != VERSION:
        # As with a code ask: refused for its version alone.
        return DiscardAsk(v, "", None, None)
    workspace = frame.get("workspace")
    commit, problem = frame.get("commit"), frame.get("problem")
    if (
        set(frame) != {"v", "type", "workspace", "commit", "problem"}
        or not isinstance(workspace, str)
        or not (commit is None or isinstance(commit, str))
        or not (problem is None or isinstance(problem, str))
    ):
        return None
    return DiscardAsk(v, workspace, commit, problem)


# The first frames with fields of their own, each read by its own reader.
_ASKS: dict[str, Callable[[int, dict[str, JsonValue]], FirstFrame | None]] = {
    "undo_plan": _undo_ask,
    "code": _code_ask,
    "review": _review_ask,
    "code_on": _code_on_ask,
    "discard": _discard_ask,
}


def starts_owner_link(line: bytes) -> bool:
    """Say whether a first line starts the owner link: an object with `jsonrpc`."""
    try:
        found = json.loads(line)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return False
    return isinstance(found, dict) and "jsonrpc" in found
