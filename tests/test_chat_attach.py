"""A chat that attaches to the running service through its socket, and when it does not.

The keyboard is a pipe and the screen is held in memory. Most tests play
the service with a small server that answers as the test says; one runs
the whole service in the test's loop.
"""

import asyncio
import io
import json
import signal
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, TerminalChannel
from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app import socket_client
from lamplighter.app.service import run_service
from lamplighter.app.socket_client import (
    ENDED,
    LEAVE_CODE,
    NO_STATUS,
    NOT_REACHED,
    ask_status,
    attach,
)
from lamplighter.ports import JsonValue
from tests.fake_clock import FakeClock
from tests.footer_kit import passed
from tests.service_kit import ended, served, stop_politely, until
from tests.terminal_kit import Keyboard, Screen

FRAME_BYTES = 1 << 22
WAIT_S = 5.0
type Frame = dict[str, JsonValue]


def attached(
    path: Path,
    session: str | None,
    keyboard: Keyboard,
    screen: Screen,
    errors: io.StringIO,
) -> Coroutine[object, object, int | None]:
    clock = FakeClock()
    ids = CountingIds()

    def terminal(session_id: str) -> TerminalChannel:
        return TerminalChannel(session_id, clock, ids, keyboard.reader, screen)

    return attach(path, session, False, terminal, screen, errors, FRAME_BYTES)


@dataclass
class Played:
    """A server that plays the service: it gives each chat to `answer`."""

    path: Path
    answer: Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]
    frames: list[Frame] = field(default_factory=lambda: list[Frame]())

    async def read(self, reader: asyncio.StreamReader) -> Frame | None:
        line = await reader.readline()
        if not line:
            return None
        frame: Frame = json.loads(line)
        self.frames.append(frame)
        return frame


def write(writer: asyncio.StreamWriter, frame: Frame) -> None:
    writer.write(json.dumps(frame).encode() + b"\n")


async def with_server[T](played: Played, chat: Awaitable[T]) -> T:
    """Run the chat against the server, and raise what the server's side raised."""
    answering: list[asyncio.Task[None]] = []

    async def answer(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        answering.append(asyncio.ensure_future(played.answer(reader, writer)))
        try:
            await asyncio.wait([answering[-1]])
        finally:
            writer.close()

    server = await asyncio.start_unix_server(answer, played.path)
    try:
        code = await asyncio.wait_for(chat, WAIT_S)
    finally:
        server.close()
        server.close_clients()
        await server.wait_closed()
    if answering:
        await asyncio.wait(answering, timeout=WAIT_S)
    for task in answering:
        # An assert on the server's side fails the test.
        task.result()
    return code


def test_a_line_typed_is_answered_through_the_running_service(short_tmp: Path) -> None:
    made = served(short_tmp, paired=False)
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()

    async def scene() -> int | None:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        path = made.folder / SOCKET_FILE
        await until(path.exists, "open its socket")
        chatting = asyncio.ensure_future(attached(path, None, keyboard, screen, errs))
        await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
        keyboard.type(b"Hello.\n")
        shown = f"{passed('Answer 1.')}\n> "
        await until(lambda: shown in screen.getvalue(), "answer")
        keyboard.close()
        code = await asyncio.wait_for(chatting, WAIT_S)
        stop_politely()
        assert await ended(running) == 0
        return code

    try:
        assert asyncio.run(scene()) == 0
    finally:
        keyboard.done()
    session = screen.getvalue().splitlines()[0].removeprefix("Session ")
    # As a chat in its own process shows it.
    assert screen.getvalue() == (
        f"Session {session}\n> [model call 1]\n{passed('Answer 1.')}\n> "
    )
    assert errs.getvalue() == ""
    assert len(made.model.requests) == 1


def test_with_no_socket_or_no_one_behind_it_the_chat_runs_by_itself(
    short_tmp: Path,
) -> None:
    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    path = short_tmp / SOCKET_FILE
    try:
        assert asyncio.run(attached(path, None, keyboard, screen, errs)) is None
        # A file left by a service that was killed.
        path.write_bytes(b"")
        assert asyncio.run(attached(path, None, keyboard, screen, errs)) is None
    finally:
        keyboard.done()
    assert screen.getvalue() == errs.getvalue() == ""


def test_a_chat_the_service_closes_with_no_answer_runs_by_itself(
    short_tmp: Path,
) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        del reader, writer

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, None, keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) is None
    finally:
        keyboard.done()


def test_a_chat_refused_says_why_and_exits_1(short_tmp: Path) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "refused", "text": "Made-up refusal."})

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == 1
    finally:
        keyboard.done()
    assert played.frames == [
        {"v": 1, "type": "hello", "session": "sess-terminal", "private": False}
    ]
    assert errs.getvalue() == "Made-up refusal.\n"
    assert screen.getvalue() == ""


def test_a_line_not_saved_when_the_service_goes_is_said_so(short_tmp: Path) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        write(writer, {"type": "prompt"})
        keyboard.type(b"Hello.\n")
        # The line arrives, and the service goes before it is saved.
        await played.read(reader)

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == 1
    finally:
        keyboard.done()
    assert screen.getvalue() == f"> {NOT_REACHED}\n"


def test_a_service_that_goes_with_every_line_saved_ends_the_chat(
    short_tmp: Path,
) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        keyboard.type(b"Hello.\n")
        line = await played.read(reader)
        assert line is not None
        write(writer, {"type": "ack", "id": line["id"]})
        await writer.drain()

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == 1
    finally:
        keyboard.done()
    assert screen.getvalue() == f"{ENDED}\n"


def test_the_chat_shows_what_the_service_sends_and_leaves_once_its_lines_are_saved(
    short_tmp: Path,
) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(
            writer,
            {
                "type": "attached",
                "session": "sess-terminal",
                "lines": ["Made-up first line."],
            },
        )
        write(writer, {"type": "prompt"})
        keyboard.type(b"Hello.\n")
        line = await played.read(reader)
        assert line is not None and line["text"] == "Hello."
        write(writer, {"type": "line", "text": "[model call 1]"})
        for kind, again in (("notice", False), ("reply", True)):
            write(
                writer,
                {
                    "type": "show",
                    "kind": kind,
                    "text": f"Made-up {kind}.",
                    "maybe_duplicate": again,
                },
            )
        keyboard.close()
        await writer.drain()
        # The input has ended with a line not yet saved: the chat waits.
        early = asyncio.ensure_future(played.read(reader))
        await asyncio.sleep(0.05)
        assert not early.done()
        write(writer, {"type": "ack", "id": line["id"]})
        await early

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == 0
    finally:
        keyboard.done()
    assert played.frames[-1] == {"type": "bye"}
    assert screen.getvalue() == (
        "Made-up first line.\n"
        "> [model call 1]\n"
        "[Made-up notice.]\n"
        "(This may be a repeat.)\nMade-up reply.\n"
    )


def test_exit_typed_leaves_once_the_lines_before_it_are_saved(
    short_tmp: Path,
) -> None:
    # The keyboard stays open, as it does when you type /exit: the chat
    # must leave without waiting for the input to end.
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        write(writer, {"type": "prompt"})
        await writer.drain()
        keyboard.type(b"Hello.\n/exit\n")
        line = await played.read(reader)
        assert line is not None and line["text"] == "Hello."
        write(writer, {"type": "ack", "id": line["id"]})
        assert await played.read(reader) == {"type": "bye"}

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == 0
    finally:
        keyboard.done()
    assert [frame["type"] for frame in played.frames[1:]] == ["line", "bye"]


def test_a_message_the_service_sends_as_the_chat_says_bye_is_still_shown(
    short_tmp: Path,
) -> None:
    # The service counts a message as shown once written, so a reply it
    # writes before it reads the bye must reach the screen.
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        write(writer, {"type": "prompt"})
        await writer.drain()
        keyboard.close()
        assert await played.read(reader) == {"type": "bye"}
        shown: Frame = {
            "type": "show",
            "kind": "reply",
            "text": "Made-up late reply.",
            "maybe_duplicate": False,
        }
        write(writer, shown)
        await writer.drain()

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == 0
    finally:
        keyboard.done()
    assert screen.getvalue() == "> Made-up late reply.\n"


def test_a_service_that_does_not_end_the_chat_after_its_bye_is_left(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(socket_client, "BYE_S", 0.1)

    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        await writer.drain()
        keyboard.close()
        assert await played.read(reader) == {"type": "bye"}
        # The chat leaves by itself; the server waits for it to go.
        assert await played.read(reader) is None

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == 0
    finally:
        keyboard.done()


def test_nothing_typed_after_the_bye_is_sent_and_ctrl_c_then_leaves(
    short_tmp: Path,
) -> None:
    # The service reads nothing after the bye, so a line typed while the
    # chat waits for the end would be lost with no word.
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        write(writer, {"type": "prompt"})
        await writer.drain()
        await until(lambda: screen.getvalue().endswith("> "), "show the prompt")
        signal.raise_signal(signal.SIGINT)
        assert await played.read(reader) == {"type": "bye"}
        keyboard.type(b"A made-up late line.\n")
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(played.read(reader), 0.2)
        # Ctrl-C now leaves at once, though the service has not ended it.
        signal.raise_signal(signal.SIGINT)
        assert await played.read(reader) is None

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == LEAVE_CODE
    finally:
        keyboard.done()


def test_ctrl_c_stops_the_run_then_leaves_and_at_the_prompt_ends_the_input(
    short_tmp: Path,
) -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        write(writer, {"type": "line", "text": "[model call 1]"})
        await writer.drain()
        await until(lambda: "[model call 1]" in screen.getvalue(), "show the line")
        # During the run: the first press stops it.
        signal.raise_signal(signal.SIGINT)
        assert await played.read(reader) == {"type": "stop"}
        # The second leaves at once.
        signal.raise_signal(signal.SIGINT)
        await played.read(reader)

    keyboard, screen, errs = Keyboard(), Screen(), io.StringIO()
    played = Played(short_tmp / SOCKET_FILE, answer)
    try:
        chat = attached(played.path, "sess-terminal", keyboard, screen, errs)
        assert asyncio.run(with_server(played, chat)) == LEAVE_CODE
    finally:
        keyboard.done()

    async def at_prompt(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await second.read(reader)
        write(writer, {"type": "attached", "session": "sess-terminal", "lines": []})
        write(writer, {"type": "prompt"})
        await writer.drain()
        await until(lambda: other.getvalue().endswith("> "), "show the prompt")
        signal.raise_signal(signal.SIGINT)
        await second.read(reader)

    keyboard, other, errs = Keyboard(), Screen(), io.StringIO()
    second = Played(short_tmp / "other.sock", at_prompt)
    try:
        chat = attached(second.path, "sess-terminal", keyboard, other, errs)
        assert asyncio.run(with_server(second, chat)) == 0
    finally:
        keyboard.done()
    assert second.frames[-1] == {"type": "bye"}


def test_the_status_is_asked_of_the_running_service(short_tmp: Path) -> None:
    made = served(short_tmp, paired=False)

    async def scene() -> str | None:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        path = made.folder / SOCKET_FILE
        await until(path.exists, "open its socket")
        text = await ask_status(path, FRAME_BYTES)
        stop_politely()
        assert await ended(running) == 0
        return text

    text = asyncio.run(scene())
    assert text is not None and text.startswith("Up since ")
    assert "Telegram: not set up." in text


def test_a_status_not_given_in_time_or_refused_is_said_and_none_with_no_service(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        await asyncio.sleep(1.0)

    async def answers_otherwise(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ):
        await played.read(reader)
        write(writer, {"type": "made-up"})

    async def refuses(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await played.read(reader)
        write(writer, {"type": "refused", "text": "Made-up refusal."})

    monkeypatch.setattr(socket_client, "STATUS_S", 0.05)
    played = Played(short_tmp / SOCKET_FILE, silent)
    asked = ask_status(played.path, FRAME_BYTES)
    assert asyncio.run(with_server(played, asked)) == NO_STATUS
    assert played.frames == [{"v": 1, "type": "status"}]
    played = Played(short_tmp / SOCKET_FILE, refuses)
    asked = ask_status(played.path, FRAME_BYTES)
    assert asyncio.run(with_server(played, asked)) == "Made-up refusal."
    played = Played(short_tmp / SOCKET_FILE, answers_otherwise)
    asked = ask_status(played.path, FRAME_BYTES)
    assert asyncio.run(with_server(played, asked)) is None
    assert asyncio.run(ask_status(short_tmp / "none.sock", FRAME_BYTES)) is None
