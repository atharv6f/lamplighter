"""You at the terminal: each line typed until its ack, and each question answered."""

import asyncio

from lamplighter.adapters.socket_terminal import TerminalConnection
from lamplighter.app.socket_client import write_frame
from lamplighter.ports import JsonValue
from tests.hex_ids import HexIds
from tests.service_table.scripted_terminal import OPEN_EVERY_S, Frame
from tests.sim.clock import START, SimClock
from tests.sim.loop import LoopTime, VirtualLoop
from tests.sim.memory_terminal import MemoryTerminals
from tests.sim.you_at_terminal import Typed, YouAtTerminal, read_left, use_terminal

SESSION = "made-up-session"
WAITING = (
    "[A made-up job has a result waiting. See it with:"
    " lamplighter chat --session made-up-job]"
)


def _typed_lines(acks: bool) -> tuple[list[JsonValue], YouAtTerminal]:
    """Have you type one line at a service that acks it or ends the chat first.

    Gives the ids of every line the service read, and you.
    """
    time = LoopTime()
    clock = SimClock(time)
    read: list[JsonValue] = []
    you = YouAtTerminal([], lambda session, frame: None, lambda s, f: [])
    you.add([you.line(START, None, "A made-up line.")])

    async def handle(connection: TerminalConnection) -> None:
        await connection.read_frame()
        await connection.attach(SESSION, False, ())
        while (frame := await connection.read_frame()) is not None:
            if frame.get("type") != "line":
                continue
            read.append(frame["id"])
            if not acks:
                return
            await connection.write({"type": "ack", "id": frame["id"]})

    async def whole() -> None:
        terminals = MemoryTerminals(clock, HexIds())
        assert await terminals.open(handle) is None
        using = asyncio.ensure_future(use_terminal(terminals.connect, clock, you))
        await asyncio.sleep(OPEN_EVERY_S + 1)
        using.cancel()
        await terminals.close()

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(time))
    return read, you


def test_a_line_with_its_ack_is_typed_once() -> None:
    read, you = _typed_lines(acks=True)
    assert read == ["line-1"]
    assert you.to_type == []


def test_a_line_with_no_ack_is_typed_again_with_its_id() -> None:
    # The chat ends before the ack, as when the service stops: the line is
    # typed again at the next chat, ten minutes on.
    read, you = _typed_lines(acks=False)
    assert read == ["line-1", "line-1"]
    assert [typed.frame for typed in you.to_type] == [
        {"type": "line", "id": "line-1", "text": "A made-up line."}
    ]


def test_a_question_shown_gets_what_you_type_for_it() -> None:
    asked: list[tuple[str, Frame]] = []
    time = LoopTime()
    clock = SimClock(time)

    def answer(session: str, frame: Frame) -> list[Typed]:
        asked.append((session, frame))
        return [you.line(clock.now(), None, "yes")]

    you = YouAtTerminal([], lambda session, frame: None, answer)
    question: Frame = {
        "type": "show",
        "kind": "approval_request",
        "text": "Made up.",
        "maybe_duplicate": False,
    }
    read: list[JsonValue] = []

    async def handle(connection: TerminalConnection) -> None:
        await connection.read_frame()
        await connection.attach(SESSION, False, ())
        await connection.write(question)
        while (frame := await connection.read_frame()) is not None:
            if frame.get("type") == "line":
                read.append(frame["text"])
                await connection.write({"type": "ack", "id": frame["id"]})

    async def whole() -> None:
        terminals = MemoryTerminals(clock, HexIds())
        assert await terminals.open(handle) is None
        using = asyncio.ensure_future(use_terminal(terminals.connect, clock, you))
        await asyncio.sleep(OPEN_EVERY_S - 1)
        using.cancel()
        await terminals.close()

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(time))
    assert asked == [(SESSION, question)]
    # Typed at once, in the chat the question was shown in.
    assert read == ["yes"]


def test_a_message_shown_as_you_leave_is_seen() -> None:
    # The service counts a message as shown once written, so one it writes
    # before it reads your bye is read before you go: in your own session
    # and in a job's.
    time = LoopTime()
    clock = SimClock(time)
    seen: list[tuple[str, Frame]] = []
    you = YouAtTerminal(
        [], lambda session, frame: seen.append((session, frame)), lambda s, f: []
    )
    late: Frame = {
        "type": "show",
        "kind": "reply",
        "text": "A made-up late reply.",
        "maybe_duplicate": False,
    }

    async def handle(connection: TerminalConnection) -> None:
        hello = await connection.read_frame()
        assert hello is not None
        session_id = str(hello["session"] or SESSION)
        lines = (WAITING,) if session_id == SESSION else ()
        await connection.attach(session_id, False, lines)
        while (frame := await connection.read_frame()) is not None:
            if frame == {"type": "bye"}:
                await connection.write(late)
                return

    async def whole() -> None:
        terminals = MemoryTerminals(clock, HexIds())
        assert await terminals.open(handle) is None
        using = asyncio.ensure_future(use_terminal(terminals.connect, clock, you))
        await asyncio.sleep(OPEN_EVERY_S / 2)
        using.cancel()
        await terminals.close()

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(time))
    assert seen == [(SESSION, late), ("made-up-job", late)]


def test_your_open_chat_reads_what_the_service_wrote_before_it_died() -> None:
    # A death stops the loop your terminal runs in, so what the service
    # wrote that you had not read is read then: each message shown, and
    # each question, whose answer you type at your next chat.
    time = LoopTime()
    clock = SimClock(time)
    seen: list[tuple[str, Frame]] = []
    answer = Typed(START, SESSION, {"type": "line", "id": "line-9", "text": "yes"})
    you = YouAtTerminal(
        [], lambda session, frame: seen.append((session, frame)), lambda s, f: [answer]
    )
    reply: Frame = {"type": "show", "kind": "reply", "text": "A made-up reply."}
    question: Frame = {
        "type": "show",
        "kind": "approval_request",
        "text": "A made-up question.",
    }
    ack: Frame = {"type": "ack", "id": "line-1"}
    written = asyncio.Event()

    async def handle(connection: TerminalConnection) -> None:
        await connection.read_frame()
        await connection.attach(SESSION, False, ())
        for frame in (reply, ack, question):
            await connection.write(frame)
        written.set()
        await asyncio.Event().wait()

    async def whole() -> None:
        terminals = MemoryTerminals(clock, HexIds())
        assert await terminals.open(handle) is None
        reader, writer = await terminals.connect()
        await write_frame(writer, {"v": 1, "type": "hello", "session": SESSION})
        await written.wait()
        you.open_chat = (reader, SESSION)
        read_left(you)
        await terminals.close()

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(time))
    assert seen == [(SESSION, reply), (SESSION, question)]
    assert you.to_type == [answer]
    assert you.open_chat is None
    # With no chat open, there is nothing to read.
    read_left(you)
    assert len(seen) == 2
