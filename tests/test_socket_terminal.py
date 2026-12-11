"""The terminal's socket in the service: who may attach, the frames, each chat's lines.

Each test serves a real Unix socket in a short temporary folder, with the
service's answer to a chat on stores in memory, and plays the chat with a
plain connection that writes and reads frames.
"""

import asyncio
import dataclasses
import hashlib
import json
import os
import socket
import stat
from collections.abc import Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryOutbox,
)
from lamplighter.adapters.socket_terminal import (
    MAX_LINE_BYTES,
    MAX_PATH_BYTES,
    SOCKET_FILE,
    DiscardAsk,
    SocketTerminals,
    TerminalConnection,
    UndoAsk,
    read_peer_uid,
)
from lamplighter.adapters.stream_lines import WRITE_BOUND_S
from lamplighter.app.chat import NOT_A_ROOT, PRIVATE_LINE
from lamplighter.app.config import Instance
from lamplighter.app.safe_mode import SAFE_NOTICE
from lamplighter.app.terminal_link import (
    ATTACHED_ELSEWHERE,
    BAD_ID,
    ON_MAC_APP,
    ON_TELEGRAM,
    OTHER_VERSION,
    LinkParts,
    TerminalLink,
    other_version,
)
from lamplighter.core import OpenQuestions, ReplyPlaces, RunningSessions
from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED
from lamplighter.core.job_sessions import JobSessions
from lamplighter.ports import (
    RUN_STARTED,
    SUB_RUN_CHANNEL,
    Accepted,
    ApprovalAsk,
    DeliveryReceipt,
    Failure,
    Inbound,
    InboxEntry,
    JsonValue,
    NewEvent,
    Outbound,
    WorkspaceAsk,
    job_session_id,
    out_id_for,
    utc_text,
)
from tests.loop_kit import MAX_RECORD_BYTES
from tests.service_kit import until
from tests.test_job_runs import row_of as job_row
from tests.waiting_clock import WaitingClock

STATUS = "Up since made-up time."
UNDO_TEXT = "Made-up undo answer."
TERM = "sess-terminal"
QUESTION_ID = hashlib.sha256(b"made-up question").hexdigest()
QUESTION = Outbound(
    out_id=QUESTION_ID,
    session_id=TERM,
    kind="approval_request",
    text="Run it?",
    approval=ApprovalAsk(
        approval_id="approval-1",
        summary="Run it?",
        code_reason=None,
        expires_at="2030-01-01T00:00:00.000Z",
    ),
)
WAIT_S = 5.0
type Frame = dict[str, JsonValue]
LONG_HEAD = json.dumps({"type": "line", "id": "line-1", "text": "x"}).encode()


class FailingAccept:
    """An inbox whose `accept` can be held, or fail. Satisfies Inbox."""

    def __init__(self) -> None:
        self.failing = False
        # Set, `accept` waits for it before it saves.
        self.held: asyncio.Event | None = None
        self._inbox = InMemoryInbox(MAX_RECORD_BYTES)

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        if self.held is not None:
            await self.held.wait()
        if self.failing:
            return Failure(
                kind="unavailable", effect="none", message="made up", source="test"
            )
        return await self._inbox.accept(inbound)

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        return await self._inbox.pending()

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        return await self._inbox.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        return await self._inbox.session_of(channel, native_id)


@dataclass
class Served:
    """The service's side of the socket, with what it reads and wakes."""

    folder: Path
    refusing: str | None = None
    instance: Instance = "main"
    peer_uid: int = field(default_factory=os.getuid)
    # Its sleeps wait until a test moves it, as the bounds of a write do.
    clock: WaitingClock = field(default_factory=WaitingClock)
    working: set[str] = field(default_factory=lambda: set[str]())
    # Each undo asked for, which the link hands on whole.
    undo_asks: list[UndoAsk] = field(default_factory=lambda: list[UndoAsk]())
    # Each copy an open run holds, or None while that is not known.
    holders: dict[str, str] | None = None
    # Each discard asked for, which the link hands on whole.
    discard_asks: list[DiscardAsk] = field(default_factory=lambda: list[DiscardAsk]())
    # Each existing copy asked for, by id and privacy, and the answer to give.
    copy_asks: list[tuple[str, bool]] = field(
        default_factory=lambda: list[tuple[str, bool]]()
    )
    copy: WorkspaceAsk | str = "Made-up refusal of the copy."
    worker_woken: int = 0
    sender_woken: int = 0

    def __post_init__(self) -> None:
        self.log = InMemoryEventLog({}, MAX_RECORD_BYTES)
        self.inbox = FailingAccept()
        self.outbox = InMemoryOutbox(self.clock, MAX_RECORD_BYTES)
        self.questions = OpenQuestions()
        self.running = RunningSessions()
        self.ids = CountingIds()
        self.jobs = InMemoryJobLedger()
        self.path = self.folder / SOCKET_FILE
        self.link = TerminalLink(
            LinkParts(
                log=self.log,
                inbox=self.inbox,
                outbox=self.outbox,
                channels=ReplyPlaces(self.log, JobSessions(self.jobs)),
                questions=self.questions,
                running=self.running,
                ids=self.ids,
                wake_worker=self._wake_worker,
                wake_sender=self._wake_sender,
                is_working=lambda session_id: session_id in self.working,
                status=self._status,
                refusing=self.refusing,
                jobs=JobSessions(self.jobs),
                zone=lambda: ZoneInfo("Pacific/Chatham"),
                undo=self._undo,
                holders=lambda: self.holders,
                discard=self._discard,
                copy_for=self._copy_for,
                default_branches={"shop": "main"},
                instance=self.instance,
            )
        )
        self.terminals = SocketTerminals(
            self.path,
            self.clock,
            self.ids,
            os.getuid(),
            peer_uid=lambda connected: self.peer_uid,
        )

    def _wake_worker(self) -> None:
        self.worker_woken += 1

    async def _undo(self, connection: TerminalConnection, ask: UndoAsk) -> None:
        self.undo_asks.append(ask)
        await connection.end_undo(UNDO_TEXT)

    async def _discard(self, connection: TerminalConnection, ask: DiscardAsk) -> None:
        self.discard_asks.append(ask)
        await connection.answer_discard(f"Made-up discard of {ask.workspace}.")

    async def _copy_for(self, workspace_id: str, private: bool) -> WorkspaceAsk | str:
        self.copy_asks.append((workspace_id, private))
        return self.copy

    def _wake_sender(self) -> None:
        self.sender_woken += 1

    async def _status(self) -> str:
        return STATUS

    async def started(self, session_id: str, channel: str, private: bool) -> None:
        at = utc_text(self.clock.now())
        batch = [
            NewEvent(
                SESSION_STARTED,
                READ_VERSION[SESSION_STARTED],
                {"channel": channel, "mode": None},
                at,
            )
        ]
        if private:
            batch.append(NewEvent(RUN_STARTED, 2, {"private": True}, at, run_id="r1"))
        assert not isinstance(await self.log.append(session_id, batch, 0), Failure)

    async def pending(self) -> list[Inbound]:
        found = await self.inbox.pending()
        assert not isinstance(found, Failure)
        return [entry.inbound for entry in found]


class Chat:
    """One plain connection to the socket, as a chat would make."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader = reader
        self.writer = writer

    async def write(self, frame: Frame) -> None:
        await self.write_raw(json.dumps(frame).encode() + b"\n")

    async def write_raw(self, data: bytes) -> None:
        self.writer.write(data)
        await self.writer.drain()

    async def read(self) -> Frame | None:
        """Give the next frame, or None once the service has closed."""
        try:
            line = await asyncio.wait_for(self.reader.readline(), WAIT_S)
        except ConnectionResetError:
            return None
        return json.loads(line) if line else None

    async def hello(self, session: str | None, private: bool = False) -> Frame | None:
        await self.write(
            {"v": 1, "type": "hello", "session": session, "private": private}
        )
        return await self.read()


async def connect(served: Served) -> Chat:
    reader, writer = await asyncio.open_unix_connection(served.path, limit=1 << 22)
    return Chat(reader, writer)


def scene(served: Served, play: Coroutine[object, object, None]) -> None:
    """Serve the socket while `play` runs, then close it."""

    async def whole() -> None:
        assert await served.terminals.open(served.link.handle) is None
        try:
            await asyncio.wait_for(play, WAIT_S * 2)
        finally:
            await served.terminals.close()

    asyncio.run(whole())


def test_a_hello_with_no_session_attaches_a_new_one_and_shows_the_prompt(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        attached = await chat.hello(None)
        assert attached is not None
        assert attached["type"] == "attached"
        assert attached["lines"] == []
        session = attached["session"]
        assert isinstance(session, str)
        assert served.link.channel_of(session) is not None
        assert await chat.read() == {"type": "prompt"}
        # Replies that waited, and lines saved before, are looked at.
        assert (served.worker_woken, served.sender_woken) == (1, 1)

    scene(served, play())


def test_a_line_is_saved_before_its_ack_and_wakes_the_worker(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        await chat.read()
        await chat.write({"type": "line", "id": "line-1", "text": "Hello."})
        assert await chat.read() == {"type": "ack", "id": "line-1"}
        [row] = await served.pending()
        assert (row.channel, row.native_id, row.conversation) == (
            "terminal",
            "line-1",
            TERM,
        )
        assert (row.kind, row.text, row.private) == ("message", "Hello.", False)
        assert row.sender.verified
        # The intake wakes the worker once the ack is written.
        await until(lambda: served.worker_woken == 2, "wake the worker")

    scene(served, play())


def test_no_ack_comes_before_the_line_is_saved(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        await chat.read()
        served.inbox.held = asyncio.Event()
        await chat.write({"type": "line", "id": "line-1", "text": "Hello."})
        early = asyncio.ensure_future(chat.read())
        # The save is held, so the ack must wait for it.
        await asyncio.sleep(0.05)
        assert not early.done()
        served.inbox.held.set()
        assert await early == {"type": "ack", "id": "line-1"}
        assert [row.text for row in await served.pending()] == ["Hello."]

    scene(served, play())


def test_a_stop_is_saved_and_raises_the_session_s_stop_flag(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        await chat.read()
        await chat.write({"type": "stop"})
        acked = await chat.read()
        assert acked is not None and acked["type"] == "ack"
        [row] = await served.pending()
        assert (row.kind, row.command) == ("command", "stop")
        assert served.running.stop_asked(TERM)

    scene(served, play())


def test_a_second_chat_for_a_session_is_refused_until_the_first_leaves(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        first = await connect(served)
        await first.hello(TERM)
        second = await connect(served)
        assert await second.hello(TERM) == {
            "type": "refused",
            "text": ATTACHED_ELSEWHERE,
        }
        assert await second.read() is None
        await first.write({"type": "bye"})
        while served.link.channel_of(TERM) is not None:
            await asyncio.sleep(0.001)
        third = await connect(served)
        attached = await third.hello(TERM)
        assert attached is not None and attached["type"] == "attached"

    scene(served, play())


def test_a_peer_of_another_user_is_closed_with_no_answer(short_tmp: Path) -> None:
    served = Served(short_tmp, peer_uid=os.getuid() + 1)

    async def play() -> None:
        chat = await connect(served)
        assert await chat.hello(TERM) is None
        assert served.link.channel_of(TERM) is None
        assert served.worker_woken == 0

    scene(served, play())


def test_this_process_s_own_user_id_is_read_from_its_peer() -> None:
    near, far = socket.socketpair(socket.AF_UNIX)
    with near, far:
        assert read_peer_uid(near) == os.getuid()


@pytest.mark.parametrize(
    "hello",
    [
        {"v": 2, "type": "hello", "session": None, "private": False},
        # Another version's hello may carry other fields.
        {"v": 2, "type": "hello", "token": "made-up"},
        {"v": 0, "type": "status"},
    ],
)
def test_another_version_is_refused(short_tmp: Path, hello: Frame) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.write(hello)
        assert await chat.read() == {"type": "refused", "text": OTHER_VERSION}
        assert await chat.read() is None

    scene(served, play())


def test_a_session_id_that_breaks_the_id_rule_is_refused(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        refused = await chat.hello("../other")
        assert refused == {
            "type": "refused",
            "text": BAD_ID.format(session_id="../other"),
        }

    scene(served, play())


def test_a_session_on_telegram_is_refused(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        await served.started("sess-phone", "telegram", private=False)
        chat = await connect(served)
        assert await chat.hello("sess-phone") == {
            "type": "refused",
            "text": ON_TELEGRAM,
        }
        assert served.link.channel_of("sess-phone") is None

    scene(served, play())


def test_a_session_in_the_mac_app_is_refused(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        await served.started("sess-app", "mac", private=False)
        chat = await connect(served)
        assert await chat.hello("sess-app") == {"type": "refused", "text": ON_MAC_APP}
        assert served.link.channel_of("sess-app") is None

    scene(served, play())


def test_a_terminal_cannot_attach_to_a_sub_runs_child(short_tmp: Path) -> None:
    # Nothing the child says is shown but in its root's chat.
    served = Served(short_tmp)
    child = "c" + "1" * 24
    parent: JsonValue = {
        "session_id": TERM,
        "run_id": "r1",
        "intent_seq": 3,
        "kind": "read_pages",
        "depth": 1,
    }

    async def play() -> None:
        await served.started(TERM, "terminal", private=False)
        at = utc_text(served.clock.now())
        payload: dict[str, JsonValue] = {
            "channel": SUB_RUN_CHANNEL,
            "mode": None,
            "parent": parent,
        }
        started = NewEvent(SESSION_STARTED, READ_VERSION[SESSION_STARTED], payload, at)
        assert not isinstance(await served.log.append(child, [started], 0), Failure)
        chat = await connect(served)
        assert await chat.hello(child) == {
            "type": "refused",
            "text": NOT_A_ROOT.format(id=child, root=TERM),
        }
        assert served.link.channel_of(child) is None

    scene(served, play())


def test_a_private_session_gets_the_private_line_and_its_lines_are_private(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        await served.started(TERM, "terminal", private=True)
        chat = await connect(served)
        # Private from before, though this chat did not ask.
        attached = await chat.hello(TERM, private=False)
        assert attached is not None
        assert attached["lines"] == [PRIVATE_LINE]
        await chat.read()
        await chat.write({"type": "line", "id": "line-1", "text": "Hello."})
        await chat.read()
        [row] = await served.pending()
        assert row.private

    scene(served, play())


def test_a_chat_that_asks_to_be_private_is_so(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        attached = await chat.hello(None, private=True)
        assert attached is not None and attached["lines"] == [PRIVATE_LINE]

    scene(served, play())


def test_in_safe_mode_a_hello_is_refused_and_the_status_is_given(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp, refusing=SAFE_NOTICE)

    async def play() -> None:
        chat = await connect(served)
        assert await chat.hello(TERM) == {"type": "refused", "text": SAFE_NOTICE}
        asking = await connect(served)
        await asking.write({"v": 1, "type": "status"})
        assert await asking.read() == {"type": "status", "text": STATUS}
        assert await asking.read() is None

    scene(served, play())


@pytest.mark.parametrize(
    "sent",
    [
        b"not json\n",
        b"\xff\n",
        b"[1, 2]\n",
        # One byte longer than the longest line: JSON, padded with spaces.
        LONG_HEAD + b" " * (MAX_LINE_BYTES + 1 - len(LONG_HEAD)) + b"\n",
        json.dumps(
            {"type": "line", "id": "line-1", "text": "Hello.", "made_up": 1}
        ).encode()
        + b"\n",
        json.dumps({"type": "line", "id": "../bad", "text": "Hello."}).encode() + b"\n",
        json.dumps({"type": "line", "id": "line-1", "text": 7}).encode() + b"\n",
        json.dumps({"type": "dance"}).encode() + b"\n",
    ],
)
def test_a_frame_that_does_not_read_closes_the_chat_and_saves_nothing(
    short_tmp: Path, sent: bytes
) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        await chat.read()
        await chat.write_raw(sent)
        assert await chat.read() is None
        assert await served.pending() == []

    scene(served, play())


def test_a_line_of_the_longest_length_is_taken(short_tmp: Path) -> None:
    served = Served(short_tmp)
    head = json.dumps({"type": "line", "id": "line-1", "text": ""}).encode()
    text = "x" * (MAX_LINE_BYTES - len(head))

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        await chat.read()
        await chat.write({"type": "line", "id": "line-1", "text": text})
        assert await chat.read() == {"type": "ack", "id": "line-1"}

    scene(served, play())


def hello_line(length: int) -> bytes:
    """Give a chat's first frame of `length` bytes, padded with spaces."""
    head = json.dumps(
        {"v": 1, "type": "hello", "session": TERM, "private": False}
    ).encode()
    return head + b" " * (length - len(head)) + b"\n"


def test_a_first_frame_of_the_longest_length_is_taken(short_tmp: Path) -> None:
    # The socket takes the owner link's longer lines, so the first frame,
    # read before the wire is known, is held to this wire's own bound.
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.write_raw(hello_line(MAX_LINE_BYTES))
        attached = await chat.read()
        assert attached is not None and attached["type"] == "attached"

    scene(served, play())


def test_a_first_frame_one_byte_too_long_closes_the_chat(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.write_raw(hello_line(MAX_LINE_BYTES + 1))
        assert await chat.read() is None
        assert served.link.channel_of(TERM) is None

    scene(served, play())


def test_a_json_rpc_line_is_a_bad_first_frame_when_no_owner_link_is_served(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.write({"jsonrpc": "2.0", "id": 1, "method": "link.hello"})
        assert await chat.read() is None

    scene(served, play())


def test_a_message_to_an_attached_chat_is_shown_then_the_prompt(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)
    out = Outbound(out_id="o1", session_id=TERM, kind="reply", text="Answer 1.")

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        await chat.read()
        through = served.link.channel_of(TERM)
        assert through is not None
        served.working.add(TERM)
        # While the session is carried on, the prompt waits.
        assert isinstance(await through.send(out), DeliveryReceipt)
        served.working.clear()
        assert isinstance(await through.send(out), DeliveryReceipt)
        shown = {
            "type": "show",
            "kind": "reply",
            "text": "Answer 1.",
            "maybe_duplicate": False,
        }
        assert [await chat.read() for _ in range(3)] == [
            shown,
            shown,
            {"type": "prompt"},
        ]
        await served.link.show_line(TERM, "[model call 1]")
        assert await chat.read() == {"type": "line", "text": "[model call 1]"}

    scene(served, play())


def test_a_send_once_the_chat_has_gone_fails_with_nothing_shown(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)
    out = Outbound(out_id="o1", session_id=TERM, kind="reply", text="Answer 1.")

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        through = served.link.channel_of(TERM)
        assert through is not None
        chat.writer.close()
        while served.link.channel_of(TERM) is not None:
            await asyncio.sleep(0.001)
        sent = await through.send(out)
        assert isinstance(sent, Failure)
        assert (sent.kind, sent.effect) == ("unavailable", "none")

    scene(served, play())


def test_a_question_waiting_is_shown_again_to_a_chat_that_attaches(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)
    question = QUESTION

    async def play() -> None:
        await served.started(TERM, "terminal", private=False)
        assert await served.outbox.enqueue(question) is None
        assert await served.outbox.start_send(QUESTION_ID) is None
        receipt = DeliveryReceipt(at=utc_text(served.clock.now()))
        assert await served.outbox.mark_sent(QUESTION_ID, receipt) is None
        served.questions.put(TERM, "terminal", question)
        chat = await connect(served)
        await chat.hello(TERM)
        assert await chat.read() == {
            "type": "show",
            "kind": "approval_request",
            "text": "Run it?",
            "maybe_duplicate": True,
        }
        assert await chat.read() == {"type": "prompt"}

    scene(served, play())


def test_a_childs_question_waiting_is_shown_again_to_its_roots_chat(
    short_tmp: Path,
) -> None:
    # The root waits on its sub-run's child, whose question is in the
    # child's rows of the outbox.
    served = Served(short_tmp)
    question = dataclasses.replace(QUESTION, session_id="c" + "1" * 24)

    async def play() -> None:
        await served.started(TERM, "terminal", private=False)
        assert await served.outbox.enqueue(question) is None
        assert await served.outbox.start_send(QUESTION_ID) is None
        receipt = DeliveryReceipt(at=utc_text(served.clock.now()))
        assert await served.outbox.mark_sent(QUESTION_ID, receipt) is None
        served.questions.put(TERM, "terminal", question)
        chat = await connect(served)
        await chat.hello(TERM)
        assert await chat.read() == {
            "type": "show",
            "kind": "approval_request",
            "text": "Run it?",
            "maybe_duplicate": True,
        }

    scene(served, play())


def test_a_question_not_sent_yet_is_left_to_the_sender(short_tmp: Path) -> None:
    served = Served(short_tmp)
    question = QUESTION

    async def play() -> None:
        assert await served.outbox.enqueue(question) is None
        served.questions.put(TERM, "terminal", question)
        chat = await connect(served)
        await chat.hello(TERM)
        assert await chat.read() == {"type": "prompt"}

    scene(served, play())


def test_a_store_that_fails_under_a_chat_ends_the_link(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.hello(TERM)
        await chat.read()
        served.inbox.failing = True
        await chat.write({"type": "line", "id": "line-1", "text": "Hello."})
        failed = await asyncio.wait_for(served.link.until_failed(), WAIT_S)
        assert failed.message == "made up"
        assert await chat.read() is None

    scene(served, play())


def test_the_socket_is_ours_alone_and_gone_after_close(short_tmp: Path) -> None:
    served = Served(short_tmp)
    # A file left by a start that was killed.
    served.path.write_bytes(b"")
    os.umask(previous := os.umask(0o077))

    async def whole() -> None:
        os.umask(0o077)
        try:
            assert await served.terminals.open(served.link.handle) is None
        finally:
            os.umask(previous)
        mode = served.path.stat().st_mode
        assert stat.S_ISSOCK(mode)
        assert stat.S_IMODE(mode) & 0o077 == 0
        await served.terminals.close()
        assert not served.path.exists()

    asyncio.run(whole())


def test_a_socket_path_too_long_for_macos_is_refused(short_tmp: Path) -> None:
    # One byte too long for macOS, and short enough for Linux to take.
    room = MAX_PATH_BYTES + 1 - len(f"{short_tmp}//{SOCKET_FILE}")
    deep = short_tmp / ("d" * room)
    deep.mkdir()
    served = Served(deep)
    assert len(os.fsencode(served.path)) == MAX_PATH_BYTES + 1

    async def whole() -> None:
        opened = await served.terminals.open(served.link.handle)
        assert isinstance(opened, Failure)
        assert opened.message == (
            f"The socket's path {served.path} is longer than {MAX_PATH_BYTES} bytes."
        )
        assert not served.path.exists()

    asyncio.run(whole())


async def slow_reader(served: Served) -> Chat:
    # A small buffer, so the chat's side takes in little that it has not read.
    reader, writer = await asyncio.open_unix_connection(served.path, limit=1024)
    return Chat(reader, writer)


def test_a_chat_that_stops_reading_is_cut_off_and_holds_no_send(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)
    # Far more than a socket's buffers hold, so its write must wait.
    out = Outbound(
        out_id="o1", session_id=TERM, kind="reply", text="Made up. " * 400_000
    )

    async def play() -> None:
        chat = await slow_reader(served)
        await chat.hello(TERM)
        through = served.link.channel_of(TERM)
        assert through is not None
        # The chat reads nothing more, as one put in the background.
        sending = asyncio.ensure_future(through.send(out))
        await asyncio.sleep(0.05)
        assert not sending.done()
        await served.clock.advance(WRITE_BOUND_S)
        sent = await asyncio.wait_for(sending, WAIT_S)
        assert isinstance(sent, Failure)
        assert (sent.kind, sent.effect) == ("unavailable", "unknown")
        # Cut off: the link lets the chat go, and its socket is ended.
        await until(lambda: served.link.channel_of(TERM) is None, "drop the chat")

    scene(served, play())


def test_closing_with_a_chat_that_reads_nothing_ends_within_its_bound(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)
    out = Outbound(
        out_id="o1", session_id=TERM, kind="reply", text="Made up. " * 400_000
    )

    async def whole() -> None:
        assert await served.terminals.open(served.link.handle) is None
        chat = await slow_reader(served)
        await chat.hello(TERM)
        through = served.link.channel_of(TERM)
        assert through is not None
        # The prompt is read, so no other write is under way.
        assert await chat.read() == {"type": "prompt"}
        sending = asyncio.ensure_future(through.send(out))
        await asyncio.sleep(0.05)
        # The send is cancelled, as a stop cancels the sender, and what it
        # wrote stays waiting for the chat to read it.
        sending.cancel()
        await asyncio.gather(sending, return_exceptions=True)
        closing = asyncio.ensure_future(served.terminals.close())
        await asyncio.sleep(0.05)
        assert not closing.done()
        await served.clock.advance(WRITE_BOUND_S)
        await asyncio.wait_for(closing, WAIT_S)
        assert not served.path.exists()

    asyncio.run(whole())


def test_an_attaching_chat_is_told_of_each_job_result_waiting_for_a_terminal(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)
    for_terminal = dataclasses.replace(job_row(), deliver_to="terminal")
    later = "morning-notes@2026-11-26T08:30:00Z"
    for_phone = dataclasses.replace(
        job_row(),
        key=later,
        session_id=job_session_id(later),
        due_at="2026-11-26T08:30:00.000Z",
    )

    async def play() -> None:
        rows = (for_terminal, for_phone)
        assert await served.jobs.record_tick(rows, {}, ()) is None
        for row in rows:
            session = row.session_id or ""
            out_id = out_id_for(session, 1)
            out = Outbound(out_id=out_id, session_id=session, kind="reply", text="x")
            assert await served.outbox.enqueue(out) is None
        chat = await connect(served)
        attached = await chat.hello(None)
        assert attached is not None
        assert attached["lines"] == [
            "[Job morning-notes, due 2026-11-26 21:15, has a result waiting. Read it"
            f" with: lamplighter chat --session {for_terminal.session_id}]"
        ]

    scene(served, play())


def test_a_job_s_result_is_named_once_and_never_to_its_own_session(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp)
    first = dataclasses.replace(job_row(), deliver_to="terminal")
    later = "morning-notes@2026-11-26T08:30:00Z"
    second = dataclasses.replace(
        first,
        key=later,
        session_id=job_session_id(later),
        due_at="2026-11-26T08:30:00.000Z",
    )

    async def play() -> None:
        assert await served.jobs.record_tick((first, second), {}, ()) is None
        for row in (first, second):
            session = row.session_id or ""
            # Two results each: a reply and a notice after it.
            for seq in (1, 2):
                out_id = out_id_for(session, seq)
                out = Outbound(
                    out_id=out_id, session_id=session, kind="reply", text="x"
                )
                assert await served.outbox.enqueue(out) is None
        chat = await connect(served)
        attached = await chat.hello(first.session_id)
        assert attached is not None
        assert attached["lines"] == [
            "[Job morning-notes, due 2026-11-26 22:15, has a result waiting. Read it"
            f" with: lamplighter chat --session {second.session_id}]"
        ]

    scene(served, play())


def undo_plan(**changed: JsonValue) -> Frame:
    """Give an `undo_plan` frame of run 2 of the session, with `changed` in it."""
    frame: Frame = {
        "v": 1,
        "type": "undo_plan",
        "session": TERM,
        "run": 2,
        "and_later": True,
        "effect": None,
        "all": False,
    }
    frame.update(changed)
    return frame


def test_an_undo_ask_is_handed_on_whole_and_answered(short_tmp: Path) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.write(undo_plan())
        assert await chat.read() == {"type": "undo_done", "text": UNDO_TEXT}
        assert await chat.read() is None
        asking = await connect(served)
        await asking.write(undo_plan(run=None, and_later=False, effect=7, all=True))
        assert await asking.read() == {"type": "undo_done", "text": UNDO_TEXT}

    scene(served, play())
    assert served.undo_asks == [
        UndoAsk(1, TERM, 2, True, None, False),
        UndoAsk(1, TERM, None, False, 7, True),
    ]
    # An undo attaches no chat and saves nothing.
    assert served.link.channel_of(TERM) is None


@pytest.mark.parametrize(
    "ask",
    [
        undo_plan(run=True),
        undo_plan(effect=False),
        undo_plan(run="2"),
        undo_plan(session=None),
        undo_plan(and_later=1),
        undo_plan(all=None),
        undo_plan(made_up=1),
        {key: value for key, value in undo_plan().items() if key != "all"},
    ],
)
def test_an_undo_ask_that_does_not_read_is_closed_with_no_answer(
    short_tmp: Path, ask: Frame
) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.write(ask)
        assert await chat.read() is None

    scene(served, play())
    assert served.undo_asks == []


@pytest.mark.parametrize(
    "ask",
    [
        undo_plan(v=2),
        # Another version's ask may carry other fields.
        {"v": 2, "type": "undo_plan", "token": "made-up"},
    ],
)
def test_an_undo_ask_of_another_version_is_refused(short_tmp: Path, ask: Frame) -> None:
    served = Served(short_tmp)

    async def play() -> None:
        chat = await connect(served)
        await chat.write(ask)
        assert await chat.read() == {"type": "refused", "text": OTHER_VERSION}

    scene(served, play())
    assert served.undo_asks == []


def test_in_safe_mode_an_undo_is_refused(short_tmp: Path) -> None:
    served = Served(short_tmp, refusing=SAFE_NOTICE)

    async def play() -> None:
        chat = await connect(served)
        await chat.write(undo_plan())
        assert await chat.read() == {"type": "refused", "text": SAFE_NOTICE}

    scene(served, play())
    assert served.undo_asks == []


def test_a_chat_of_another_version_is_told_how_to_update_the_trial(
    short_tmp: Path,
) -> None:
    served = Served(short_tmp, instance="trial")
    hello: Frame = {"v": 0, "type": "hello", "session": None, "private": False}
    told = other_version("trial")
    assert told == (
        "The service runs a different version of this program. Run lamplighter"
        " service update, then lamplighter --config"
        " ~/lamplighter-service/trial.toml service restart."
    )

    async def play() -> None:
        chat = await connect(served)
        await chat.write(hello)
        assert await chat.read() == {"type": "refused", "text": told}

    scene(served, play())
