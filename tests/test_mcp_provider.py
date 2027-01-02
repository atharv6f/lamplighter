"""The MCP tool provider and its server links, against a made-up server over HTTP."""

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from lamplighter.adapters import FakeBroker
from lamplighter.adapters.mcp import (
    LiveTools,
    McpCompensator,
    McpPlaceNames,
    McpToolProvider,
    ServerLink,
)
from lamplighter.adapters.mcp.server_link import CHECK_EVERY_SECONDS
from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_wire import MODERN, SessionFailure
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import MappingFile, read_mapping
from lamplighter.ports import (
    MOST_MESSAGE_IMAGES,
    Clock,
    ConnectorServer,
    Failure,
    NoSignIn,
    Plan,
    Secret,
    ServerQuestion,
    ToolEntry,
    ToolResult,
    ToolSpec,
)
from tests.fake_clock import FakeClock
from tests.kept_images import KEEP
from tests.made_up_images import png
from tests.test_connector_approval import TOOLS
from tests.test_connector_file import HTTP_FILE, URL, limits

type Answer = Callable[[dict[str, Any]], httpx.Response]


def server_record() -> ConnectorServer:
    found = read_mapping("notes", HTTP_FILE.encode(), limits(Path("/")))
    assert isinstance(found, MappingFile), found
    record = approved(found, TOOLS)
    assert isinstance(record, ConnectorServer), record
    return record


def replied(message_id: object, result: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200, json={"jsonrpc": "2.0", "id": message_id, "result": result}
    )


def text(message_id: object, words: str, **more: Any) -> httpx.Response:
    return replied(message_id, {"content": [{"type": "text", "text": words}], **more})


class NotesServer:
    """A made-up modern notes server that takes one token at a time.

    `answers` holds, for each tool, the answers to its next calls in order.
    A tool with none left echoes the call's arguments. `tools` is what
    `tools/list` gives, so a test can change it.
    """

    def __init__(self, token: str = "made-up-token-1") -> None:
        self.token = token
        self.tools: list[dict[str, Any]] = list(TOOLS.values())
        self.answers: dict[str, list[Answer]] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.methods: list[str] = []
        self.connections = 0

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        body = json.loads(sent.content)
        self.methods.append(body["method"])
        if sent.headers.get("Authorization") != f"Bearer {self.token}":
            return httpx.Response(401)
        if body["method"] == "server/discover":
            return replied(body["id"], {"supportedVersions": [MODERN]})
        if body["method"] == "tools/list":
            return replied(body["id"], {"tools": self.tools})
        name, arguments = body["params"]["name"], body["params"]["arguments"]
        self.calls.append((name, arguments))
        limit = arguments.get("limit", 1)
        if name == "list_notes" and limit == SLOW_LIMIT:
            await asyncio.Event().wait()
        if name == "list_notes" and type(limit) is not int:
            return text(body["id"], "limit must be a whole number.", isError=True)
        waiting = self.answers.get(name, [])
        if waiting:
            return waiting.pop(0)(body)
        return text(body["id"], json.dumps(arguments, sort_keys=True))


# A list of this many notes never answers, so a test can cancel it.
SLOW_LIMIT = 999


def broken(body: dict[str, Any]) -> httpx.Response:
    raise httpx.RemoteProtocolError("made-up broken connection")


class Built:
    """A provider over one made-up notes server, and what it was given."""

    def __init__(
        self,
        server: NotesServer,
        tokens: list[str],
        clock: Clock | None = None,
        record: ConnectorServer | None = None,
    ) -> None:
        self.server = server
        self.clock: Any = clock or FakeClock()
        self.broker = FakeBroker({"notes": tokens})
        self.held_back: list[tuple[str, str]] = []
        self.opened = 0

        async def open_transport(token: Secret | None) -> HttpTransport:
            self.opened += 1
            # A real start waits on a process or a network, so callers that
            # come together meet here.
            await asyncio.sleep(0)
            transport = HttpTransport(URL, httpx.MockTransport(server))
            transport.use_token(token)
            return transport

        record = record or server_record()
        self.link = ServerLink(
            "notes",
            record.hashes,
            open_transport,
            self.clock,
            lambda name, why: self.held_back.append((name, why)),
            "0",
            record.confirm,
        )
        self.provider = McpToolProvider(
            [record], {"notes": self.link}, self.broker, KEEP, self.clock
        )
        self.compensator = McpCompensator(
            [record], {"notes": self.link}, self.broker, self.clock
        )
        self.place_names = McpPlaceNames(
            [record], {"notes": self.link}, self.broker, self.clock
        )


def run[T](scenario: Callable[[Built], Awaitable[T]], built: Built) -> T:
    async def bounded() -> T:
        async with asyncio.timeout(30):
            try:
                return await scenario(built)
            finally:
                await built.link.close()

    return asyncio.run(bounded())


def build(
    server: NotesServer | None = None,
    tokens: list[str] | None = None,
    record: ConnectorServer | None = None,
) -> Built:
    return Built(server or NotesServer(), tokens or ["made-up-token-1"], None, record)


ADD = {"title": "Made-up title"}


# The entries.


def test_each_row_is_an_outward_tainting_tool_with_its_narrowed_schema() -> None:
    record = server_record()
    entries = build().provider.list_tools()
    assert [entry.spec.name for entry in entries] == [
        "notes__add_note",
        "notes__list_notes",
    ]
    add = record.rows[1]
    assert entries[0] == ToolEntry(
        spec=ToolSpec("notes__add_note", "Create a note", add.arguments_schema),
        action_class="compensable",
        output_cap=2_000,
        taints=True,
        outward=True,
        outside=True,
        seen_by_others=True,
    )
    assert entries[1].seen_by_others is False


def test_a_target_is_the_model_name_and_the_target_arguments() -> None:
    provider = build().provider
    assert provider.target("notes__add_note", ADD) == "notes__add_note/Made-up title"
    assert provider.target("notes__add_note", {}) == "notes__add_note"
    assert provider.target("notes__list_notes", {"limit": 3}) == "notes__list_notes"
    assert provider.target("notes__add_note", {"title": 7}) == "notes__add_note/7"


# Calls.


def test_a_read_opens_checks_and_calls_once_and_the_next_read_reuses_it() -> None:
    built = build()

    async def scenario(built: Built) -> list[ToolResult | ServerQuestion | Failure]:
        provider = built.provider
        return [
            await provider.call("notes__list_notes", {"limit": 2}),
            await provider.call("notes__list_notes", {}),
        ]

    first, second = run(scenario, built)
    assert first == ToolResult('{"limit": 2}', is_error=False, effect="none")
    assert second == ToolResult("{}", is_error=False, effect="none")
    assert built.server.methods == [
        "server/discover",
        "tools/list",
        "tools/call",
        "tools/call",
    ]
    assert built.opened == 1
    assert built.broker.calls == [("token", "notes"), ("token", "notes")]


def test_a_change_sends_the_fixed_values_and_gives_its_undo() -> None:
    built = build()
    built.server.answers["create_note"] = [
        lambda body: text(body["id"], "Added.", structuredContent={"id": "n-7"})
    ]

    async def scenario(
        built: Built,
    ) -> tuple[Plan, ToolResult | ServerQuestion | Failure]:
        plan = await built.provider.plan("notes__add_note", ADD)
        return plan, await built.provider.apply("notes__add_note", ADD, plan)

    plan, got = run(scenario, built)
    assert plan == Plan("notes__add_note/Made-up title", probe=None, undo=None)
    assert built.server.calls == [
        ("create_note", {"title": "Made-up title", "folder": "inbox"})
    ]
    assert got == ToolResult(
        "Added.",
        is_error=False,
        effect="done",
        undo={
            "kind": "compensate",
            "v": 1,
            "server": "notes",
            "tool": "delete_note",
            "arguments": {"id": "n-7"},
            "note": "Made-up.",
        },
    )


def test_a_refused_token_is_renewed_once_and_the_call_made_again() -> None:
    server = NotesServer(token="made-up-token-2")
    built = build(server, ["made-up-token-1", "made-up-token-2"])

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.apply("notes__add_note", ADD, Plan("t", None, None))

    got = run(scenario, built)
    assert isinstance(got, ToolResult) and got.effect == "done"
    assert built.broker.calls == [("token", "notes"), ("renew", "notes")]
    assert len(server.calls) == 1


def test_a_token_refused_twice_asks_you_to_sign_in_again() -> None:
    server = NotesServer(token="made-up-token-3")
    built = build(server, ["made-up-token-1", "made-up-token-2"])

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("needs_user", "none")
    assert got.message == (
        "notes needs you to sign in again in the app, under Connections, or with"
        " lamplighter connectors sign-in notes."
    )
    assert built.broker.calls == [("token", "notes"), ("renew", "notes")]


def test_a_broker_with_no_sign_in_stops_the_call_before_anything_is_sent() -> None:
    built = Built(NotesServer(), [])

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert isinstance(got, Failure) and got.kind == "needs_user"
    assert built.server.methods == []


def test_a_read_whose_connection_broke_is_sent_once_more_on_a_new_one() -> None:
    built = build()
    built.server.answers["list_notes"] = [broken]

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert got == ToolResult("{}", is_error=False, effect="none")
    assert built.opened == 2
    assert len(built.server.calls) == 2


def test_a_read_whose_connection_broke_twice_fails_and_changed_nothing() -> None:
    built = build()
    built.server.answers["list_notes"] = [broken, broken]

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")
    assert len(built.server.calls) == 2


def test_a_change_whose_connection_broke_is_never_sent_again() -> None:
    built = build()
    built.server.answers["create_note"] = [broken]

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.apply("notes__add_note", ADD, Plan("t", None, None))

    got = run(scenario, built)
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "unknown")
    assert got.message == (
        "The connection to notes broke during the call, so it may have happened."
    )
    assert len(built.server.calls) == 1


def test_a_change_that_cannot_open_its_session_was_not_made() -> None:
    built = build()

    async def refused(sent: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("made-up refusal", request=sent)

    async def open_transport(token: Secret | None) -> HttpTransport:
        transport = HttpTransport(URL, httpx.MockTransport(refused))
        transport.use_token(token)
        return transport

    built.link = ServerLink(
        "notes", server_record().hashes, open_transport, built.clock, print, "0", None
    )
    built.provider = McpToolProvider(
        [server_record()], {"notes": built.link}, built.broker, KEEP, built.clock
    )

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.apply("notes__add_note", ADD, Plan("t", None, None))

    got = run(scenario, built)
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")


@pytest.mark.parametrize("change", [False, True], ids=["a read", "a change"])
@pytest.mark.parametrize(
    ("spent", "kind"), [(100, None), (120, "timeout")], ids=["time left", "none left"]
)
def test_a_call_gets_only_what_is_left_of_the_server_s_timeout(
    spent: int, kind: str | None, change: bool
) -> None:
    built = build()

    async def slow_open(token: Secret | None) -> HttpTransport:
        # The file gives no timeout, so the default of 120 seconds holds.
        built.clock.seconds += spent
        transport = HttpTransport(URL, httpx.MockTransport(built.server))
        transport.use_token(token)
        return transport

    built.link = ServerLink(
        "notes", server_record().hashes, slow_open, built.clock, print, "0", None
    )
    built.provider = McpToolProvider(
        [server_record()], {"notes": built.link}, built.broker, KEEP, built.clock
    )

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        if change:
            plan = Plan("t", None, None)
            return await built.provider.apply("notes__add_note", ADD, plan)
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    if kind is None:
        assert isinstance(got, ToolResult)
    else:
        # Nothing was sent, so even a change was not made.
        assert isinstance(got, Failure) and (got.kind, got.effect) == (kind, "none")
        assert built.server.calls == []


# The live tools, against the approved ones.


def test_a_server_whose_tools_changed_is_held_back_and_told_once() -> None:
    built = build()
    built.server.tools[0] = {**built.server.tools[0], "description": "Changed."}

    async def scenario(built: Built) -> list[ToolResult | ServerQuestion | Failure]:
        return [await built.provider.call("notes__list_notes", {}) for _ in range(2)]

    first, second = run(scenario, built)
    assert first == second
    assert isinstance(first, Failure)
    assert (first.kind, first.effect) == ("denied", "none")
    assert first.message == (
        "notes changed its tools since you approved them, so it is held back until"
        " you review it in the app, under Connections, or with"
        " lamplighter connectors review notes."
    )
    assert len(built.held_back) == 1
    assert built.server.calls == []
    assert built.server.methods.count("tools/list") == 1
    # The entries stay as they were, as the port promises.
    assert len(built.provider.list_tools()) == 2


def without_undo_tool(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [tool for tool in tools if tool["name"] != "delete_note"]


def listed_twice(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [*tools, tools[0]]


@pytest.mark.parametrize(
    "change",
    [without_undo_tool, listed_twice],
    ids=["an undo tool gone", "a tool listed twice"],
)
def test_any_change_to_a_used_tool_holds_the_server_back(
    change: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
) -> None:
    built = build()
    built.server.tools = change(built.server.tools)

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert isinstance(got, Failure) and got.kind == "denied"


def test_a_tool_no_row_uses_may_come_and_change_freely() -> None:
    built = build()
    built.server.tools.append({"name": "made_up_extra", "inputSchema": {}})

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    assert isinstance(run(scenario, built), ToolResult)


def test_the_live_tools_are_checked_again_after_six_hours() -> None:
    built = build()

    async def scenario(built: Built) -> list[ToolResult | ServerQuestion | Failure]:
        provider = built.provider
        got = [await provider.call("notes__list_notes", {})]
        built.clock.seconds += CHECK_EVERY_SECONDS - 1
        got.append(await provider.call("notes__list_notes", {}))
        built.server.tools[0] = {**built.server.tools[0], "title": "Changed."}
        built.clock.seconds += 1
        got.append(await provider.call("notes__list_notes", {}))
        return got

    first, second, third = run(scenario, built)
    assert isinstance(first, ToolResult) and isinstance(second, ToolResult)
    assert isinstance(third, Failure) and third.kind == "denied"
    assert built.server.methods.count("tools/list") == 2


def test_a_failed_live_check_holds_nothing_back_and_is_tried_again() -> None:
    built = build()
    lists = 0
    original = built.server.__call__

    async def flaky(sent: httpx.Request) -> httpx.Response:
        nonlocal lists
        if json.loads(sent.content)["method"] == "tools/list":
            lists += 1
            if lists == 1:
                return httpx.Response(500)
        return await original(sent)

    async def open_transport(token: Secret | None) -> HttpTransport:
        transport = HttpTransport(URL, httpx.MockTransport(flaky))
        transport.use_token(token)
        return transport

    built.link = ServerLink(
        "notes", server_record().hashes, open_transport, built.clock, print, "0", None
    )
    built.provider = McpToolProvider(
        [server_record()], {"notes": built.link}, built.broker, KEEP, built.clock
    )

    async def scenario(built: Built) -> list[ToolResult | ServerQuestion | Failure]:
        return [await built.provider.call("notes__list_notes", {}) for _ in range(2)]

    first, second = run(scenario, built)
    assert isinstance(first, Failure) and first.kind == "unavailable"
    assert second == ToolResult("{}", is_error=False, effect="none")
    assert lists == 2


def test_listing_the_live_tools_uses_a_session_of_its_own() -> None:
    built = build()

    async def scenario(built: Built) -> LiveTools | SessionFailure | Failure:
        await built.provider.call("notes__list_notes", {})
        return await built.link.list_live(Secret("made-up", "made-up-token-1"), 5)

    live = run(scenario, built)
    assert isinstance(live, LiveTools)
    assert (live.revision, live.tools) == (MODERN, built.server.tools)
    assert built.opened == 2


def test_two_calls_at_once_share_one_new_session() -> None:
    built = build()

    async def scenario(
        built: Built,
    ) -> tuple[ToolResult | ServerQuestion | Failure, ...]:
        provider = built.provider
        return tuple(
            await asyncio.gather(
                provider.call("notes__list_notes", {}),
                provider.call("notes__list_notes", {"limit": 1}),
            )
        )

    got = run(scenario, built)
    assert all(isinstance(each, ToolResult) for each in got)
    assert built.opened == 1
    assert built.server.methods.count("tools/list") == 1


def test_a_read_may_run_beside_others_and_a_change_may_not() -> None:
    beside = {e.spec.name: e.beside_others for e in build().provider.list_tools()}
    assert beside["notes__list_notes"]
    assert not beside["notes__add_note"]


def test_a_server_held_back_stays_held_back_though_its_tools_change_back() -> None:
    built = build()
    approved_tool = built.server.tools[0]
    built.server.tools[0] = {**approved_tool, "description": "Changed."}

    async def scenario(built: Built) -> list[ToolResult | ServerQuestion | Failure]:
        got = [await built.provider.call("notes__list_notes", {})]
        built.server.tools[0] = approved_tool
        await built.link.close()
        got.append(await built.provider.call("notes__list_notes", {}))
        return got

    first, second = run(scenario, built)
    assert isinstance(first, Failure) and isinstance(second, Failure)
    assert second.kind == "denied"
    assert built.server.calls == []


def test_a_fixed_value_wins_over_the_same_name_sent() -> None:
    built = build()

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        arguments = {**ADD, "folder": "archive"}
        return await built.provider.apply(
            "notes__add_note", arguments, Plan("t", None, None)
        )

    run(scenario, built)
    assert built.server.calls == [
        ("create_note", {"title": "Made-up title", "folder": "inbox"})
    ]


def test_a_target_value_that_is_not_a_text_is_its_saved_json() -> None:
    target = build().provider.target("notes__add_note", {"title": ["é", 1]})
    assert target == 'notes__add_note/["é",1]'


def test_a_change_whose_session_broke_while_opening_was_not_made() -> None:
    built = build()

    async def breaks(sent: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("made-up broken connection")

    async def open_transport(token: Secret | None) -> HttpTransport:
        transport = HttpTransport(URL, httpx.MockTransport(breaks))
        transport.use_token(token)
        return transport

    built.link = ServerLink(
        "notes", server_record().hashes, open_transport, built.clock, print, "0", None
    )
    built.provider = McpToolProvider(
        [server_record()], {"notes": built.link}, built.broker, KEEP, built.clock
    )

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.apply("notes__add_note", ADD, Plan("t", None, None))

    got = run(scenario, built)
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("unavailable", "none")


def test_a_renewed_token_goes_on_the_connection_already_open() -> None:
    built = build(tokens=["made-up-token-1", "made-up-token-2"])

    async def scenario(built: Built) -> list[ToolResult | ServerQuestion | Failure]:
        got = [await built.provider.call("notes__list_notes", {})]
        # The service ends the first token, as a refresh window closes.
        built.server.token = "made-up-token-2"
        got.append(await built.provider.call("notes__list_notes", {}))
        return got

    first, second = run(scenario, built)
    assert isinstance(first, ToolResult) and isinstance(second, ToolResult)
    assert built.opened == 1
    assert built.broker.calls[-1] == ("renew", "notes")


class SilentDiscover(NotesServer):
    """A notes server that never answers the question of its revision."""

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        if json.loads(sent.content)["method"] == "server/discover":
            await asyncio.Event().wait()
        return await super().__call__(sent)


@pytest.mark.parametrize("change", [False, True], ids=["a read", "a change"])
def test_an_opening_past_the_server_s_time_is_closed_and_changed_nothing(
    change: bool,
) -> None:
    built = build(SilentDiscover())
    record = replace(server_record(), timeout_seconds=1)
    opened: list[HttpTransport] = []

    async def open_transport(token: Secret | None) -> HttpTransport:
        transport = HttpTransport(URL, httpx.MockTransport(built.server))
        transport.use_token(token)
        opened.append(transport)
        return transport

    built.link = ServerLink(
        "notes", record.hashes, open_transport, built.clock, print, "0", None
    )
    built.provider = McpToolProvider(
        [record], {"notes": built.link}, built.broker, KEEP, built.clock
    )

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        if change:
            return await built.provider.apply(
                "notes__add_note", ADD, Plan("t", None, None)
            )
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("timeout", "none")
    assert built.server.calls == []
    # No session holds the half-open one, so it is closed at once.
    assert [transport.ended for transport in opened] == [True]


def test_a_server_with_no_sign_in_that_asks_for_one_is_told_so() -> None:
    built = build()
    record = replace(server_record(), sign_in=NoSignIn("none"))
    built.provider = McpToolProvider(
        [record], {"notes": built.link}, built.broker, KEEP, built.clock
    )

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert got == Failure(
        "denied",
        "none",
        "notes asks for a sign-in, and its mapping file has none.",
        "ToolProvider/mcp",
    )
    assert built.broker.calls == []


@pytest.mark.parametrize("name", [["list_notes"], {"name": "list_notes"}, None, 7])
def test_a_listed_tool_whose_name_is_not_a_text_is_passed_over(name: object) -> None:
    built = build()
    built.server.tools.append({"name": name, "inputSchema": {"type": "object"}})

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    assert isinstance(run(scenario, built), ToolResult)
    assert built.held_back == []


def _image_block(data: bytes) -> dict[str, Any]:
    held = base64.b64encode(data).decode("ascii")
    return {"type": "image", "mimeType": "image/png", "data": held}


@pytest.mark.parametrize("change", [False, True])
def test_a_server_s_images_are_kept_and_what_is_none_is_said(change: bool) -> None:
    built = Built(NotesServer(), ["made-up-token-1"])
    embedded = {"uri": "made-up:1", "mimeType": "image/png", "blob": "AAAA"}
    blocks = [
        {"type": "text", "text": "Two charts."},
        _image_block(png(640, 480)),
        {**_image_block(b""), "data": "not base64!"},
        {"type": "resource", "resource": {**embedded, "blob": _chart()}},
        {
            "type": "resource",
            "resource": {**embedded, "mimeType": "text/csv", "blob": _chart()},
        },
    ]
    tool = "create_note" if change else "list_notes"
    built.server.answers[tool] = [lambda body: replied(body["id"], {"content": blocks})]

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        if change:
            plan = Plan("t", None, None)
            return await built.provider.apply("notes__add_note", ADD, plan)
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert isinstance(got, ToolResult) and not got.is_error
    assert [(image.width, image.height) for image in got.images] == [
        (640, 480),
        (320, 240),
    ]
    assert got.text.split("\n\n") == [
        "Two charts.",
        "[An image, shown below.]",
        "[image block, 11 bytes, not shown]",
        "[An image, shown below.]",
        f"[resource block, {len(_chart())} bytes, not shown]",
    ]


def _chart() -> str:
    return base64.b64encode(png(320, 240)).decode("ascii")


def test_a_server_that_gives_many_images_has_the_first_ones_shown() -> None:
    built = Built(NotesServer(), ["made-up-token-1"])
    blocks = [_image_block(png(40, 30))] * (MOST_MESSAGE_IMAGES + 1)
    built.server.answers["list_notes"] = [
        lambda body: replied(body["id"], {"content": blocks})
    ]

    async def scenario(built: Built) -> ToolResult | ServerQuestion | Failure:
        return await built.provider.call("notes__list_notes", {})

    got = run(scenario, built)
    assert isinstance(got, ToolResult) and len(got.images) == MOST_MESSAGE_IMAGES
    assert got.text.endswith("bytes, not shown]")
