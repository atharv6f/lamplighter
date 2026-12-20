"""The fault switch: lines pass both ways until a test orders a fault."""

import asyncio
import json
import signal
import stat
import subprocess
import sys
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from lamplighter.adapters.owner_rpc import line_of
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.stream_lines import read_line
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import LinkHelloReturns
from tests.owner_link.fault_switch import APP_SOCKET, CONTROL_SOCKET, READY, FaultSwitch
from tests.owner_link.greeted import HELLO

# Far longer than any answer here takes, so only a hang reaches it.
WAIT_S = 10


class CountingService:
    """A made-up service that answers every request with how many it has seen."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    async def connection(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Answer each request on one connection."""
        while line := await read_line(reader):
            request = json.loads(line)
            self.seen.append(request["method"])
            answer = {
                "jsonrpc": "2.0",
                "id": request["id"],
                "result": {"seen": len(self.seen)},
            }
            writer.write(line_of(answer))
            await writer.drain()
        writer.close()


@asynccontextmanager
async def switched(folder: Path) -> AsyncGenerator[CountingService]:
    service = CountingService()
    behind = await asyncio.start_unix_server(service.connection, folder / "behind.sock")
    switch = FaultSwitch(folder / "behind.sock")
    apps = await asyncio.start_unix_server(switch.connection, folder / APP_SOCKET)
    control = await asyncio.start_unix_server(switch.control, folder / CONTROL_SOCKET)
    try:
        yield service
    finally:
        for server in (behind, apps, control):
            server.close()


async def ordered(folder: Path, order: JsonObject) -> JsonObject:
    reader, writer = await asyncio.open_unix_connection(folder / CONTROL_SOCKET)
    writer.write(line_of(order))
    answer = json.loads(await read_line(reader))
    writer.close()
    return answer


class App:
    """One app connection to the switch, sending requests by method."""

    def __init__(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self.reader, self.writer, self.sent = reader, writer, 0

    async def ask(self, method: str) -> JsonObject | None:
        """Send a request and give the next line back, or None once ended."""
        self.sent += 1
        request: JsonObject = {
            "jsonrpc": "2.0",
            "id": self.sent,
            "method": method,
            "params": {},
        }
        self.writer.write(line_of(request))
        await self.writer.drain()
        return await self.heard()

    async def heard(self) -> JsonObject | None:
        """Give the next line from the switch, or None once ended."""
        line = await asyncio.wait_for(read_line(self.reader), WAIT_S)
        return json.loads(line) if line else None


async def app(folder: Path) -> App:
    return App(*await asyncio.open_unix_connection(folder / APP_SOCKET))


def test_lines_pass_both_ways_while_nothing_is_ordered(short_tmp: Path) -> None:
    async def run() -> None:
        async with switched(short_tmp) as service:
            linked = await app(short_tmp)
            assert await linked.ask("status.get") == {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {"seen": 1},
            }
            assert service.seen == ["status.get"]

    asyncio.run(run())


def test_a_refusal_ordered_answers_once_without_the_service(short_tmp: Path) -> None:
    async def run() -> None:
        async with switched(short_tmp) as service:
            order = {"order": "refuse", "method": "status.get", "reason": "not_ready"}
            assert await ordered(short_tmp, order) == {"ok": True}
            linked = await app(short_tmp)
            refused = await linked.ask("status.get")
            assert refused is not None
            assert refused["id"] == 1
            assert '"reason":"not_ready"' in line_of(refused).decode()
            assert service.seen == []
            # An order is used once.
            assert (await linked.ask("status.get") or {}).get("result") == {"seen": 1}

    asyncio.run(run())


def test_the_orders_left_are_said_until_used_or_dropped(short_tmp: Path) -> None:
    async def run() -> None:
        async with switched(short_tmp):
            order = {"order": "refuse", "method": "status.get", "reason": "not_ready"}
            await ordered(short_tmp, order)
            assert await ordered(short_tmp, {"order": "left"}) == {
                "ok": True,
                "left": [{"order": "refuse", "method": "status.get"}],
            }
            await (await app(short_tmp)).ask("status.get")
            assert await ordered(short_tmp, {"order": "left"}) == {
                "ok": True,
                "left": [],
            }
            # Orders taken back are not made.
            await ordered(short_tmp, order)
            assert await ordered(short_tmp, {"order": "drop"}) == {"ok": True}
            answered = await (await app(short_tmp)).ask("status.get")
            assert answered is not None and "result" in answered

    asyncio.run(run())


def test_a_cut_before_ends_the_connection_and_the_service_never_hears(
    short_tmp: Path,
) -> None:
    async def run() -> None:
        async with switched(short_tmp) as service:
            await ordered(short_tmp, {"order": "cut_before", "method": "session.start"})
            linked = await app(short_tmp)
            assert await linked.ask("session.start") is None
            assert service.seen == []

    asyncio.run(run())


def test_a_cut_after_lets_the_service_act_and_loses_the_answer(short_tmp: Path) -> None:
    async def run() -> None:
        async with switched(short_tmp) as service:
            await ordered(short_tmp, {"order": "cut_after", "method": "session.start"})
            linked = await app(short_tmp)
            assert await linked.ask("session.start") is None
            assert service.seen == ["session.start"]

    asyncio.run(run())


def test_a_hold_delays_the_answer_that_long(short_tmp: Path) -> None:
    async def run() -> None:
        async with switched(short_tmp):
            await ordered(
                short_tmp, {"order": "hold", "method": "status.get", "seconds": 0.5}
            )
            linked = await app(short_tmp)
            began = time.monotonic()
            assert (await linked.ask("status.get") or {}).get("result") == {"seen": 1}
            assert time.monotonic() - began >= 0.5

    asyncio.run(run())


def test_a_line_sent_reaches_every_app_connection_as_it_is(short_tmp: Path) -> None:
    async def run() -> None:
        async with switched(short_tmp):
            first, second = await app(short_tmp), await app(short_tmp)
            # Each connection is open on the switch before the send.
            await first.ask("status.get")
            await second.ask("status.get")
            malformed = '{"jsonrpc": "2.0", "method": "watch.changes", "params": {'
            assert await ordered(short_tmp, {"order": "send", "line": malformed}) == {
                "ok": True
            }
            for linked in (first, second):
                line = await asyncio.wait_for(read_line(linked.reader), WAIT_S)
                assert line == malformed.encode() + b"\n"

    asyncio.run(run())


def test_an_order_that_cannot_be_made_is_refused_and_says_why(short_tmp: Path) -> None:
    async def run() -> None:
        async with switched(short_tmp) as service:
            for order in (
                {"order": "refuse", "method": "status.get", "reason": "made_up"},
                {"order": "explode", "method": "status.get"},
                {"order": "hold", "method": "status.get"},
                {"order": "send"},
            ):
                answer = await ordered(short_tmp, order)
                assert answer["ok"] is False
                assert isinstance(answer["problem"], str)
            # None of them was kept.
            linked = await app(short_tmp)
            assert (await linked.ask("status.get") or {}).get("result") == {"seen": 1}
            assert service.seen == ["status.get"]

    asyncio.run(run())


def test_the_switch_runs_as_a_command_before_the_fake_and_stops_on_sigterm(
    short_tmp: Path,
) -> None:
    fake_socket = short_tmp / "fake.sock"
    fake = subprocess.Popen(
        [sys.executable, "-m", "tests.owner_link.serve_fake", str(fake_socket)],
        stdout=subprocess.PIPE,
        text=True,
    )
    switch = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "tests.owner_link.fault_switch",
            str(fake_socket),
            str(short_tmp),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert fake.stdout is not None and switch.stdout is not None
        fake.stdout.readline()
        assert switch.stdout.readline().strip() == READY.format(
            app=short_tmp / APP_SOCKET,
            service=fake_socket,
            control=short_tmp / CONTROL_SOCKET,
        )
        # Only the owner may reach either socket.
        for name in (APP_SOCKET, CONTROL_SOCKET):
            assert stat.S_IMODE((short_tmp / name).stat().st_mode) == 0o600
        hello = asyncio.run(OwnerSocketClient(short_tmp / APP_SOCKET).hello(HELLO))
        assert isinstance(hello, LinkHelloReturns), hello
    finally:
        for process in (switch, fake):
            process.send_signal(signal.SIGTERM)
    assert switch.wait(timeout=WAIT_S) == 0
    assert fake.wait(timeout=WAIT_S) == 0
