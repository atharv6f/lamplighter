"""The terminals in memory: the service's own answer to a chat, with no socket file.

Each test runs on the jumping loop, which refuses any real file, with the
service's link to the terminal answering, as in the socket's own tests.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.adapters.socket_terminal import MAX_LINE_BYTES, TerminalConnection
from lamplighter.ports import Failure
from tests.hex_ids import HexIds
from tests.service_table.scripted_terminal import READ_S, TerminalYou, use_terminal
from tests.sim.clock import SimClock
from tests.sim.loop import LoopTime, VirtualLoop
from tests.sim.memory_terminal import MemoryTerminals, unread_lines
from tests.test_socket_terminal import QUESTION, TERM, Chat, Frame, Served

type Play = Callable[[MemoryTerminals], Awaitable[None]]


async def _chat(terminals: MemoryTerminals) -> Chat:
    return Chat(*await terminals.connect())


def _scene(
    served: Served,
    play: Play,
    handle: Callable[[TerminalConnection], Awaitable[None]] | None = None,
) -> None:
    """Take chats in memory, on the jumping loop, while `play` runs, then close."""
    terminals = MemoryTerminals(served.clock, served.ids)

    async def whole() -> None:
        opened = await terminals.open(handle or served.link.handle)
        assert opened is None
        try:
            await play(terminals)
        finally:
            await terminals.close()

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(LoopTime()))


async def _attached(terminals: MemoryTerminals) -> Chat:
    chat = await _chat(terminals)
    attached = await chat.hello(TERM)
    assert attached == {"type": "attached", "session": TERM, "lines": []}
    assert await chat.read() == {"type": "prompt"}
    return chat


def test_a_chat_attaches_and_its_line_is_saved_before_the_ack(tmp_path: Path) -> None:
    served = Served(tmp_path)

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _attached(terminals)
        await chat.write({"type": "line", "id": "line-1", "text": "Hello."})
        assert await chat.read() == {"type": "ack", "id": "line-1"}
        assert [row.text for row in await served.pending()] == ["Hello."]

    _scene(served, play)


def test_no_chat_connects_before_open_or_after_close(tmp_path: Path) -> None:
    served = Served(tmp_path)
    terminals = MemoryTerminals(served.clock, served.ids)

    async def play() -> None:
        with pytest.raises(OSError):
            await terminals.connect()
        assert await terminals.open(served.link.handle) is None
        await terminals.connect()
        await terminals.close()
        with pytest.raises(OSError):
            await terminals.connect()

    asyncio.run(play(), loop_factory=lambda: VirtualLoop(LoopTime()))


def test_close_ends_every_open_chat(tmp_path: Path) -> None:
    served = Served(tmp_path)

    async def play(terminals: MemoryTerminals) -> None:
        chats = [await _attached(terminals), await _chat(terminals)]
        await terminals.close()
        assert [await chat.read() for chat in chats] == [None, None]
        # The service reads the end too, and lets the session go.
        await asyncio.sleep(1)
        assert served.link.channel_of(TERM) is None

    _scene(served, play)


def test_a_connection_is_closed_once_its_handle_returns(tmp_path: Path) -> None:
    served = Served(tmp_path)
    handed: list[TerminalConnection] = []

    async def handle(connection: TerminalConnection) -> None:
        handed.append(connection)
        await connection.write({"type": "line", "text": "Made-up line."})

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _chat(terminals)
        # What the service wrote comes first, then the end.
        assert await chat.read() == {"type": "line", "text": "Made-up line."}
        assert await chat.read() is None
        assert [connection.closed for connection in handed] == [True]

    _scene(served, play, handle)


def test_a_chat_that_closes_with_no_bye_frees_its_session(tmp_path: Path) -> None:
    served = Served(tmp_path)

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _attached(terminals)
        chat.writer.close()
        await chat.writer.wait_closed()
        await asyncio.sleep(1)
        assert served.link.channel_of(TERM) is None
        await _attached(terminals)

    _scene(served, play)


def test_a_refusal_is_read_before_the_end(tmp_path: Path) -> None:
    served = Served(tmp_path)

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _chat(terminals)
        await chat.write({"v": 2, "type": "hello"})
        refused = await chat.read()
        assert refused is not None and refused["type"] == "refused"
        assert await chat.read() is None

    _scene(served, play)


def test_a_line_one_byte_over_the_longest_ends_the_chat(tmp_path: Path) -> None:
    served = Served(tmp_path)
    head = len(json.dumps({"type": "line", "id": "line-1", "text": ""}))

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _attached(terminals)
        longest = "x" * (MAX_LINE_BYTES - head)
        await chat.write({"type": "line", "id": "line-1", "text": longest})
        assert await chat.read() == {"type": "ack", "id": "line-1"}
        await chat.write({"type": "line", "id": "line-2", "text": longest + "x"})
        assert await chat.read() is None
        assert [row.native_id for row in await served.pending()] == ["line-1"]

    _scene(served, play)


def test_the_scripted_terminal_attaches_in_memory(tmp_path: Path) -> None:
    served = Served(tmp_path)
    you = TerminalYou(shown=lambda session_id, frame: None)

    async def play(terminals: MemoryTerminals) -> None:
        using = asyncio.ensure_future(
            use_terminal(terminals.connect, served.clock, you)
        )
        await asyncio.sleep(1)
        assert not using.done()
        using.cancel()

    _scene(served, play)
    # The service gave you a session of your own, and you left it.
    assert you.session_id is not None
    assert served.link.channel_of(you.session_id) is None


def test_the_scripted_terminal_sees_what_is_shown_as_it_leaves() -> None:
    # The service counts a message as shown once written, so one it writes
    # before it reads the bye is seen: in your own session and in a job's.
    time = LoopTime()
    clock = SimClock(time)
    seen: list[tuple[str, Frame]] = []
    you = TerminalYou(shown=lambda session_id, frame: seen.append((session_id, frame)))
    waiting = (
        "[A made-up job has a result waiting. See it with:"
        " lamplighter chat --session made-up-job]"
    )

    def late(session_id: str) -> Frame:
        return {
            "type": "show",
            "kind": "reply",
            "text": f"A made-up reply in {session_id}.",
            "maybe_duplicate": False,
        }

    async def handle(connection: TerminalConnection) -> None:
        hello = await connection.read_frame()
        assert hello is not None
        session_id = str(hello["session"] or "made-up-own")
        lines = (waiting,) if session_id == "made-up-own" else ()
        await connection.attach(session_id, False, lines)
        while (frame := await connection.read_frame()) is not None:
            if frame == {"type": "bye"}:
                await connection.write(late(session_id))
                return

    async def whole() -> None:
        terminals = MemoryTerminals(clock, HexIds())
        assert await terminals.open(handle) is None
        using = asyncio.ensure_future(use_terminal(terminals.connect, clock, you))
        # Past the minute you read a job's session for, and before the
        # next chat.
        await asyncio.sleep(READ_S * 2)
        using.cancel()
        await terminals.close()

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(time))
    assert seen == [
        ("made-up-own", late("made-up-own")),
        ("made-up-job", late("made-up-job")),
    ]


def test_a_write_after_the_close_is_dropped(tmp_path: Path) -> None:
    served = Served(tmp_path)
    errors: list[dict[str, object]] = []

    async def play(terminals: MemoryTerminals) -> None:
        asyncio.get_running_loop().set_exception_handler(
            lambda loop, context: errors.append(context)
        )
        chat = await _attached(terminals)
        chat.writer.close()
        chat.writer.write(b'{"type": "line", "id": "line-1", "text": "Late."}\n')
        await asyncio.sleep(1)
        assert served.link.channel_of(TERM) is None

    _scene(served, play)
    assert errors == []
    assert asyncio.run(served.pending()) == []


def test_a_send_after_the_chat_has_gone_may_have_gone(tmp_path: Path) -> None:
    served = Served(tmp_path)

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _attached(terminals)
        channel = served.link.channel_of(TERM)
        assert channel is not None
        # The service is busy saving a line, so it has not read the end.
        served.inbox.held = asyncio.Event()
        await chat.write({"type": "line", "id": "line-1", "text": "Hello."})
        await asyncio.sleep(1)
        chat.writer.close()
        await asyncio.sleep(1)
        failed = await channel.send(QUESTION)
        assert isinstance(failed, Failure)
        assert (failed.kind, failed.effect) == ("unavailable", "unknown")
        served.inbox.held.set()

    _scene(served, play)


def test_what_a_side_wrote_before_its_close_is_read_before_the_end(
    tmp_path: Path,
) -> None:
    served = Served(tmp_path)
    read: list[Frame | None] = []

    async def handle(connection: TerminalConnection) -> None:
        read.append(await connection.read_frame())
        read.append(await connection.read_frame())

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _chat(terminals)
        # No turn of the loop between the write and the close.
        chat.writer.write(b'{"type": "bye"}\n')
        chat.writer.close()
        await asyncio.sleep(1)

    _scene(served, play, handle)
    assert read == [{"type": "bye"}, None]


def test_a_write_to_a_side_that_has_gone_breaks_the_pipe(tmp_path: Path) -> None:
    served = Served(tmp_path)

    async def handle(connection: TerminalConnection) -> None:
        pass

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _chat(terminals)
        assert await chat.read() is None
        chat.writer.write(b'{"type": "bye"}\n')
        with pytest.raises(ConnectionResetError):
            await chat.writer.drain()
        assert chat.writer.is_closing()
        with pytest.raises(BrokenPipeError):
            await chat.writer.wait_closed()

    _scene(served, play, handle)


def test_a_chat_s_unread_lines_are_those_written_and_not_read(tmp_path: Path) -> None:
    # What a socket holds for the chat after the service is gone: every
    # line written to it that the chat has not read, and none it has.
    served = Served(tmp_path)
    frames: list[Frame] = [
        {"type": "show", "kind": "reply", "text": f"Made-up reply {number}."}
        for number in range(3)
    ]
    written = asyncio.Event()

    async def handle(connection: TerminalConnection) -> None:
        for frame in frames:
            await connection.write(frame)
        written.set()
        await asyncio.Event().wait()

    async def play(terminals: MemoryTerminals) -> None:
        chat = await _chat(terminals)
        assert unread_lines(chat.reader) == []
        await written.wait()
        assert await chat.read() == frames[0]
        unread = [json.loads(line) for line in unread_lines(chat.reader)]
        assert unread == frames[1:]
        assert await chat.read() == frames[1]
        assert [json.loads(line) for line in unread_lines(chat.reader)] == frames[2:]

    _scene(served, play, handle)
