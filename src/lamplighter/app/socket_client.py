"""Chat's side of the socket: attach to the running service, show what it sends."""

import asyncio
import contextlib
import json
import signal
from collections.abc import Callable
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from lamplighter.adapters import TerminalChannel
from lamplighter.ports import JsonValue, Outbound

VERSION = 1
NOT_REACHED = (
    "[That line may not have reached the service. Type it again if it did not.]"
)
ENDED = "[The service ended this chat.]"
LEAVE_CODE = 130
STATUS_S = 10.0
# How long a chat that said bye waits for the service to end the connection.
BYE_S = 10.0
NO_STATUS = "The service did not give its status within 10 seconds."
_KINDS = ("reply", "notice", "approval_request")


@dataclass(frozen=True)
class Unanswered:
    """The service took the connection, then gave no answer that reads.

    A service of an older version closes with a first frame it does not
    know, and one that refuses another user closes too. A stuck one gives
    nothing within an ask's bound.
    """


@dataclass(frozen=True)
class Refused:
    """The service refused an ask, and said why in `text`."""

    text: str


async def attach(
    path: Path,
    session_id: str | None,
    private: bool,
    terminal: Callable[[str], TerminalChannel],
    writer: TextIO,
    errors: TextIO,
    frame_bytes: int,
) -> int | None:
    """Talk to the session through the service, or give None when none answers.

    With no session id the service starts a new one, and its id is shown.
    `frame_bytes` is the longest frame the service may send.
    """
    hello: dict[str, JsonValue] = {
        "v": VERSION,
        "type": "hello",
        "session": session_id,
        "private": private,
    }
    talked = await attach_with(path, hello, terminal, writer, errors, frame_bytes)
    # A chat runs by itself when the service takes it or not.
    return None if isinstance(talked, Unanswered) else talked


async def attach_with(
    path: Path,
    first: dict[str, JsonValue],
    terminal: Callable[[str], TerminalChannel],
    writer: TextIO,
    errors: TextIO,
    frame_bytes: int,
) -> int | Unanswered | None:
    """Send `first`, then talk to the session the service attaches.

    None means no service could be reached, and `Unanswered` that one was
    and did not take `first`. A first frame that names no session gets a
    new one, whose id is shown. A refusal is shown, and gives 1.
    """
    try:
        reader, sending = await asyncio.open_unix_connection(path, limit=frame_bytes)
    except OSError:
        # No file, no process behind it, or not ours to open.
        return None
    try:
        if not await write_frame(sending, first):
            return Unanswered()
        answer = await read_frame(reader)
        if answer is None:
            return Unanswered()
        if answer.get("type") == "refused":
            errors.write(f"{_text(answer)}\n")
            return 1
        attached = answer.get("session")
        if answer.get("type") != "attached" or not isinstance(attached, str):
            return Unanswered()
        if first.get("session") is None:
            writer.write(f"Session {attached}\n")
        chat = _Chat(attached, terminal(attached), reader, sending)
        for line in _lines(answer):
            chat.terminal.show_line(line)
        return await chat.talk()
    finally:
        sending.close()
        with contextlib.suppress(OSError):
            await sending.wait_closed()


async def ask_status(path: Path, frame_bytes: int) -> str | None:
    """Give the running service's status text, or None when no service answers.

    A service that refuses the ask, as one of another version does, gives
    its refusal, since it is running.

    A service that takes the connection but gives no status within ten
    seconds gives `NO_STATUS`, so a stuck service is not shown as gone.
    """
    try:
        reader, sending = await asyncio.open_unix_connection(path, limit=frame_bytes)
    except OSError:
        return None
    try:
        if not await write_frame(sending, {"v": VERSION, "type": "status"}):
            return None
        answer = await asyncio.wait_for(read_frame(reader), STATUS_S)
    except TimeoutError:
        return NO_STATUS
    finally:
        sending.close()
        with contextlib.suppress(OSError):
            await sending.wait_closed()
    if answer is None or answer.get("type") not in ("status", "refused"):
        return None
    # A refusal, such as of another version, comes from a running service.
    return _text(answer)


async def ask_holders(
    path: Path, frame_bytes: int
) -> dict[str, str] | Refused | Unanswered | None:
    """Give each copy an open run holds, with its session, as the service says.

    None means no service could be reached, so no run is open. A service
    that refuses the ask, as in safe mode, gives its refusal. One that
    closes, gives an answer that does not read, or gives none within ten
    seconds gives `Unanswered`.
    """
    try:
        reader, sending = await asyncio.open_unix_connection(path, limit=frame_bytes)
    except OSError:
        return None
    try:
        if not await write_frame(sending, {"v": VERSION, "type": "holders"}):
            return Unanswered()
        answer = await asyncio.wait_for(read_frame(reader), STATUS_S)
    except TimeoutError:
        return Unanswered()
    finally:
        sending.close()
        with contextlib.suppress(OSError):
            await sending.wait_closed()
    if answer is not None and answer.get("type") == "refused":
        return Refused(_text(answer))
    held = None if answer is None else answer.get("holders")
    if answer is None or answer.get("type") != "holders" or not isinstance(held, dict):
        return Unanswered()
    holders = {key: value for key, value in held.items() if isinstance(value, str)}
    return holders if len(holders) == len(held) else Unanswered()


async def ask_discard(
    path: Path,
    workspace_id: str,
    commit: str | None,
    problem: str | None,
    frame_bytes: int,
) -> str | Refused | Unanswered | None:
    """Ask the service to discard a copy, and give its answer's text once it is gone.

    `commit` and `problem` are those of the newest save you were shown.

    None means no service could be reached. A refusal, as of a copy an
    open run holds, gives its text. A service that closes or gives an
    answer that does not read gives `Unanswered`. There is no bound on the
    wait, since the service discards between the coding lane's turns,
    and one turn can take an hour.
    """
    try:
        reader, sending = await asyncio.open_unix_connection(path, limit=frame_bytes)
    except OSError:
        return None
    try:
        ask: dict[str, JsonValue] = {
            "v": VERSION,
            "type": "discard",
            "workspace": workspace_id,
            "commit": commit,
            "problem": problem,
        }
        if not await write_frame(sending, ask):
            return Unanswered()
        answer = await read_frame(reader)
    finally:
        sending.close()
        with contextlib.suppress(OSError):
            await sending.wait_closed()
    if answer is not None and answer.get("type") == "refused":
        return Refused(_text(answer))
    if answer is None or answer.get("type") != "discarded":
        return Unanswered()
    return _text(answer)


class _Chat:
    # One attached chat: your lines go to the service, its frames are shown.

    def __init__(
        self,
        session_id: str,
        terminal: TerminalChannel,
        reader: asyncio.StreamReader,
        sending: asyncio.StreamWriter,
    ) -> None:
        self.session_id = session_id
        self.terminal = terminal
        self._reader = reader
        self._sending = sending
        self._unacked: set[str] = set()
        self._all_acked = asyncio.Event()
        self._all_acked.set()
        self._at_prompt = False
        self._pressed = False
        self._leaving = asyncio.Event()
        self._input_ended = asyncio.Event()
        self._saying_bye = False

    async def talk(self) -> int:
        # Until the input ends and every line is saved, then the service
        # ends the connection after the bye; or until the service goes, or
        # a second Ctrl-C leaves.
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGINT, self._ctrl_c)
        typing = asyncio.ensure_future(self._your_lines())
        showing = asyncio.ensure_future(self._service_frames())
        leaving = asyncio.ensure_future(self._leaving.wait())
        done_typing = asyncio.ensure_future(self._typed_and_saved(typing))
        try:
            await asyncio.wait(
                {showing, leaving, done_typing}, return_when=asyncio.FIRST_COMPLETED
            )
            if leaving.done():
                return LEAVE_CODE
            if done_typing.done():
                return await self._bye(typing, showing, leaving)
            self.terminal.show_line(NOT_REACHED if self._unacked else ENDED)
            return 1
        finally:
            loop.remove_signal_handler(signal.SIGINT)
            for task in (typing, showing, leaving, done_typing):
                task.cancel()
            await asyncio.wait({typing, showing, leaving, done_typing})

    async def _bye(
        self,
        typing: asyncio.Task[None],
        showing: asyncio.Task[None],
        leaving: asyncio.Task[bool],
    ) -> int:
        # The service counts a message as shown once it is written to the
        # chat, so one it writes before it reads the bye must still be
        # shown: the chat reads on until the service ends the connection,
        # which it does once it reads the bye. Nothing typed now could be
        # saved, as the service reads nothing after the bye, so the input
        # is closed first, and Ctrl-C leaves at once.
        typing.cancel()
        await asyncio.wait({typing})
        self._saying_bye = True
        await write_frame(self._sending, {"type": "bye"})
        await asyncio.wait(
            {showing, leaving}, timeout=BYE_S, return_when=asyncio.FIRST_COMPLETED
        )
        return LEAVE_CODE if leaving.done() else 0

    async def _your_lines(self) -> None:
        async with aclosing(self.terminal.receive()) as typed:
            async for inbound in typed:
                self._at_prompt = False
                if inbound.kind == "command":
                    await self._stop()
                    continue
                self._unacked.add(inbound.native_id)
                self._all_acked.clear()
                frame: dict[str, JsonValue] = {
                    "type": "line",
                    "id": inbound.native_id,
                    "text": inbound.text,
                }
                if not await write_frame(self._sending, frame):
                    return

    async def _typed_and_saved(self, typing: asyncio.Task[None]) -> None:
        # The input ends at its end or at Ctrl-C at the prompt; the chat
        # leaves once every line it sent is saved.
        ended = asyncio.ensure_future(self._input_ended.wait())
        try:
            await asyncio.wait({typing, ended}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            ended.cancel()
        await self._all_acked.wait()

    async def _service_frames(self) -> None:
        while (frame := await read_frame(self._reader)) is not None:
            await self._show(frame)

    async def _show(self, frame: dict[str, JsonValue]) -> None:
        kind = frame.get("type")
        if kind == "ack":
            acked = frame.get("id")
            if isinstance(acked, str):
                self._unacked.discard(acked)
            if not self._unacked:
                self._all_acked.set()
            return
        if kind == "prompt":
            self._at_prompt = True
            self._pressed = False
            self.terminal.show_prompt()
            return
        self._at_prompt = False
        if kind == "line":
            self.terminal.show_line(_text(frame))
        elif kind == "show":
            shown = _outbound(self.session_id, frame)
            if shown is not None:
                # Shown as a chat of its own shows it: a notice in brackets,
                # a repeat marked.
                await self.terminal.send(shown)

    def _ctrl_c(self) -> None:
        # As in a chat of its own: at the prompt the input ends, during a
        # run the first press stops it, and a second press leaves at once.
        # Once the bye is said, there is nothing left to stop.
        if self._saying_bye:
            self._leaving.set()
        elif self._at_prompt:
            self._input_ended.set()
        elif self._pressed:
            self._leaving.set()
        else:
            self._pressed = True
            asyncio.ensure_future(self._stop())

    async def _stop(self) -> None:
        await write_frame(self._sending, {"type": "stop"})


def _outbound(session_id: str, frame: dict[str, JsonValue]) -> Outbound | None:
    kind, again = frame.get("kind"), frame.get("maybe_duplicate")
    if kind not in _KINDS or not isinstance(again, bool):
        return None
    return Outbound(
        # The row's id stays with the service: the terminal shows only text.
        out_id="",
        session_id=session_id,
        kind=kind,
        text=_text(frame),
        maybe_duplicate=again,
    )


def _lines(frame: dict[str, JsonValue]) -> list[str]:
    lines = frame.get("lines")
    if not isinstance(lines, list):
        return []
    return [line for line in lines if isinstance(line, str)]


def _text(frame: dict[str, JsonValue]) -> str:
    text = frame.get("text")
    return text if isinstance(text, str) else ""


async def read_frame(reader: asyncio.StreamReader) -> dict[str, JsonValue] | None:
    """Give the next frame, or None at the end or at a frame that is not JSON."""
    try:
        line = await reader.readuntil(b"\n")
        frame = json.loads(line.decode("utf-8"))
    except (
        asyncio.IncompleteReadError,
        asyncio.LimitOverrunError,
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        RecursionError,
    ):
        return None
    if not isinstance(frame, dict):
        return None
    # JSON gives only text keys and JSON values.
    return cast(dict[str, JsonValue], frame)


async def write_frame(
    sending: asyncio.StreamWriter, frame: dict[str, JsonValue]
) -> bool:
    """Send one frame to the service, and say whether it went."""
    if sending.is_closing():
        return False
    try:
        sending.write(json.dumps(frame, ensure_ascii=False).encode("utf-8") + b"\n")
        await sending.drain()
    except OSError:
        return False
    return True
