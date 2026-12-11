"""The guard as a server on this machine's loopback: what it lets through or not."""

import asyncio
import io
import ipaddress
import json
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

from lamplighter.adapters.browser import egress_guard
from lamplighter.adapters.browser.egress_guard import Config, Limits, Streams, serve

LOOPBACK = "127.0.0.1"
FIXTURE_PAGES = Path("/made-up/not-used")
GUARD_FILE = Path(egress_guard.__file__)

type Scene = Callable[["Guarded"], Awaitable[None]]


class Guarded:
    """A guard in front of a made-up server, with what it said and looked up."""

    def __init__(self, upstream_port: int, answers: dict[str, list[list[str]]]) -> None:
        self.out = io.StringIO()
        self.looked_up: list[str] = []
        self.upstream_port = upstream_port
        self.answers = answers
        self.port = 0
        self.lookup_seconds = 0.0

    async def lookup(self, host: str) -> list[str]:
        self.looked_up.append(host)
        await asyncio.sleep(self.lookup_seconds)
        answers = self.answers.get(host)
        if not answers:
            raise OSError("no such made-up name")
        return answers.pop(0) if len(answers) > 1 else answers[0]

    async def connect(self, address: str, port: int) -> Streams:
        # Every allowed address is this machine, where the made-up server
        # listens on a port of its own and not on the web's.
        assert address == LOOPBACK and port in (80, 443)
        return await asyncio.open_connection(LOOPBACK, self.upstream_port)

    def lines(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in self.out.getvalue().splitlines()]

    def events(self) -> list[tuple[object, ...]]:
        return [
            (line["event"], line.get("host"), line.get("why") or line.get("port"))
            for line in self.lines()
        ]

    async def ask(self, head: bytes, then: bytes = b"") -> tuple[bytes, Streams]:
        reader, writer = await asyncio.open_connection(LOOPBACK, self.port)
        writer.write(head + then)
        await writer.drain()
        answer = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
        return answer, (reader, writer)


async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    # The made-up server: it sends back what it reads, as it reads it. Told
    # to talk, it sends a byte every 0.1 seconds, six times, as a slow
    # download does while nothing goes up.
    try:
        while chunk := await reader.read(65_536):
            if chunk == b"talk":
                for _ in range(6):
                    writer.write(b"t")
                    await writer.drain()
                    await asyncio.sleep(0.1)
                continue
            writer.write(chunk)
            await writer.drain()
    finally:
        writer.close()


DEFAULT_LIMITS = Limits()


async def closed(reader: asyncio.StreamReader) -> bool:
    # A guard that closes with bytes it has not read sends a reset, and
    # one that has read them all sends an end: either is a close. On a Mac
    # a write after the reset fails with a broken pipe, and the stream
    # gives that failure to the read in place of the reset.
    try:
        return await asyncio.wait_for(reader.read(), 5) == b""
    except (ConnectionResetError, BrokenPipeError):
        return True


def run(
    scene: Scene,
    config: Config | None = None,
    limits: Limits = DEFAULT_LIMITS,
    answers: dict[str, list[list[str]]] | None = None,
    address_ok: Callable[[str], bool] = lambda address: address == LOOPBACK,
    lookup_seconds: float = 0.0,
    made_up_server: Callable[
        [asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]
    ] = echo,
) -> Guarded:
    async def main() -> Guarded:
        upstream = await asyncio.start_server(made_up_server, LOOPBACK, 0)
        port = upstream.sockets[0].getsockname()[1]
        guarded = Guarded(port, answers or {"shop.example": [[LOOPBACK]]})
        guarded.lookup_seconds = lookup_seconds
        server = await serve(
            config or Config(None, (), 1_000_000, None),
            guarded.lookup,
            address_ok,
            guarded.out,
            LOOPBACK,
            0,
            limits,
            guarded.connect,
        )
        guarded.port = server.sockets[0].getsockname()[1]
        try:
            await asyncio.wait_for(scene(guarded), 10)
        finally:
            server.close()
            upstream.close()
        return guarded

    return asyncio.run(main())


CONNECT = b"CONNECT shop.example:443 HTTP/1.1\r\nHost: shop.example:443\r\n\r\n"


def test_a_connect_to_a_public_name_is_a_tunnel_both_ways() -> None:
    async def scene(guarded: Guarded) -> None:
        answer, (reader, writer) = await guarded.ask(CONNECT)
        assert answer == b"HTTP/1.1 200 Connection established\r\n\r\n"
        writer.write(b"made-up bytes")
        assert await reader.readexactly(13) == b"made-up bytes"
        writer.close()

    guarded = run(scene)
    assert guarded.events()[:2] == [
        ("listening", None, None),
        ("allowed", "shop.example", 443),
    ]


def test_a_refused_connect_gets_403_and_its_reason() -> None:
    async def scene(guarded: Guarded) -> None:
        for target in (b"shop.example:8443", b"127.1:443", b"tracker.example:443"):
            head = b"CONNECT " + target + b" HTTP/1.1\r\n\r\n"
            answer, (_, writer) = await guarded.ask(head)
            assert answer.startswith(b"HTTP/1.1 403 Forbidden\r\n")
            writer.close()

    site = Config(frozenset({"shop.example"}), (), 1_000_000, None)
    guarded = run(scene, config=site)
    assert guarded.events()[1:] == [
        ("refused", "shop.example", "port"),
        ("refused", "127.1", "ip_literal"),
        ("refused", "tracker.example", "not_on_list"),
    ]
    assert guarded.looked_up == []


def test_a_name_is_looked_up_once_for_the_guards_life() -> None:
    # The second answer would point the name at a neighbour.
    answers = {"shop.example": [[LOOPBACK], ["10.0.0.7"]]}

    async def scene(guarded: Guarded) -> None:
        for _ in range(3):
            answer, (_, writer) = await guarded.ask(CONNECT)
            assert answer.startswith(b"HTTP/1.1 200")
            writer.close()

    guarded = run(scene, answers=answers)
    assert guarded.looked_up == ["shop.example"]


def test_a_name_whose_answer_is_not_public_stays_refused() -> None:
    answers = {"shop.example": [["10.0.0.7"], [LOOPBACK]]}

    async def scene(guarded: Guarded) -> None:
        for _ in range(2):
            answer, (_, writer) = await guarded.ask(CONNECT)
            assert answer.startswith(b"HTTP/1.1 403")
            writer.close()

    guarded = run(scene, answers=answers)
    assert guarded.looked_up == ["shop.example"]
    assert guarded.events()[1:] == [("refused", "shop.example", "not_public")] * 2


def test_a_refused_network_and_a_failed_lookup_are_refused() -> None:
    async def scene(guarded: Guarded) -> None:
        for host in (b"shop.example", b"gone.example"):
            head = b"CONNECT " + host + b":443 HTTP/1.1\r\n\r\n"
            answer, (_, writer) = await guarded.ask(head)
            assert answer.startswith(b"HTTP/1.1 403")
            writer.close()

    refused = Config(None, (ipaddress.IPv4Network("127.0.0.0/8"),), 1_000_000, None)
    guarded = run(scene, config=refused)
    assert guarded.events()[1:] == [
        ("refused", "shop.example", "refused_network"),
        ("refused", "gone.example", "lookup"),
    ]


def test_a_plain_request_is_passed_on_without_the_proxys_headers() -> None:
    head = (
        b"GET http://shop.example/made-up?q=1 HTTP/1.1\r\nHost: shop.example\r\n"
        b"Proxy-Authorization: Basic bWFkZS11cA==\r\nConnection: X-Hop\r\n"
        b"X-Hop: 1\r\nAccept: */*\r\n\r\n"
    )

    async def scene(guarded: Guarded) -> None:
        # The made-up server echoes, so the answer is what was passed on.
        answer, (_, writer) = await guarded.ask(head)
        assert answer == (
            b"GET /made-up?q=1 HTTP/1.1\r\nHost: shop.example\r\nAccept: */*\r\n"
            b"Connection: close\r\n\r\n"
        )
        writer.close()

    guarded = run(scene)
    assert ("allowed", "shop.example", 80) in guarded.events()
    assert "made-up?q=1" not in guarded.out.getvalue()


def test_a_bad_request_line_or_a_slow_head_is_refused() -> None:
    async def scene(guarded: Guarded) -> None:
        for head in (b"GET / HTTP/1.1\r\n\r\n", b"CONNECT shop.example:443\r\n\r\n"):
            answer, (_, writer) = await guarded.ask(head)
            assert answer.startswith(b"HTTP/1.1 403")
            writer.close()
        reader, writer = await asyncio.open_connection(LOOPBACK, guarded.port)
        writer.write(b"CONNECT shop.example:443 HTTP/1.1\r\n")
        assert await closed(reader)
        writer.close()

    guarded = run(scene, limits=Limits(head_seconds=0.2))
    assert [event[2] for event in guarded.events()[1:]] == [
        "request",
        "request",
        "request",
    ]


def test_at_the_cap_every_connection_is_closed_and_new_ones_refused() -> None:
    async def scene(guarded: Guarded) -> None:
        _, (reader, writer) = await guarded.ask(CONNECT)
        writer.write(b"x" * 600)
        assert await closed(reader)
        writer.close()
        reader, writer = await asyncio.open_connection(LOOPBACK, guarded.port)
        writer.write(CONNECT)
        assert await closed(reader)
        writer.close()

    guarded = run(scene, config=Config(None, (), 500, None))
    events = [event[0] for event in guarded.events()]
    assert events == ["listening", "allowed", "cap", "refused"]
    assert guarded.lines()[-1]["why"] == "cap"


def test_more_open_connections_than_the_limit_are_refused() -> None:
    async def scene(guarded: Guarded) -> None:
        _, (_, first) = await guarded.ask(CONNECT)
        reader, writer = await asyncio.open_connection(LOOPBACK, guarded.port)
        writer.write(CONNECT)
        assert await closed(reader)
        writer.close()
        first.close()

    guarded = run(scene, limits=Limits(most_open=1))
    assert guarded.events()[-1] == ("refused", None, "too_many")


def test_an_idle_connection_is_closed_and_a_busy_one_kept() -> None:
    async def scene(guarded: Guarded) -> None:
        _, (reader, writer) = await guarded.ask(CONNECT)
        # Bytes go up every 0.1 seconds for longer than the idle time.
        for _ in range(5):
            writer.write(b"x")
            assert await reader.readexactly(1) == b"x"
            await asyncio.sleep(0.1)
        assert await closed(reader)
        writer.close()

    run(scene, limits=Limits(idle_seconds=0.3))


def test_a_download_with_nothing_going_up_is_not_idle() -> None:
    async def scene(guarded: Guarded) -> None:
        _, (reader, writer) = await guarded.ask(CONNECT, b"talk")
        assert await asyncio.wait_for(reader.readexactly(6), 5) == b"tttttt"
        assert await closed(reader)
        writer.close()

    run(scene, limits=Limits(idle_seconds=0.3))


def test_a_trial_is_answered_from_its_pages_and_never_connects(tmp_path: Path) -> None:
    shop = tmp_path / "shop.fixture.invalid"
    shop.mkdir()
    (shop / "index.html").write_text("<p>Made-up page</p>")

    async def scene(guarded: Guarded) -> None:
        head = b"GET http://shop.fixture.invalid/ HTTP/1.1\r\n\r\n"
        answer, (reader, writer) = await guarded.ask(head)
        assert answer == (
            b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
            b"Content-Length: 19\r\nConnection: close\r\n\r\n"
        )
        assert await reader.readexactly(19) == b"<p>Made-up page</p>"
        writer.close()
        for head in (
            b"GET http://shop.fixture.invalid/gone.html HTTP/1.1\r\n\r\n",
            b"CONNECT shop.example:443 HTTP/1.1\r\n\r\n",
        ):
            answer, (_, writer) = await guarded.ask(head)
            assert answer.startswith(b"HTTP/1.1 404 Not Found\r\n")
            writer.close()

    guarded = run(scene, config=Config(None, (), 1_000_000, tmp_path))
    assert guarded.events() == [
        ("listening", None, None),
        ("page", "shop.fixture.invalid", None),
        ("missing", "shop.fixture.invalid", None),
        ("missing", "shop.example", None),
    ]
    assert guarded.lines()[0]["mode"] == "fixture"
    assert guarded.lines()[1]["bytes"] == 19
    assert guarded.looked_up == []


def test_the_guard_ends_when_its_input_ends() -> None:
    config = json.dumps({"mode": "fixture", "cap_bytes": 1})
    guard = subprocess.Popen(
        [sys.executable, "-I", "-u", str(GUARD_FILE), config],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        assert guard.stdout is not None and guard.stdin is not None
        first = json.loads(guard.stdout.readline())
        assert (first["event"], first["mode"]) == ("listening", "fixture")
        guard.stdin.close()
        assert guard.wait(timeout=10) == 0
    finally:
        guard.kill()


def test_a_trial_answers_only_a_get_and_counts_its_pages_against_the_cap(
    tmp_path: Path,
) -> None:
    shop = tmp_path / "shop.fixture.invalid"
    shop.mkdir()
    (shop / "index.html").write_text("<p>Made-up page</p>")

    async def scene(guarded: Guarded) -> None:
        post = b"POST http://shop.fixture.invalid/ HTTP/1.1\r\n\r\n"
        answer, (_, writer) = await guarded.ask(post)
        assert answer.startswith(b"HTTP/1.1 404 Not Found\r\n")
        writer.close()
        get = b"GET http://shop.fixture.invalid/ HTTP/1.1\r\n\r\n"
        reader, writer = await asyncio.open_connection(LOOPBACK, guarded.port)
        writer.write(get)
        assert await closed(reader)
        writer.close()

    guarded = run(scene, config=Config(None, (), 10, tmp_path))
    assert [event[0] for event in guarded.events()] == ["listening", "missing", "cap"]


def test_connections_that_come_together_share_one_lookup() -> None:
    # Were each to look the name up, the second answer, public, would let
    # the second connection through although the first answer refused it.
    answers = {"shop.example": [["10.0.0.7"], [LOOPBACK]]}

    async def scene(guarded: Guarded) -> None:
        async def one() -> bytes:
            answer, (_, writer) = await guarded.ask(CONNECT)
            writer.close()
            return answer

        answers = await asyncio.gather(one(), one(), one())
        assert all(answer.startswith(b"HTTP/1.1 403") for answer in answers)

    guarded = run(scene, answers=answers, lookup_seconds=0.2)
    assert guarded.looked_up == ["shop.example"]


def test_a_server_that_stops_reading_is_cut_at_the_idle_time() -> None:
    # The browser sends far more than the buffers hold to a server that
    # has stopped reading. Its place among the open connections must come
    # free, or a page could hold every place for the guard's life. And
    # both of the guard's sockets must close at once, not wait to flush to
    # a server that never reads, or each such page would keep two open.
    async def stops_reading(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        await reader.read(1)
        await asyncio.sleep(5)
        writer.close()

    async def scene(guarded: Guarded) -> None:
        _, (reader, writer) = await guarded.ask(CONNECT)
        sending = asyncio.ensure_future(_send_much(writer))
        await asyncio.sleep(0.1)
        sending_fds = _open_files()
        assert await closed(reader)
        sending.cancel()
        writer.close()
        await asyncio.sleep(0.1)
        # This test's own socket and the guard's two are closed. The
        # made-up server's is still open, as it sleeps.
        assert _open_files() == sending_fds - 3
        answer, (_, again) = await guarded.ask(CONNECT)
        assert answer.startswith(b"HTTP/1.1 200")
        again.close()

    no_cap = Config(None, (), 10**9, None)
    limits = Limits(idle_seconds=0.5, most_open=1)
    guarded = run(scene, config=no_cap, limits=limits, made_up_server=stops_reading)
    assert "cap" not in [event[0] for event in guarded.events()]


def _open_files() -> int:
    return len(os.listdir("/dev/fd"))


async def _send_much(writer: asyncio.StreamWriter) -> None:
    for _ in range(200):
        writer.write(b"x" * 65_536)
        await writer.drain()


def test_a_plain_requests_head_counts_against_the_cap() -> None:
    long_header = b"X-Made-Up: " + b"y" * 2_000 + b"\r\n"
    head = b"GET http://shop.example/ HTTP/1.1\r\n" + long_header + b"\r\n"

    async def scene(guarded: Guarded) -> None:
        reader, writer = await asyncio.open_connection(LOOPBACK, guarded.port)
        writer.write(head)
        assert await closed(reader)
        writer.close()

    guarded = run(scene, config=Config(None, (), 1_000, None))
    assert [event[0] for event in guarded.events()] == ["listening", "cap", "refused"]
    assert guarded.looked_up == []


def test_a_name_or_an_address_a_lookup_cannot_read_is_refused_and_logged() -> None:
    long_label = b"a" * 64 + b".example"

    async def scene(guarded: Guarded) -> None:
        for head in (
            b"CONNECT a..example:443 HTTP/1.1\r\n\r\n",
            b"CONNECT " + long_label + b":443 HTTP/1.1\r\n\r\n",
            b"CONNECT shop.example:" + b"4" * 5_000 + b" HTTP/1.1\r\n\r\n",
            b"GET http://[made-up/ HTTP/1.1\r\n\r\n",
        ):
            answer, (_, writer) = await guarded.ask(head)
            assert answer.startswith(b"HTTP/1.1 403"), head
            writer.close()

    guarded = run(scene)
    assert guarded.events()[1:] == [
        ("refused", "a..example", "request"),
        ("refused", long_label.decode(), "request"),
        ("refused", "shop.example", "port"),
        ("refused", None, "request"),
    ]
    assert guarded.looked_up == []


def test_a_trial_logs_a_request_for_a_path_or_a_port_no_page_can_have(
    tmp_path: Path,
) -> None:
    (tmp_path / "shop.fixture.invalid").mkdir()

    async def scene(guarded: Guarded) -> None:
        for target in (
            b"http://shop.fixture.invalid/%00made-up",
            b"http://shop.fixture.invalid:99999/",
            b"http://shop.fixture.invalid:80/",
            b"http://[made-up/",
        ):
            answer, (_, writer) = await guarded.ask(
                b"GET " + target + b" HTTP/1.1\r\n\r\n"
            )
            assert answer.startswith(b"HTTP/1.1 404"), target
            writer.close()

    guarded = run(scene, config=Config(None, (), 1_000_000, tmp_path))
    assert guarded.events()[1:] == [
        ("missing", "shop.fixture.invalid", None),
        ("missing", "shop.fixture.invalid", None),
        ("missing", "shop.fixture.invalid", None),
        ("missing", "", None),
    ]
