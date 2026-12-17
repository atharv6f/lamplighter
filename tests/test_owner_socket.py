"""The owner link's socket server, line by line: what each kind of line gets.

The link behind the server here is a stub whose calls wait until a test lets
each one go, so a test can see the order the server keeps: reads at once,
acts one at a time, the watch's messages after its snapshot.
"""

import asyncio
import dataclasses
import json
import logging
import os
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import CountingIds
from lamplighter.adapters.owner_rpc import NOT_A_REQUEST, REFUSED
from lamplighter.adapters.owner_socket import READS_AT_ONCE, WAITING_LINES
from lamplighter.adapters.socket_terminal import (
    SOCKET_FILE,
    SocketTerminals,
    TerminalConnection,
)
from lamplighter.adapters.stream_lines import WRITE_BOUND_S
from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import (
    FRAME_BYTES,
    OwnerLink,
    Refusal,
    StreamMessage,
    Watch,
    refusal,
)
from lamplighter.ports.owner_records import (
    LinkHelloParams,
    LinkHelloReturns,
    WatchChangesParams,
    WatchOpenReturns,
    WatchSignalParams,
)
from tests.owner_link.fake import FakeService
from tests.owner_link.greeted import HELLO
from tests.owner_link.samples import sample_record
from tests.owner_link.served import served
from tests.waiting_clock import WaitingClock

# Far longer than any answer here takes, so only a hang reaches it.
WAIT_S = 10
HELLO_REQUEST = {
    "jsonrpc": "2.0",
    "id": 0,
    "method": "link.hello",
    "params": owner_wire.to_wire(HELLO),
}
SNAPSHOT = sample_record(WatchOpenReturns)


class HeldStream:
    """A watch's stream whose messages the test puts in.

    None put in ends it on the service's side, and an exception put in is
    raised, as a bug in the stream would be.
    """

    def __init__(self) -> None:
        self.messages: asyncio.Queue[StreamMessage | Exception | None] = asyncio.Queue()
        self.closed = False

    async def next(self) -> StreamMessage | None:
        if self.closed:
            return None
        message = await self.messages.get()
        if isinstance(message, Exception):
            raise message
        return message

    async def close(self) -> None:
        self.closed = True
        self.messages.put_nowait(None)


@dataclass
class Calls:
    """What every connection's link was asked, shared with the test."""

    # A call whose tag is here waits until its event is set.
    gates: dict[str, asyncio.Event] = field(default_factory=dict[str, asyncio.Event])
    started: list[str] = field(default_factory=list[str])
    finished: list[str] = field(default_factory=list[str])
    cancelled: list[str] = field(default_factory=list[str])
    streams: list[HeldStream] = field(default_factory=list[HeldStream])
    # A call whose tag is here raises, as a bug or a failed store would.
    faults: set[str] = field(default_factory=set[str])
    # Text added to every answer, to make answers as long as a test needs.
    pad: str = ""
    # A call whose tag is here gives this refusal once it is let go.
    refusals: dict[str, Refusal] = field(default_factory=dict[str, Refusal])
    # What every watch opened gives first.
    snapshot: WatchOpenReturns = SNAPSHOT

    def hold(self, *tags: str) -> None:
        for tag in tags:
            self.gates[tag] = asyncio.Event()

    def let_go(self, tag: str) -> None:
        self.gates[tag].set()


class HeldLink:
    """A link that answers any call with its tag, once the test lets it go."""

    def __init__(self, calls: Calls) -> None:
        self.calls = calls

    async def hello(self, params: LinkHelloParams) -> LinkHelloReturns | Refusal:
        return FakeService().hello()

    async def read(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        if call == "watch.close":
            # As the link's own gate would, it takes no params.
            return refusal("bad_request", "made_up: no such field.") if params else {}
        return await self._held(params)

    async def act(self, call: str, params: JsonObject) -> JsonObject | Refusal:
        return await self._held(params)

    async def watch(self, after_pos: int | None) -> Watch | Refusal:
        stream = HeldStream()
        self.calls.streams.append(stream)
        return Watch(snapshot=self.calls.snapshot, stream=stream)

    async def _held(self, params: JsonObject) -> JsonObject | Refusal:
        tag = str(params["tag"])
        self.calls.started.append(tag)
        if tag in self.calls.faults:
            raise RuntimeError(f"made-up fault in {tag}")
        try:
            if tag in self.calls.gates:
                await self.calls.gates[tag].wait()
        except asyncio.CancelledError:
            self.calls.cancelled.append(tag)
            raise
        self.calls.finished.append(tag)
        return self.calls.refusals.get(tag) or {"tag": tag, "pad": self.calls.pad}


@dataclass
class Server:
    """The socket's server, with the owner link served by `HeldLink`s."""

    folder: Path
    peer_uid: int = field(default_factory=os.getuid)
    # Its sleeps wait until a test moves it, as the bound of a write does.
    clock: WaitingClock = field(default_factory=WaitingClock)
    calls: Calls = field(default_factory=Calls)
    links_made: int = 0
    chats: int = 0

    def __post_init__(self) -> None:
        self.path = self.folder / SOCKET_FILE
        self.terminals = SocketTerminals(
            self.path,
            self.clock,
            CountingIds(),
            os.getuid(),
            peer_uid=lambda connected: self.peer_uid,
            owner_link=self._new_link,
        )

    def _new_link(self) -> OwnerLink:
        self.links_made += 1
        return HeldLink(self.calls)

    async def chat(self, connection: TerminalConnection) -> None:
        self.chats += 1


class Client:
    """One plain connection to the socket, sending raw lines."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader = reader
        self.writer = writer

    async def send(self, message: dict[str, Any]) -> None:
        await self.send_raw(json.dumps(message).encode() + b"\n")

    async def send_raw(self, data: bytes) -> None:
        self.writer.write(data)
        await self.writer.drain()

    async def call(self, number: int, method: str, tag: str = "") -> None:
        params = {"tag": tag} if tag else {}
        await self.send(
            {"jsonrpc": "2.0", "id": number, "method": method, "params": params}
        )

    async def next(self) -> dict[str, Any] | None:
        """Give the next line the server sent, or None once it has closed."""
        try:
            line = await asyncio.wait_for(self.reader.readline(), WAIT_S)
        except ConnectionResetError:
            return None
        return json.loads(line) if line else None

    async def greeted(self) -> None:
        await self.send(HELLO_REQUEST)
        answer = await self.next()
        assert answer is not None and "result" in answer, answer


async def connect(server: Server, limit: int = 4 * FRAME_BYTES) -> Client:
    reader, writer = await asyncio.open_unix_connection(server.path, limit=limit)
    return Client(reader, writer)


async def until(holds: Callable[[], bool], what: str) -> None:
    for _ in range(WAIT_S * 1000):
        if holds():
            return
        await asyncio.sleep(0.001)
    raise AssertionError(f"timed out waiting to {what}")


def scene(server: Server, play: Coroutine[object, object, None]) -> None:
    """Serve the socket while `play` runs, then close it."""

    async def whole() -> None:
        assert await server.terminals.open(server.chat) is None
        try:
            await asyncio.wait_for(play, WAIT_S * 2)
        finally:
            await server.terminals.close()

    asyncio.run(whole())


def reason_of(answer: dict[str, Any] | None) -> str:
    assert answer is not None and "error" in answer, answer
    assert answer["error"]["code"] == REFUSED
    return answer["error"]["data"]["reason"]


def test_a_peer_of_another_user_gets_nothing_read_and_nothing_written(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp, peer_uid=os.getuid() + 1)

    async def play() -> None:
        client = await connect(server)
        await client.send(HELLO_REQUEST)
        assert await client.next() is None
        assert (server.links_made, server.chats) == (0, 0)

    scene(server, play())


@pytest.mark.parametrize("method", ["status.get", "session.send", "made_up.call"])
def test_a_call_before_hello_is_refused_then_the_connection_closed(
    short_tmp: Path, method: str
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.call(1, method, "c1")
        assert reason_of(await client.next()) == "bad_request"
        assert await client.next() is None
        assert server.calls.started == []

    scene(server, play())


def test_a_hello_of_the_wrong_form_is_refused_and_the_connection_stays(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.send({**HELLO_REQUEST, "params": {"protocols": "1"}})
        assert reason_of(await client.next()) == "bad_request"
        await client.greeted()

    scene(server, play())


@pytest.mark.parametrize("sent", [b"not json\n", b"\xff\n", b"[1, 2]\n", b"7\n"])
def test_a_line_that_is_not_a_json_object_closes_with_no_answer(
    short_tmp: Path, sent: bytes
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.send_raw(sent)
        assert await client.next() is None
        # The service goes on: a new connection is served.
        await (await connect(server)).greeted()

    scene(server, play())


@pytest.mark.parametrize(
    ("sent", "number"),
    [
        ({"jsonrpc": "2.0", "id": 7, "params": {}}, 7),
        ({"jsonrpc": "1.0", "id": "seven", "method": "status.get"}, "seven"),
        ({"jsonrpc": "2.0", "id": 7, "method": "status.get", "params": [1]}, 7),
        ({"jsonrpc": "2.0", "id": True, "method": "status.get"}, None),
    ],
)
def test_an_object_that_is_not_a_request_gets_an_error_and_stays_open(
    short_tmp: Path, sent: dict[str, Any], number: object
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.send(sent)
        answer = await client.next()
        assert answer is not None and answer["error"]["code"] == NOT_A_REQUEST
        assert answer["id"] == number
        await client.call(2, "status.get", "r2")
        assert await client.next() == {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"tag": "r2", "pad": ""},
        }

    scene(server, play())


def test_a_request_with_no_id_gets_no_answer_and_a_line_in_the_log(
    short_tmp: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        notice = {"jsonrpc": "2.0", "method": "status.get", "params": {"tag": "n"}}
        await client.send(notice)
        await client.call(2, "status.get", "r2")
        answer = await client.next()
        assert answer is not None and answer["id"] == 2
        assert server.calls.started == ["r2"]

    with caplog.at_level(logging.WARNING):
        scene(server, play())
    assert "Passed over a notification for 'status.get'." in caplog.messages


def padded_request(length: int) -> bytes:
    """Give a request line of `length` bytes before its line feed."""
    head = {"jsonrpc": "2.0", "id": 3, "method": "status.get"}
    empty = json.dumps({**head, "params": {"tag": "r3", "pad": ""}}).encode()
    pad = "x" * (length - len(empty))
    return json.dumps({**head, "params": {"tag": "r3", "pad": pad}}).encode() + b"\n"


def test_a_line_of_the_longest_length_is_taken(short_tmp: Path) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        line = padded_request(FRAME_BYTES)
        assert len(line) == FRAME_BYTES + 1
        await client.send_raw(line)
        answer = await client.next()
        assert answer is not None and answer["id"] == 3

    scene(server, play())


def test_a_line_one_byte_too_long_closes_with_no_answer(short_tmp: Path) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.send_raw(padded_request(FRAME_BYTES + 1))
        assert await client.next() is None
        assert server.calls.started == []
        await (await connect(server)).greeted()

    scene(server, play())


def pad_to_answer(server: Server, number: int, tag: str, length: int) -> None:
    """Pad every answer so the one to call `number` of `tag` is `length` bytes."""
    empty = {"jsonrpc": "2.0", "id": number, "result": {"tag": tag, "pad": ""}}
    server.calls.pad = "x" * (length - len(json.dumps(empty, separators=(",", ":"))))


@pytest.mark.parametrize("method", ["status.get", "session.send"])
def test_an_answer_of_the_longest_length_goes_out_whole(
    short_tmp: Path, method: str
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        pad_to_answer(server, 1, "c1", FRAME_BYTES)
        await client.call(1, method, "c1")
        answer = await client.next()
        assert answer is not None and answer["result"]["tag"] == "c1"

    scene(server, play())


@pytest.mark.parametrize(
    ("method", "effect"), [("status.get", "none"), ("session.send", "done")]
)
def test_an_answer_one_byte_too_long_is_refused_as_too_large_and_logged(
    short_tmp: Path, caplog: pytest.LogCaptureFixture, method: str, effect: str
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        pad_to_answer(server, 1, "c1", FRAME_BYTES + 1)
        await client.call(1, method, "c1")
        answer = await client.next()
        assert reason_of(answer) == "too_large"
        assert answer is not None and answer["id"] == 1
        # An act that ran says so, so the client does not send it again.
        assert answer["error"]["data"]["effect"] == effect
        # The connection goes on.
        server.calls.pad = ""
        await client.call(2, "status.get", "r2")
        assert await client.next() == {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"tag": "r2", "pad": ""},
        }

    with caplog.at_level(logging.ERROR):
        scene(server, play())
    assert [record.getMessage() for record in caplog.records] == [
        f"The answer to '{method}' is {FRAME_BYTES + 1} bytes, over the frame "
        f"of {FRAME_BYTES}; it was refused."
    ]


def test_a_refusal_too_long_keeps_its_own_effect(short_tmp: Path) -> None:
    server = Server(short_tmp)
    long = refusal("bad_request", "x" * FRAME_BYTES)
    server.calls.refusals["a1"] = dataclasses.replace(long, effect="unknown")

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.call(1, "session.send", "a1")
        answer = await client.next()
        assert reason_of(answer) == "too_large"
        assert answer is not None and answer["error"]["data"]["effect"] == "unknown"

    scene(server, play())


def test_a_snapshot_too_long_is_refused_and_opens_no_watch(short_tmp: Path) -> None:
    server = Server(short_tmp)
    # Far over the frame: each question is a few thousand bytes.
    server.calls.snapshot = dataclasses.replace(
        SNAPSHOT, questions=SNAPSHOT.questions * 1000
    )

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.call(1, "watch.open")
        assert reason_of(await client.next()) == "too_large"
        assert server.calls.streams[0].closed
        # The connection holds no watch, so it may open one again.
        server.calls.snapshot = SNAPSHOT
        await client.call(2, "watch.open")
        answer = await client.next()
        assert answer is not None and "result" in answer

    scene(server, play())


def test_a_stream_message_too_long_ends_the_connection_and_is_raised(
    short_tmp: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = Server(short_tmp)
    changes = sample_record(WatchChangesParams)
    # Far over the frame: each change is a few hundred bytes.
    huge = dataclasses.replace(changes, changes=changes.changes * 5000)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.call(1, "watch.open")
        assert await client.next() is not None
        server.calls.streams[0].messages.put_nowait(huge)
        assert await client.next() is None
        await until(lambda: faults_logged(caplog) != [], "raise the fault")

    with caplog.at_level(logging.ERROR):
        scene(server, play())
    [fault] = faults_logged(caplog)
    assert fault.startswith("A watch.changes message is ")
    assert fault.endswith(f"bytes, over the frame of {FRAME_BYTES}.")


def test_acts_are_done_one_at_a_time_in_order_while_reads_answer_at_once(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        server.calls.hold("a1")
        client = await connect(server)
        await client.greeted()
        await client.call(1, "session.send", "a1")
        await client.call(2, "session.stop", "a2")
        await client.call(3, "status.get", "r3")
        answer = await client.next()
        assert answer is not None and answer["id"] == 3
        assert server.calls.started == ["a1", "r3"]
        server.calls.let_go("a1")
        answers = [await client.next(), await client.next()]
        assert [a["id"] for a in answers if a is not None] == [1, 2]
        assert server.calls.finished == ["r3", "a1", "a2"]

    scene(server, play())


def test_a_slow_read_does_not_hold_the_next_one(short_tmp: Path) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        server.calls.hold("r1")
        client = await connect(server)
        await client.greeted()
        await client.call(1, "status.get", "r1")
        await client.call(2, "status.get", "r2")
        answer = await client.next()
        assert answer is not None and answer["id"] == 2
        server.calls.let_go("r1")
        answer = await client.next()
        assert answer is not None and answer["id"] == 1

    scene(server, play())


def test_at_most_eight_reads_are_at_work_at_once(short_tmp: Path) -> None:
    server = Server(short_tmp)
    tags = [f"r{n}" for n in range(READS_AT_ONCE + 1)]

    async def play() -> None:
        server.calls.hold(*tags)
        client = await connect(server)
        await client.greeted()
        for number, tag in enumerate(tags):
            await client.call(number, "status.get", tag)
        await until(lambda: len(server.calls.started) == READS_AT_ONCE, "start 8")
        await asyncio.sleep(0.05)
        assert server.calls.started == tags[:READS_AT_ONCE]
        server.calls.let_go("r0")
        await until(lambda: tags[-1] in server.calls.started, "start the ninth")

    scene(server, play())


def test_the_watch_gives_its_snapshot_then_its_stream_until_closed(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)
    signal = sample_record(WatchSignalParams)
    changes = sample_record(WatchChangesParams)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.send(
            {"jsonrpc": "2.0", "id": 1, "method": "watch.open", "params": {}}
        )
        assert await client.next() == {
            "jsonrpc": "2.0",
            "id": 1,
            "result": owner_wire.to_wire(SNAPSHOT),
        }
        stream = server.calls.streams[0]
        stream.messages.put_nowait(changes)
        stream.messages.put_nowait(signal)
        assert [await client.next(), await client.next()] == [
            {
                "jsonrpc": "2.0",
                "method": "watch.changes",
                "params": owner_wire.to_wire(changes),
            },
            {
                "jsonrpc": "2.0",
                "method": "watch.signal",
                "params": owner_wire.to_wire(signal),
            },
        ]
        await client.send(
            {"jsonrpc": "2.0", "id": 2, "method": "watch.open", "params": {}}
        )
        assert reason_of(await client.next()) == "already_watching"
        await client.call(3, "watch.close")
        assert await client.next() == {"jsonrpc": "2.0", "id": 3, "result": {}}
        assert stream.closed
        await client.call(4, "watch.open")
        answer = await client.next()
        assert answer is not None and answer["id"] == 4 and "result" in answer

    scene(server, play())


def test_a_client_that_goes_lets_its_act_finish_and_drops_the_rest(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        server.calls.hold("a1", "r1")
        client = await connect(server)
        await client.greeted()
        await client.call(1, "watch.open")
        assert await client.next() is not None
        await client.call(2, "session.send", "a1")
        await client.call(3, "session.stop", "a2")
        await client.call(4, "status.get", "r1")
        await until(lambda: "r1" in server.calls.started, "start the read")
        client.writer.close()
        await until(lambda: server.calls.streams[0].closed, "close the watch")
        await until(lambda: server.calls.cancelled == ["r1"], "cancel the read")
        server.calls.let_go("a1")
        await until(lambda: "a1" in server.calls.finished, "finish the act")
        await asyncio.sleep(0.05)
        assert "a2" not in server.calls.started

    scene(server, play())


def test_a_close_of_the_server_ends_the_act_at_work_as_a_kill_would(
    short_tmp: Path,
) -> None:
    # An act that waits for a turn to end would otherwise run once the
    # service's workers have ended.
    server = Server(short_tmp)

    async def whole() -> None:
        assert await server.terminals.open(server.chat) is None
        server.calls.hold("a1")
        client = await connect(server)
        await client.greeted()
        await client.call(1, "session.send", "a1")
        await until(lambda: "a1" in server.calls.started, "start the act")
        await asyncio.wait_for(server.terminals.close(), WAIT_S)
        assert server.calls.cancelled == ["a1"]
        assert server.calls.finished == []

    asyncio.run(whole())


def test_a_client_that_stops_reading_is_cut_off_and_holds_nothing(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)
    # Far more than a socket's buffers hold, so the writes must wait.
    server.calls.pad = "x" * (FRAME_BYTES // 2)
    signal = sample_record(WatchSignalParams)

    async def play() -> None:
        server.calls.hold("a1")
        client = await connect(server, limit=1024)
        await client.greeted()
        await client.call(1, "watch.open")
        for number in range(2, 22):
            await client.call(number, "status.get", f"r{number}")
        await client.call(22, "session.send", "a1")
        await until(lambda: len(server.calls.finished) == 20, "answer every read")
        # More messages than the writer's queue holds, so the copy waits.
        stream = server.calls.streams[0]
        for _ in range(WAITING_LINES * 2):
            stream.messages.put_nowait(signal)
        # The client reads nothing more, as one put in the background.
        await asyncio.sleep(0.05)
        assert not stream.messages.empty() and not stream.closed
        await server.clock.advance(WRITE_BOUND_S)
        await until(lambda: stream.closed, "end the connection")
        # The act at work finishes, and its answer, with nowhere to go,
        # holds nothing up: every task of the connection ends.
        server.calls.let_go("a1")
        await until(lambda: serving_tasks() == [], "end every task")
        assert "a1" in server.calls.finished
        await (await connect(server)).greeted()

    scene(server, play())


def faults_logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Give the text of every exception the event loop logged."""
    return [
        str(record.exc_info[1])
        for record in caplog.records
        if record.exc_info is not None and record.exc_info[1] is not None
    ]


def test_a_read_that_raises_ends_the_connection_and_is_raised(
    short_tmp: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        server.calls.faults.add("r1")
        client = await connect(server)
        await client.greeted()
        await client.call(1, "status.get", "r1")
        assert await client.next() is None
        await until(lambda: faults_logged(caplog) != [], "raise the fault")
        await (await connect(server)).greeted()

    with caplog.at_level(logging.ERROR):
        scene(server, play())
    assert faults_logged(caplog) == ["made-up fault in r1"]


def test_an_act_that_raises_ends_the_connection_and_drops_the_acts_behind(
    short_tmp: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        server.calls.faults.add("a1")
        client = await connect(server)
        await client.greeted()
        await client.call(1, "session.send", "a1")
        await client.call(2, "session.stop", "a2")
        assert await client.next() is None
        await until(lambda: faults_logged(caplog) != [], "raise the fault")
        assert "a2" not in server.calls.started
        await (await connect(server)).greeted()

    with caplog.at_level(logging.ERROR):
        scene(server, play())
    assert faults_logged(caplog) == ["made-up fault in a1"]


def test_a_stream_that_raises_ends_the_connection_and_is_raised(
    short_tmp: Path, caplog: pytest.LogCaptureFixture
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.call(1, "watch.open")
        assert await client.next() is not None
        server.calls.streams[0].messages.put_nowait(RuntimeError("made-up fault"))
        assert await client.next() is None
        await until(lambda: faults_logged(caplog) != [], "raise the fault")

    with caplog.at_level(logging.ERROR):
        scene(server, play())
    assert faults_logged(caplog) == ["made-up fault"]


def test_a_stream_that_ends_on_the_service_s_side_ends_the_connection(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.call(1, "watch.open")
        assert await client.next() is not None
        server.calls.streams[0].messages.put_nowait(None)
        assert await client.next() is None
        again = await connect(server)
        await again.greeted()
        await again.call(1, "watch.open")
        answer = await again.next()
        assert answer is not None and "result" in answer

    scene(server, play())


def test_watch_close_passes_the_links_gates(short_tmp: Path) -> None:
    # The fake lists no watch yet, so its gates refuse the call.
    async def play(path: Path) -> list[str]:
        reader, writer = await asyncio.open_unix_connection(path)
        client = Client(reader, writer)
        await client.greeted()
        await client.call(1, "watch.close")
        await client.send(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "watch.close",
                "params": {"made_up_field": 1},
            }
        )
        reasons = [reason_of(await client.next()), reason_of(await client.next())]
        writer.close()
        return reasons

    with served(short_tmp, FakeService().connect) as path:
        assert asyncio.run(play(path)) == ["not_offered", "not_offered"]


def test_a_chats_first_frame_goes_to_the_chat_beside_the_owner_link(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.send({"v": 1, "type": "hello", "session": None})
        await until(lambda: server.chats == 1, "hand the chat on")
        assert server.links_made == 0

    scene(server, play())


def serving_tasks() -> list[str]:
    """Give the tasks still at work for any owner link connection."""
    names = [
        getattr(task.get_coro(), "__qualname__", "") for task in asyncio.all_tasks()
    ]
    return [name for name in names if name.startswith("OwnerConnection.")]


def test_a_watch_close_the_link_refuses_leaves_the_watch_open(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = await connect(server)
        await client.greeted()
        await client.call(1, "watch.open")
        assert await client.next() is not None
        await client.send(
            {"jsonrpc": "2.0", "id": 2, "method": "watch.close", "params": {"a": 1}}
        )
        assert reason_of(await client.next()) == "bad_request"
        stream = server.calls.streams[0]
        assert not stream.closed
        stream.messages.put_nowait(sample_record(WatchSignalParams))
        message = await client.next()
        assert message is not None and message["method"] == "watch.signal"

    scene(server, play())
