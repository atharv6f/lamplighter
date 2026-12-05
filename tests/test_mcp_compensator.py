"""The MCP compensator: one undo call, against a made-up notes server over HTTP."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx
import pytest

from lamplighter.adapters.mcp import McpCompensator, ServerLink
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.ports import (
    Compensated,
    ConnectorServer,
    Failure,
    NoSignIn,
    Secret,
)
from tests.contract.test_compensator import DELETE
from tests.test_connector_file import URL
from tests.test_mcp_provider import (
    Built,
    NotesServer,
    SilentDiscover,
    broken,
    build,
    run,
    server_record,
)


def compensated(built: Built) -> Compensated | Failure:
    async def scenario(built: Built) -> Compensated | Failure:
        return await built.compensator.compensate(DELETE)

    return run(scenario, built)


def compensator_of(built: Built, record: ConnectorServer) -> McpCompensator:
    return McpCompensator([record], {"notes": built.link}, built.broker, built.clock)


def test_an_undo_whose_connection_broke_is_never_sent_again() -> None:
    built = build()
    built.server.answers["delete_note"] = [broken]
    got = compensated(built)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("unavailable", "unknown")
    assert got.source == "Compensator/mcp"
    assert len(built.server.calls) == 1


def test_a_refused_token_is_renewed_once_and_the_undo_sent() -> None:
    server = NotesServer(token="made-up-token-2")
    built = build(server, ["made-up-token-1", "made-up-token-2"])
    got = compensated(built)
    assert isinstance(got, Compensated) and not got.is_error, got
    assert built.broker.calls == [("token", "notes"), ("renew", "notes")]
    assert server.calls == [("delete_note", {"id": "n-7"})]


def test_a_token_refused_twice_sends_nothing_and_asks_for_a_sign_in() -> None:
    server = NotesServer(token="made-up-token-3")
    built = build(server, ["made-up-token-1", "made-up-token-2"])
    got = compensated(built)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("needs_user", "none")
    assert built.broker.calls == [("token", "notes"), ("renew", "notes")]
    assert server.calls == []


def test_a_server_with_no_sign_in_that_asks_for_one_is_told_so() -> None:
    built = build()
    record = replace(server_record(), sign_in=NoSignIn("none"))
    built.compensator = compensator_of(built, record)
    got = compensated(built)
    assert got == Failure(
        "denied",
        "none",
        "notes asks for a sign-in, and its mapping file has none.",
        "Compensator/mcp",
    )
    assert built.broker.calls == []
    assert built.server.calls == []


def test_arguments_the_server_refuses_ran_nothing() -> None:
    built = build()

    def refused(body: dict[str, Any]) -> httpx.Response:
        error = {"code": -32602, "message": "Made up: id is not a note's."}
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": body["id"], "error": error}
        )

    built.server.answers["delete_note"] = [refused]
    got = compensated(built)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("invalid_input", "none")
    assert got.message.startswith("notes refused the undo's arguments")


def test_a_server_held_back_since_its_tools_changed_is_sent_nothing() -> None:
    built = build()
    built.server.tools[0] = {**built.server.tools[0], "description": "Changed."}
    got = compensated(built)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("denied", "none")
    assert "held back until you review it" in got.message
    assert got.source == "Compensator/mcp"
    assert built.server.calls == []


def broken_on_opening() -> httpx.MockTransport:
    async def breaks(sent: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("made-up broken connection")

    return httpx.MockTransport(breaks)


def unreachable() -> httpx.MockTransport:
    async def refuses(sent: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("made-up refusal", request=sent)

    return httpx.MockTransport(refuses)


@pytest.mark.parametrize(
    "wire", [unreachable, broken_on_opening], ids=["unreachable", "broken"]
)
def test_an_undo_that_cannot_open_its_session_was_not_sent(
    wire: Callable[[], httpx.MockTransport],
) -> None:
    built = build()

    async def open_transport(token: Secret | None) -> HttpTransport:
        transport = HttpTransport(URL, wire())
        transport.use_token(token)
        return transport

    built.link = ServerLink(
        "notes", server_record().hashes, open_transport, built.clock, print, "0", None
    )
    built.compensator = compensator_of(built, server_record())
    got = compensated(built)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("unavailable", "none")


def test_an_undo_whose_session_was_not_ready_in_time_was_not_sent() -> None:
    built = build(SilentDiscover())
    record = replace(server_record(), timeout_seconds=1)
    built.compensator = compensator_of(built, record)
    got = compensated(built)
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("timeout", "none")
    assert "tools/call" not in built.server.methods


class HangingDelete(NotesServer):
    """A notes server whose undo call never answers, once it has reached it."""

    def __init__(self) -> None:
        super().__init__()
        self.reached = asyncio.Event()

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        if json.loads(sent.content)["method"] == "tools/call":
            self.reached.set()
            await asyncio.Event().wait()
        return await super().__call__(sent)


def test_a_cancel_during_the_undo_goes_on_up() -> None:
    server = HangingDelete()
    built = build(server)

    async def scenario(built: Built) -> None:
        undo = asyncio.create_task(built.compensator.compensate(DELETE))
        await server.reached.wait()
        undo.cancel()
        with pytest.raises(asyncio.CancelledError):
            await undo

    run(scenario, built)
