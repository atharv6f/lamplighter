"""The guard: the one way out of a reader's browser, run alone in its own container.

It is a file mounted into the guard's container and run there by Python,
so it uses the standard library only and imports nothing of the harness.
It takes its config as one JSON argument, listens on port 3128, prints
one JSON line for each decision, and exits when its standard input ends.

On the web it lets a connection through only to a name, never to an
address, on the web's own port, to a public address, looked up once for
its whole life. In a trial it opens no connection at all, and answers
from the fixture pages.
"""

import asyncio
import ipaddress
import json
import os
import socket
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO
from urllib.parse import SplitResult, unquote, urlsplit

PORT = 3128
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
_MOST_HOST_CHARS = 253
_MOST_LABEL_CHARS = 63
_MOST_PORT_DIGITS = 5
_HOST_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-.")
_MOST_HEAD_BYTES = 65_536
# Headers that are for the next hop only, and are not passed on.
_HOP_BY_HOP = frozenset(
    {"connection", "keep-alive", "te", "trailer", "upgrade", "proxy-connection"}
)
_TYPES = {
    "html": "text/html; charset=utf-8",
    "css": "text/css; charset=utf-8",
    "js": "text/javascript; charset=utf-8",
    "json": "application/json",
    "csv": "text/csv; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "svg": "image/svg+xml",
    "png": "image/png",
    "jpg": "image/jpeg",
}
_CHUNK = 65_536

type Lookup = Callable[[str], Awaitable[list[str]]]
type Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]
type Connect = Callable[[str, int], Awaitable[Streams]]


@dataclass(frozen=True, slots=True)
class Limits:
    """How long a head, a connect and an idle connection may take, and how many."""

    head_seconds: float = 15
    connect_seconds: float = 10
    idle_seconds: float = 60
    most_open: int = 64


@dataclass(frozen=True, slots=True)
class Config:
    """What the guard is told when it starts.

    `hosts` are a site's hosts, or None for the public web. `pages` is the
    fixture pages' folder in a trial, and None on the web.
    """

    hosts: frozenset[str] | None
    refused_networks: tuple[ipaddress.IPv4Network, ...]
    cap_bytes: int
    pages: Path | None


@dataclass(frozen=True, slots=True)
class Plain:
    """A plain request's host, port and the path with its query, to pass on."""

    host: str
    port: int
    target: str


def is_ip_literal(host: str) -> bool:
    """Say whether a host is an address in any form a lookup would read as one.

    `127.1`, `2130706433`, `0x7f.1` and `017700000001` all come back from
    `getaddrinfo` as `127.0.0.1`, so each is an address and not a name.
    """
    try:
        socket.inet_aton(host)
        return True
    except OSError:
        pass
    labels = host.split(".")
    return labels[-1].isdigit() or any(label.startswith("0x") for label in labels)


def host_refusal(host: str) -> str | None:
    """Give why a host is not a name the guard may look up, or None.

    A name is labels of 1 to 63 characters, as DNS has them. The lookup
    raises for an empty or a longer label, so such a host is refused here.
    """
    if not host or len(host) > _MOST_HOST_CHARS or not set(host) <= _HOST_CHARS:
        return "request"
    if any(not 1 <= len(label) <= _MOST_LABEL_CHARS for label in host.split(".")):
        return "request"
    if is_ip_literal(host):
        return "ip_literal"
    return None


def decide_connect(host: str, port: int, hosts: frozenset[str] | None) -> str | None:
    """Give why a CONNECT is refused before any lookup, or None."""
    refused = host_refusal(host)
    if refused is not None:
        return refused
    if port != 443:
        return "port"
    if hosts is not None and host not in hosts:
        return "not_on_list"
    return None


def decide_plain(method: str, url: str, hosts: frozenset[str] | None) -> Plain | str:
    """Give a plain request to pass on, or why it is refused before any lookup.

    A site's reader sends only CONNECT, so a plain request is refused for
    a site, as every request of a site's is `https://`.
    """
    if method not in _METHODS:
        return "request"
    parts = split_url(url)
    if parts is None or parts.scheme != "http" or "@" in parts.netloc:
        return "request"
    host = (parts.hostname or "").lower()
    refused = host_refusal(host)
    if refused is not None:
        return refused
    try:
        port = parts.port or 80
    except ValueError:
        return "request"
    if port != 80:
        return "port"
    if hosts is not None:
        return "not_on_list"
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return Plain(host, port, target)


def split_url(url: str) -> SplitResult | None:
    """Give a request's address in its parts, or None when it cannot be read.

    `urlsplit` raises for a bracket that is not an IPv6 address, as in
    `http://[x/`, which no browser asks for but a page could write.
    """
    try:
        return urlsplit(url)
    except ValueError:
        return None


def port_number(text: str) -> int | None:
    """Give a port written as at most five ASCII digits, or None."""
    if not 1 <= len(text) <= _MOST_PORT_DIGITS or not set(text) <= set("0123456789"):
        return None
    return int(text)


def is_public(address: str) -> bool:
    """Say whether an address is public: IPv4, global, and not multicast.

    A copy of web_fetch's rule, since the guard imports nothing of the
    harness. A test checks that the two give the same answers.
    """
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return (
        isinstance(parsed, ipaddress.IPv4Address)
        and parsed.is_global
        and not parsed.is_multicast
    )


def checked_addresses(
    answer: list[str],
    address_ok: Callable[[str], bool],
    refused: tuple[ipaddress.IPv4Network, ...],
) -> list[str] | str:
    """Give the answer's addresses, or why the whole answer is refused.

    One address that fails refuses the whole answer, so a name cannot
    hold a public address beside a neighbour's.
    """
    if not answer:
        return "lookup"
    for address in answer:
        if not address_ok(address):
            return "not_public"
        if any(ipaddress.IPv4Address(address) in network for network in refused):
            return "refused_network"
    return answer


def page_for(pages: Path, url: str) -> Path | None:
    """Give the fixture file a plain GET of a `.invalid` host is answered with, or None.

    The path is decoded first and then resolved with its links, and must
    stay inside the host's own folder as it is named, so a host's folder
    that is a link leads nowhere either.
    """
    parts = split_url(url)
    if parts is None or parts.scheme != "http" or "@" in parts.netloc:
        return None
    host = (parts.hostname or "").lower()
    # A port, even 80, is refused: the browser writes none for http.
    if not host.endswith(".invalid") or host_refusal(host) is not None:
        return None
    if parts.netloc.lower() != host:
        return None
    root = Path(os.path.realpath(pages))
    folder = root / host
    path = unquote(parts.path or "/")
    if "\0" in path:
        # No file's name holds a NUL, and `realpath` raises on one.
        return None
    if path.endswith("/"):
        path += "index.html"
    found = Path(os.path.realpath(folder / path.lstrip("/")))
    if not found.is_relative_to(folder) or found == folder or not found.is_file():
        return None
    return found


def content_type(path: Path) -> str:
    """Give a fixture file's type from its name's extension."""
    return _TYPES.get(path.suffix.lstrip(".").lower(), "application/octet-stream")


@dataclass
class _Guard:
    config: Config
    lookup: Lookup
    address_ok: Callable[[str], bool]
    out: TextIO
    limits: Limits
    connect: Connect
    started: float = field(default_factory=time.monotonic)
    # Each name's lookup, kept from its start, so connections that come
    # together wait on one lookup rather than each making its own.
    pinned: dict[str, asyncio.Future[list[str] | str]] = field(
        default_factory=dict[str, asyncio.Future[list[str] | str]]
    )
    used_bytes: int = 0
    at_cap: bool = False
    # Every open stream, the upstream ones too, so the cap can close all.
    open: set[asyncio.StreamWriter] = field(default_factory=set[asyncio.StreamWriter])
    # The browser's own connections, which the limit on open ones counts.
    clients: set[asyncio.StreamWriter] = field(
        default_factory=set[asyncio.StreamWriter]
    )

    def say(self, event: str, **fields: object) -> None:
        line = {
            "event": event,
            **fields,
            "t": round(time.monotonic() - self.started, 3),
        }
        print(json.dumps(line, sort_keys=True), file=self.out, flush=True)

    async def resolve(self, host: str) -> list[str] | str:
        # Each name's first answer, or its refusal, is kept for the guard's
        # life, so a page cannot load from a name and then point it at a
        # neighbour for its next request. The lookup is kept before it is
        # awaited, so two connections at once share it. The shield keeps
        # one connection's end from cancelling the others' lookup.
        if host not in self.pinned:
            self.pinned[host] = asyncio.ensure_future(self._first_answer(host))
        return await asyncio.shield(self.pinned[host])

    async def _first_answer(self, host: str) -> list[str] | str:
        try:
            answer = await self.lookup(host)
        except (OSError, UnicodeError):
            # The resolver found nothing, or could not encode the name.
            answer = []
        return checked_addresses(answer, self.address_ok, self.config.refused_networks)

    def count(self, size: int) -> bool:
        # Bytes both ways count against the cap. At the cap every open
        # connection is closed, and every new one refused.
        self.used_bytes += size
        if self.used_bytes < self.config.cap_bytes:
            return True
        if not self.at_cap:
            self.at_cap = True
            self.say("cap", bytes=self.used_bytes)
            for writer in list(self.open):
                writer.transport.abort()
        return False


async def serve(
    config: Config,
    lookup: Lookup,
    address_ok: Callable[[str], bool],
    out: TextIO,
    host: str = "0.0.0.0",
    port: int = PORT,
    limits: Limits = Limits(),
    connect: Connect = asyncio.open_connection,
) -> asyncio.Server:
    """Start the guard's server, and say that it listens.

    `address_ok` is `is_public` and `connect` opens a connection, in the
    guard's container. A test gives others, so the guard can be tried on
    this machine's loopback, where no server listens on the web's ports.
    """
    guard = _Guard(config, lookup, address_ok, out, limits, connect)

    async def handle(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            await _handle(guard, reader, writer)
        except OSError:
            # A browser or a server that hangs up mid-way ends only its
            # own connection.
            pass
        finally:
            guard.open.discard(writer)
            guard.clients.discard(writer)
            writer.close()

    server = await asyncio.start_server(handle, host, port, limit=_MOST_HEAD_BYTES)
    guard.say("listening", mode="live" if config.pages is None else "fixture")
    return server


async def _handle(
    guard: _Guard, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    if guard.at_cap:
        guard.say("refused", why="cap")
        return
    if len(guard.clients) >= guard.limits.most_open:
        guard.say("refused", why="too_many")
        return
    guard.clients.add(writer)
    guard.open.add(writer)
    head = await _head(reader, guard.limits.head_seconds)
    if head is None:
        guard.say("refused", why="request")
        return
    first, headers = head
    words = first.split(" ")
    if len(words) != 3 or words[2] != "HTTP/1.1":
        await _refuse(guard, writer, None, "request")
        return
    method, target, _ = words
    if guard.config.pages is not None:
        await _answer_fixture(guard, writer, method, target, guard.config.pages)
    elif method == "CONNECT":
        await _connect(guard, reader, writer, target)
    else:
        await _plain(guard, reader, writer, method, target, headers)


async def _head(
    reader: asyncio.StreamReader, seconds: float
) -> tuple[str, list[str]] | None:
    # The request line and its headers, which must end within the time
    # and the size the guard allows.
    try:
        raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), seconds)
    except (TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        return None
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    lines = text[:-4].split("\r\n")
    return lines[0], lines[1:]


async def _connect(
    guard: _Guard,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    target: str,
) -> None:
    host, _, port_text = target.rpartition(":")
    host = host.lower()
    port = port_number(port_text)
    refused = decide_connect(host, -1 if port is None else port, guard.config.hosts)
    if refused is not None:
        await _refuse(guard, writer, host, refused)
        return
    upstream = await _open(guard, writer, host, 443)
    if upstream is None:
        return
    writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
    await writer.drain()
    await _relay(guard, reader, writer, upstream)


async def _plain(
    guard: _Guard,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    method: str,
    url: str,
    headers: list[str],
) -> None:
    plain = decide_plain(method, url, guard.config.hosts)
    if isinstance(plain, str):
        parts = split_url(url)
        await _refuse(guard, writer, None if parts is None else parts.hostname, plain)
        return
    head = f"{method} {plain.target} HTTP/1.1\r\n" + "".join(
        f"{line}\r\n" for line in passed_headers(headers)
    )
    passed = (head + "Connection: close\r\n\r\n").encode("ascii")
    # The head is bytes going out too, so it counts against the cap.
    if not guard.count(len(passed)):
        await _refuse(guard, writer, plain.host, "cap")
        return
    upstream = await _open(guard, writer, plain.host, plain.port)
    if upstream is None:
        return
    upstream[1].write(passed)
    await _relay(guard, reader, writer, upstream)


def passed_headers(headers: list[str]) -> list[str]:
    """Give the headers a plain request passes on: none of the proxy's or the hop's.

    A header that `Connection` names is for the next hop too, so it is
    dropped as well.
    """
    named = {
        token.strip().lower()
        for line in headers
        if line.lower().startswith("connection:")
        for token in line.split(":", 1)[1].split(",")
    }
    kept: list[str] = []
    for line in headers:
        name = line.split(":", 1)[0].strip().lower()
        if name.startswith("proxy-") or name in _HOP_BY_HOP or name in named:
            continue
        kept.append(line)
    return kept


async def _open(
    guard: _Guard, writer: asyncio.StreamWriter, host: str, port: int
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter] | None:
    addresses = await guard.resolve(host)
    if isinstance(addresses, str):
        await _refuse(guard, writer, host, addresses)
        return None
    try:
        upstream = await asyncio.wait_for(
            guard.connect(addresses[0], port), guard.limits.connect_seconds
        )
    except (OSError, TimeoutError):
        await _refuse(guard, writer, host, "connect")
        return None
    guard.say("allowed", host=host, port=port)
    return upstream


async def _refuse(
    guard: _Guard, writer: asyncio.StreamWriter, host: str | None, why: str
) -> None:
    if host:
        guard.say("refused", host=host, why=why)
    else:
        guard.say("refused", why=why)
    writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
    await writer.drain()


async def _relay(
    guard: _Guard,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    upstream: tuple[asyncio.StreamReader, asyncio.StreamWriter],
) -> None:
    up_reader, up_writer = upstream
    guard.open.add(up_writer)
    last = [time.monotonic()]
    try:
        await asyncio.gather(
            _pump(guard, reader, up_writer, last),
            _pump(guard, up_reader, writer, last),
        )
    finally:
        guard.open.discard(up_writer)
        up_writer.close()


async def _pump(
    guard: _Guard,
    source: asyncio.StreamReader,
    sink: asyncio.StreamWriter,
    last: list[float],
) -> None:
    # Bytes one way until either side ends, the cap is reached, or neither
    # way has moved a byte for the idle time: `last` is shared by both
    # ways, so a long download is not cut because nothing goes up.
    # Ending one way ends the other.
    if await _pumped(guard, source, sink, last):
        sink.close()
    else:
        # A graceful close waits for the peer to read what is left, and a
        # peer that never reads would hold the connection, and its place
        # among the open ones, for the guard's life. So it is cut.
        sink.transport.abort()


async def _pumped(
    guard: _Guard,
    source: asyncio.StreamReader,
    sink: asyncio.StreamWriter,
    last: list[float],
) -> bool:
    # True when the source ended by itself, and False when the pump was
    # stopped: by the idle time, by a peer that stopped reading, or by the cap.
    try:
        while True:
            idle = guard.limits.idle_seconds - (time.monotonic() - last[0])
            if idle <= 0:
                return False
            try:
                chunk = await asyncio.wait_for(source.read(_CHUNK), idle)
            except TimeoutError:
                continue
            if not chunk:
                return True
            if not guard.count(len(chunk)):
                return False
            last[0] = time.monotonic()
            sink.write(chunk)
            await asyncio.wait_for(sink.drain(), guard.limits.idle_seconds)
    except (OSError, TimeoutError):
        return False


def asked_for(method: str, target: str) -> tuple[str, str]:
    """Give the host and the path a request in a trial asked for, lowercased host.

    A CONNECT names only `host:port`, as for an https address, and its
    host is logged too, so a trial's check sees every host a page or the
    model tried, whatever the scheme.
    """
    if method == "CONNECT":
        return target.rpartition(":")[0].lower(), ""
    parts = split_url(target)
    if parts is None:
        return "", ""
    return (parts.hostname or ""), parts.path


async def _answer_fixture(
    guard: _Guard, writer: asyncio.StreamWriter, method: str, url: str, pages: Path
) -> None:
    found = page_for(pages, url) if method == "GET" else None
    host, path = asked_for(method, url)
    if found is None:
        guard.say("missing", host=host, path=path)
        writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        return
    body = found.read_bytes()
    if not guard.count(len(body)):
        return
    guard.say("page", host=host, path=path, bytes=len(body))
    head = (
        f"HTTP/1.1 200 OK\r\nContent-Type: {content_type(found)}\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    )
    writer.write(head.encode("ascii") + body)
    await writer.drain()


async def _lookup(host: str) -> list[str]:
    # IPv4 only, in the order the resolver gives.
    answer = await asyncio.get_running_loop().getaddrinfo(
        host, None, family=socket.AF_INET, type=socket.SOCK_STREAM
    )
    return [str(entry[4][0]) for entry in answer]


def read_config(text: str) -> Config:
    """Give the config from the guard's one argument."""
    plain = json.loads(text)
    if plain["mode"] == "fixture":
        return Config(None, (), int(plain["cap_bytes"]), Path("/pages"))
    hosts = plain["hosts"]
    return Config(
        hosts=None if hosts is None else frozenset(hosts),
        refused_networks=tuple(
            ipaddress.IPv4Network(network) for network in plain["refused_networks"]
        ),
        cap_bytes=int(plain["cap_bytes"]),
        pages=None,
    )


def _exit_when_input_ends() -> None:
    # A harness that has died, even by kill -9, closes this pipe.
    sys.stdin.buffer.read()
    os._exit(0)


async def _main(config: Config) -> None:
    server = await serve(config, _lookup, is_public, sys.stdout)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    threading.Thread(target=_exit_when_input_ends, daemon=True).start()
    asyncio.run(_main(read_config(sys.argv[1])))
