"""Reads that wait on one MCP server together: one that goes wrong spoils no other."""

import asyncio
import json
from collections.abc import Sequence

import httpx

from lamplighter.adapters.mcp.provider import McpToolProvider
from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.ports import Failure, Secret, ServerQuestion, ToolResult
from tests.test_mcp_provider import KEEP, NotesServer, build, run, server_record

type Answer = ToolResult | ServerQuestion | Failure
# The first read with this limit has its connection broken half way through
# its answer.
BREAKS = 66


async def reads(provider: McpToolProvider, limits: Sequence[int]) -> list[Answer]:
    calls = (provider.call("notes__list_notes", {"limit": n}) for n in limits)
    return list(await asyncio.gather(*calls))


def listed(limits: Sequence[int]) -> list[Answer]:
    """Give the made-up server's answer to each read."""
    return [
        ToolResult(json.dumps({"limit": n}), is_error=False, effect="none")
        for n in limits
    ]


def test_reads_whose_token_ran_out_are_all_answered_with_the_new_one() -> None:
    limits = (1, 2, 3, 4)
    built = build(
        NotesServer("made-up-token-2"), ["made-up-token-1", "made-up-token-2"]
    )
    assert run(lambda made: reads(made.provider, limits), built) == listed(limits)


class RealConnections:
    """The made-up notes server on real connections, one for each request.

    A stand-in for the network has no connections to share, so it cannot
    show what closing one session does to a read still waiting on it.
    """

    def __init__(self) -> None:
        self.notes = NotesServer()
        self.broken = asyncio.Event()

    async def serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            sent = await _request(reader)
            answer = (await self.notes(sent)).content
            await self._send(writer, sent, answer)
        except ConnectionError:
            pass
        finally:
            writer.close()

    async def _send(
        self, writer: asyncio.StreamWriter, sent: httpx.Request, answer: bytes
    ) -> None:
        head = (
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            f"Connection: close\r\nContent-Length: {len(answer)}\r\n\r\n"
        ).encode()
        limit = json.loads(sent.content)["params"].get("arguments", {}).get("limit")
        breaks_now = limit == BREAKS and not self.broken.is_set()
        if limit is not None and not breaks_now:
            # Still waiting for its answer when the other's connection breaks.
            await self.broken.wait()
            await asyncio.sleep(0.2)
        writer.write(head + (answer[:5] if breaks_now else answer))
        await writer.drain()
        if breaks_now:
            self.broken.set()


async def _request(reader: asyncio.StreamReader) -> httpx.Request:
    head = (await reader.readuntil(b"\r\n\r\n")).decode()
    lines = [line.split(": ", 1) for line in head.split("\r\n")[1:] if line]
    headers = {name: value for name, value in lines}
    length = next(int(v) for k, v in lines if k.lower() == "content-length")
    body = await reader.readexactly(length)
    return httpx.Request("POST", "http://127.0.0.1/", headers=headers, content=body)


def test_a_read_beside_one_whose_connection_broke_is_answered_all_the_same() -> None:
    server = RealConnections()
    built = build()

    async def scenario() -> list[Answer]:
        listening = await asyncio.start_server(server.serve, "127.0.0.1", 0)
        port = listening.sockets[0].getsockname()[1]

        async def open_transport(token: Secret | None) -> HttpTransport:
            built.opened += 1
            transport = HttpTransport(f"http://127.0.0.1:{port}/")
            transport.use_token(token)
            return transport

        record = server_record()
        link = ServerLink(
            "notes", record.hashes, open_transport, built.clock, print, "0", None
        )
        provider = McpToolProvider(
            [record], {"notes": link}, built.broker, KEEP, built.clock
        )
        async with listening, asyncio.timeout(30):
            try:
                return await reads(provider, (1, BREAKS, 2))
            finally:
                await link.close()

    assert asyncio.run(scenario()) == listed((1, BREAKS, 2))
    # The broken one opens a new session, which all three then share.
    assert built.opened == 2
