"""The MCP session over Streamable HTTP, against made-up servers on httpx's mock."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from typing import Any

import httpx
import pytest

from lamplighter.adapters.mcp_http import HttpTransport, mcp_http_client
from lamplighter.adapters.mcp_session import McpSession
from lamplighter.adapters.mcp_wire import (
    LEGACY,
    MAX_MESSAGE_BYTES,
    MODERN,
    SessionFailure,
    request,
)
from lamplighter.ports import Secret

URL = "https://mcp.made-up.test/mcp"
# An older legacy version a server may answer the handshake with.
OLDER = "2025-06-18"
TOKEN = "made-up-token-4f1c"
TOOLS = [
    {
        "name": "echo",
        "description": "Made-up echo.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "owner": {"type": "string", "x-mcp-header": "Owner"},
                "count": {"type": "integer", "x-mcp-header": "Count"},
                "ratio": {"type": "number", "x-mcp-header": "Ratio"},
                "loud": {"type": "boolean", "x-mcp-header": "Loud"},
                "odd": {"type": "string", "x-mcp-header": "Not a name"},
            },
        },
    }
]

type Handler = Callable[[httpx.Request], Coroutine[Any, Any, httpx.Response]]


class MadeUpServer:
    """A made-up MCP server of one revision, and every request it was sent."""

    def __init__(
        self, revision: str, session_id: str | None = None, offered: str = LEGACY
    ) -> None:
        self.revision = revision
        self.session_id = session_id
        self.offered = offered
        self.seen: list[httpx.Request] = []
        self.bodies: list[dict[str, Any]] = []

    async def __call__(self, sent: httpx.Request) -> httpx.Response:
        self.seen.append(sent)
        if sent.method == "DELETE":
            return httpx.Response(200)
        body = json.loads(sent.content)
        self.bodies.append(body)
        if "method" not in body or "id" not in body:
            return httpx.Response(202)
        return self.answer(body)

    def answer(self, body: dict[str, Any]) -> httpx.Response:
        method, message_id = body["method"], body["id"]
        if method == "server/discover":
            if self.revision == "legacy":
                return httpx.Response(404)
            found: dict[str, Any] = {
                "supportedVersions": [MODERN],
                "capabilities": {"tools": {}},
            }
            return replied(message_id, found)
        if method == "initialize":
            offered: dict[str, Any] = {
                "protocolVersion": self.offered,
                "capabilities": {"tools": {}},
            }
            headers = {"Mcp-Session-Id": self.session_id} if self.session_id else {}
            return replied(message_id, offered, headers)
        if method == "tools/list":
            return replied(message_id, {"tools": TOOLS})
        arguments = body["params"]["arguments"]
        text = {"type": "text", "text": json.dumps(arguments, sort_keys=True)}
        if self.revision == "legacy":
            # A legacy server may ask the client something on the call's stream.
            ping = {"jsonrpc": "2.0", "id": "s1", "method": "ping"}
            result = {"content": [text]}
            reply = {"jsonrpc": "2.0", "id": message_id, "result": result}
            return events(event(ping), event(reply))
        return replied(message_id, {"content": [text]})

    def methods(self) -> list[str]:
        return [each["method"] for each in self.bodies if "method" in each]

    def answers(self) -> list[tuple[dict[str, Any], httpx.Headers]]:
        posted = [each for each in self.seen if each.method == "POST"]
        return [
            (body, sent.headers)
            for sent, body in zip(posted, self.bodies, strict=True)
            if "method" not in body
        ]

    def headers_of(self, method: str) -> list[httpx.Headers]:
        return [
            sent.headers
            for sent, body in zip(
                [each for each in self.seen if each.method == "POST"],
                self.bodies,
                strict=True,
            )
            if body.get("method") == method
        ]


def replied(
    message_id: object, result: dict[str, Any], headers: dict[str, str] | None = None
) -> httpx.Response:
    message = {"jsonrpc": "2.0", "id": message_id, "result": result}
    return httpx.Response(200, json=message, headers=headers)


def events(*pieces: bytes, end: asyncio.Event | None = None) -> httpx.Response:
    async def body() -> AsyncIterator[bytes]:
        try:
            for piece in pieces:
                yield piece
            if end is not None:
                await asyncio.sleep(60)
        finally:
            if end is not None:
                end.set()

    headers = {"content-type": "text/event-stream"}
    return httpx.Response(200, headers=headers, content=body())


def event(message: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(message, ensure_ascii=False)}\n\n".encode()


def run[T](scenario: Callable[[], Awaitable[T]]) -> T:
    async def bounded() -> T:
        async with asyncio.timeout(30):
            return await scenario()

    return asyncio.run(bounded())


async def opened(handler: Handler) -> McpSession:
    transport = HttpTransport(URL, httpx.MockTransport(handler))
    session = McpSession(transport, "made-up", "0", 5)
    assert await session.open() is None
    return session


async def one_request(
    handler: Handler, message: dict[str, Any], revision: str | None = MODERN
) -> tuple[HttpTransport, Any]:
    transport = HttpTransport(URL, httpx.MockTransport(handler))
    got = await transport.request(message, revision)
    return transport, got


def call(message_id: int = 1, name: str = "echo") -> dict[str, Any]:
    return request(message_id, "tools/call", {"name": name, "arguments": {}})


# Both revisions.


def test_a_modern_server_is_found_listed_and_called_with_its_headers() -> None:
    server = MadeUpServer("modern")

    async def scenario() -> dict[str, Any] | SessionFailure:
        session = await opened(server)
        assert session.revision == MODERN
        tools = await session.list_tools(5)
        assert isinstance(tools, list) and [tool["name"] for tool in tools] == ["echo"]
        arguments = {
            "owner": "made-up-org",
            "count": 3,
            "ratio": 0.5,
            "loud": True,
            "odd": "made-up",
        }
        got = await session.call_tool("echo", arguments, 5)
        await session.close()
        return got

    got = run(scenario)
    assert isinstance(got, dict)
    (headers,) = server.headers_of("tools/call")
    assert headers["MCP-Protocol-Version"] == MODERN
    assert headers["Mcp-Method"] == "tools/call"
    assert headers["Mcp-Name"] == "echo"
    assert headers["Accept"] == "application/json, text/event-stream"
    assert headers["Content-Type"] == "application/json"
    assert headers["Mcp-Param-Owner"] == "made-up-org"
    assert headers["Mcp-Param-Count"] == "3"
    assert headers["Mcp-Param-Loud"] == "true"
    # A number with a fraction is not a header the transport page allows,
    # and a header name that cannot be sent is never learned.
    assert "Mcp-Param-Ratio" not in headers
    assert not any(name.lower().startswith("mcp-param-not") for name in headers)
    assert "Authorization" not in headers
    assert server.headers_of("server/discover")[0]["Mcp-Method"] == "server/discover"


@pytest.mark.parametrize("version", [LEGACY, OLDER])
def test_a_legacy_server_gets_its_session_id_and_version_after_the_handshake(
    version: str,
) -> None:
    server = MadeUpServer("legacy", session_id="made-up-session-7", offered=version)

    async def scenario() -> None:
        session = await opened(server)
        assert session.revision == version
        assert isinstance(await session.call_tool("echo", {}, 5), dict)
        await session.close()

    run(scenario)
    assert server.methods() == [
        "server/discover",
        "initialize",
        "notifications/initialized",
        "tools/call",
    ]
    (initialize,) = server.headers_of("initialize")
    assert "MCP-Protocol-Version" not in initialize
    assert "Mcp-Session-Id" not in initialize
    for later in ("notifications/initialized", "tools/call"):
        (headers,) = server.headers_of(later)
        assert headers["MCP-Protocol-Version"] == version
        assert headers["Mcp-Session-Id"] == "made-up-session-7"
        assert "Mcp-Method" not in headers
    # The session hands the transport the version it settled on, for answers.
    ((answered, headers),) = server.answers()
    assert answered == {"jsonrpc": "2.0", "id": "s1", "result": {}}
    assert headers["MCP-Protocol-Version"] == version
    deleted = [sent for sent in server.seen if sent.method == "DELETE"]
    assert [sent.headers["Mcp-Session-Id"] for sent in deleted] == ["made-up-session-7"]


def test_a_legacy_session_ended_by_the_server_is_dead() -> None:
    server = MadeUpServer("legacy", session_id="made-up-session-8")

    async def scenario() -> tuple[Any, Any, bool]:
        session = await opened(server)
        # From now on the made-up server has forgotten the session; pyright
        # does not let a method be replaced, which only a test does.
        server.answer = lambda body: httpx.Response(404)  # type: ignore[method-assign]
        first = await session.call_tool("echo", {}, 5)
        sent = len(server.seen)
        second = await session.call_tool("echo", {}, 5)
        assert len(server.seen) == sent, "a dead session sends nothing"
        ended = session.ended
        await session.close()
        return first, second, ended

    first, second, ended = run(scenario)
    assert isinstance(first, SessionFailure) and first.kind == "server_ended"
    assert isinstance(second, SessionFailure) and second.kind == "server_ended"
    assert ended


def test_a_missing_capability_answer_to_the_probe_never_falls_back() -> None:
    async def handler(sent: httpx.Request) -> httpx.Response:
        error = {"code": -32021, "message": "Missing capability."}
        return httpx.Response(400, json={"jsonrpc": "2.0", "id": None, "error": error})

    async def scenario() -> SessionFailure | None:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        return await McpSession(transport, "made-up", "0", 5).open()

    opened_ = run(scenario)
    assert isinstance(opened_, SessionFailure)
    assert (opened_.kind, opened_.code) == ("protocol_error", -32021)


def refused_connection(sent: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("made-up refusal", request=sent)


def needs_sign_in(sent: httpx.Request) -> httpx.Response:
    return httpx.Response(401)


def asks_a_wait(sent: httpx.Request) -> httpx.Response:
    return httpx.Response(429, headers={"Retry-After": "7"})


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (needs_sign_in, "sign_in_needed"),
        (asks_a_wait, "throttled"),
        (refused_connection, "unreachable"),
    ],
    ids=["sign-in", "wait", "no connection"],
)
def test_a_probe_that_cannot_reach_the_server_ends_the_opening_with_no_handshake(
    answer: Callable[[httpx.Request], httpx.Response], kind: str
) -> None:
    methods: list[str] = []

    async def handler(sent: httpx.Request) -> httpx.Response:
        methods.append(json.loads(sent.content)["method"])
        return answer(sent)

    async def scenario() -> SessionFailure | None:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        return await McpSession(transport, "made-up", "0", 5).open()

    opened_ = run(scenario)
    assert isinstance(opened_, SessionFailure) and opened_.kind == kind
    # Says nothing of the revision, so the legacy handshake is not tried.
    assert methods == ["server/discover"]


# The status table.


@pytest.mark.parametrize(
    ("answer", "kind", "code"),
    [
        (
            httpx.Response(401, json={"result": {"isError": True}}),
            "sign_in_needed",
            None,
        ),
        (
            httpx.Response(
                403,
                headers={
                    "WWW-Authenticate": 'Bearer error="insufficient_scope", '
                    'scope="made-up.read made-up.write"'
                },
            ),
            "sign_in_needed",
            None,
        ),
        (httpx.Response(403), "bad_reply", 403),
        (httpx.Response(429, headers={"Retry-After": "7"}), "throttled", None),
        (
            httpx.Response(302, headers={"Location": "https://elsewhere.test/"}),
            "bad_reply",
            302,
        ),
        (httpx.Response(404), "bad_reply", 404),
        (httpx.Response(500, text="made-up failure"), "bad_reply", 500),
        (httpx.Response(202), "bad_reply", 202),
        (httpx.Response(200, text="made-up words"), "bad_reply", 200),
        (
            httpx.Response(200, json={"jsonrpc": "2.0", "id": 99, "result": {}}),
            "bad_reply",
            None,
        ),
        (
            httpx.Response(
                200, content=b"not json", headers={"content-type": "application/json"}
            ),
            "bad_reply",
            None,
        ),
        (
            httpx.Response(
                400,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "error": {"code": -32602, "message": "x"},
                },
            ),
            "protocol_error",
            -32602,
        ),
        (httpx.Response(400, text="made-up"), "bad_reply", 400),
    ],
    ids=[
        "401 whatever its body says",
        "403 with too little scope",
        "403 otherwise",
        "429",
        "a redirect, not followed",
        "404 with no session",
        "500",
        "202 to a request",
        "200 of another type",
        "a reply to another id",
        "a body that is not JSON",
        "400 with a JSON-RPC error",
        "400 with no JSON-RPC error",
    ],
)
def test_each_answer_is_read_by_its_status_and_type(
    answer: httpx.Response, kind: str, code: int | None
) -> None:
    async def handler(sent: httpx.Request) -> httpx.Response:
        return answer

    async def scenario() -> tuple[HttpTransport, Any]:
        return await one_request(handler, call())

    transport, got = run(scenario)
    if kind == "protocol_error":
        assert got.error["code"] == code
        return
    assert isinstance(got, SessionFailure)
    assert (got.kind, got.code) == (kind, code)
    assert not transport.ended


def test_the_scope_named_and_the_wait_asked_are_kept() -> None:
    scoped = 'Bearer error="insufficient_scope", scope="made-up.read made-up.write"'
    answers = [
        httpx.Response(403, headers={"WWW-Authenticate": scoped}),
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}),
    ]

    async def handler(sent: httpx.Request) -> httpx.Response:
        return answers.pop(0)

    async def scenario() -> list[Any]:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        return [await transport.request(call(place), MODERN) for place in (1, 2, 3)]

    scope, seconds, dated = run(scenario)
    assert scope.detail == "made-up.read made-up.write"
    assert seconds.retry_after_s == 7
    assert dated.kind == "throttled" and dated.retry_after_s is None


def test_a_connection_that_never_opens_is_unreachable_and_not_dead() -> None:
    async def handler(sent: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("made-up refusal", request=sent)

    transport, got = run(lambda: one_request(handler, call()))
    assert isinstance(got, SessionFailure) and got.kind == "unreachable"
    assert not transport.ended


def test_a_connection_that_breaks_after_the_request_ends_the_transport() -> None:
    async def body() -> AsyncIterator[bytes]:
        yield b"data: {"
        raise httpx.ReadError("made-up reset")

    async def handler(sent: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=body()
        )

    transport, got = run(lambda: one_request(handler, call()))
    assert isinstance(got, SessionFailure) and got.kind == "server_ended"
    assert transport.ended and transport.failure == got


# Event streams.


def test_an_event_stream_skips_comments_and_notifications_until_the_reply() -> None:
    reply: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "result": {"content": []}}
    progress: dict[str, Any] = {
        "jsonrpc": "2.0",
        "method": "notifications/progress",
        "params": {},
    }
    other: dict[str, Any] = {"jsonrpc": "2.0", "id": 77, "result": {}}

    async def handler(sent: httpx.Request) -> httpx.Response:
        return events(
            b": made-up comment\n\n", event(progress), event(other), event(reply)
        )

    transport, got = run(lambda: one_request(handler, call()))
    assert got.result == {"content": []}
    assert transport.dropped == 1


def test_a_reply_cut_inside_a_character_is_put_back_together() -> None:
    text = "made-up café ☕"
    whole = event({"jsonrpc": "2.0", "id": 1, "result": {"text": text}})
    cut = whole.index("☕".encode()) + 1

    async def handler(sent: httpx.Request) -> httpx.Response:
        return events(whole[:cut], whole[cut:])

    _, got = run(lambda: one_request(handler, call()))
    assert got.result == {"text": text}


def test_a_stream_past_the_cap_is_a_bad_reply_though_a_reply_follows() -> None:
    # Comment lines of 1 MiB each, so no one piece is over the cap, and the
    # reply after them is never read.
    piece = b": " + b"x" * (1024 * 1024) + b"\n"
    reply = event({"jsonrpc": "2.0", "id": 1, "result": {}})

    async def handler(sent: httpx.Request) -> httpx.Response:
        return events(*[piece] * (MAX_MESSAGE_BYTES // len(piece) + 2), reply)

    _, got = run(lambda: one_request(handler, call()))
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"


def test_a_stream_that_ends_with_no_reply_is_a_bad_reply() -> None:
    async def handler(sent: httpx.Request) -> httpx.Response:
        return events(b": nothing more\n\n")

    _, got = run(lambda: one_request(handler, call()))
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"


@pytest.mark.parametrize("revision", [MODERN, LEGACY, OLDER])
def test_a_server_s_request_is_answered_only_in_the_legacy_revision(
    revision: str,
) -> None:
    posted: list[dict[str, Any]] = []
    versions: list[str | None] = []
    ping: dict[str, Any] = {"jsonrpc": "2.0", "id": "s1", "method": "ping"}
    sampling: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": "s2",
        "method": "sampling/createMessage",
    }
    reply: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "result": {}}

    async def handler(sent: httpx.Request) -> httpx.Response:
        body = json.loads(sent.content)
        if body.get("id") != 1:
            posted.append(body)
            versions.append(sent.headers.get("MCP-Protocol-Version"))
            return httpx.Response(202)
        return events(event(ping), event(sampling), event(reply))

    async def scenario() -> tuple[HttpTransport, Any]:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        if revision != MODERN:
            transport.serve_legacy_requests(revision)
        return transport, await transport.request(call(), revision)

    transport, got = run(scenario)
    assert got.result == {}
    if revision == MODERN:
        assert posted == [] and transport.dropped == 2
        return
    assert posted[0] == {"jsonrpc": "2.0", "id": "s1", "result": {}}
    assert posted[1]["id"] == "s2" and posted[1]["error"]["code"] == -32601
    # Each answer carries the version the handshake settled on.
    assert versions == [revision, revision]


# Cancels.


@pytest.mark.parametrize("revision", [MODERN, LEGACY, OLDER])
def test_a_deadline_closes_the_stream_and_in_legacy_posts_the_cancel(
    revision: str,
) -> None:
    closed = asyncio.Event()
    posted: list[dict[str, Any]] = []
    versions: list[str | None] = []

    async def handler(sent: httpx.Request) -> httpx.Response:
        body = json.loads(sent.content)
        if "id" not in body:
            posted.append(body)
            versions.append(sent.headers.get("MCP-Protocol-Version"))
            return httpx.Response(202)
        return events(b": working\n\n", end=closed)

    async def scenario() -> bool:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.3):
                await transport.request(call(5), revision)
        await asyncio.wait_for(closed.wait(), 2)
        return transport.ended

    assert run(scenario) is False
    if revision == MODERN:
        assert posted == []
    else:
        (cancel,) = posted
        assert cancel["method"] == "notifications/cancelled"
        assert cancel["params"]["requestId"] == 5
        assert versions == [revision]


# The bearer.


def test_the_token_is_sent_and_never_shown() -> None:
    server = MadeUpServer("modern")

    async def scenario() -> HttpTransport:
        transport = HttpTransport(URL, httpx.MockTransport(server))
        transport.use_token(Secret("made_up_token", TOKEN))
        await transport.request(call(), MODERN)
        return transport

    transport = run(scenario)
    (sent,) = server.seen
    assert sent.headers["Authorization"] == f"Bearer {TOKEN}"
    for shown in (repr(transport), str(transport), repr(sent), repr(sent.headers)):
        assert TOKEN not in shown and "4f1c" not in shown


def test_the_client_ignores_proxies_follows_no_redirect_and_has_no_timeout() -> None:
    # A proxy named in the environment would see every request and token,
    # and a redirect could send the token to another host.
    client = mcp_http_client(None, None)
    assert client.trust_env is False
    assert client.follow_redirects is False
    assert client.timeout == httpx.Timeout(None)


class WatchedBody(httpx.AsyncByteStream):
    """A body that sends one piece and then waits, and says whether it was closed."""

    def __init__(self) -> None:
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b": working\n\n"
        await asyncio.sleep(60)

    async def aclose(self) -> None:
        self.closed = True


def test_the_transport_itself_closes_the_stream_it_stops_reading() -> None:
    # Only the response's close reaches `aclose`; the cancel passing through
    # the body does not.
    body = WatchedBody()

    async def handler(sent: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=body
        )

    async def scenario() -> None:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.3):
                await transport.request(call(), MODERN)

    run(scenario)
    assert body.closed


def test_the_legacy_cancel_is_posted_even_when_the_caller_is_cancelled_again() -> None:
    posted: list[dict[str, Any]] = []
    cancel_reached = asyncio.Event()
    let_go = asyncio.Event()

    async def handler(sent: httpx.Request) -> httpx.Response:
        body = json.loads(sent.content)
        if "id" in body:
            return events(b": working\n\n", end=asyncio.Event())
        cancel_reached.set()
        await let_go.wait()
        posted.append(body)
        # The cancel's answer is never read, a failure included.
        return httpx.Response(500)

    async def scenario() -> bool:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        task = asyncio.ensure_future(transport.request(call(9), LEGACY))
        await asyncio.sleep(0.1)
        task.cancel()
        await cancel_reached.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        let_go.set()
        while not posted:
            await asyncio.sleep(0.01)
        return transport.ended

    assert run(scenario) is False
    assert posted[0]["params"]["requestId"] == 9


def test_a_json_body_past_the_cap_is_a_bad_reply() -> None:
    async def body() -> AsyncIterator[bytes]:
        piece = b" " * (1024 * 1024)
        for _ in range(MAX_MESSAGE_BYTES // len(piece) + 1):
            yield piece

    async def handler(sent: httpx.Request) -> httpx.Response:
        headers = {"content-type": "application/json"}
        return httpx.Response(200, headers=headers, content=body())

    _, got = run(lambda: one_request(handler, call()))
    assert isinstance(got, SessionFailure) and got.kind == "bad_reply"


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(
            200, content=b"[" * 100_000, headers={"content-type": "application/json"}
        ),
        httpx.Response(
            200,
            stream=httpx.ByteStream(b"made-up, not gzip"),
            headers={"content-type": "application/json", "content-encoding": "gzip"},
        ),
        httpx.Response(
            200,
            content=b'{"jsonrpc": "2.0", "id": 1, "result": {"n": NaN}}',
            headers={"content-type": "application/json"},
        ),
        httpx.Response(429, headers={"Retry-After": "9" * 5_000}),
        # Read from the wire as latin-1, as httpx reads a header's bytes.
        httpx.Response(429, headers=[(b"Retry-After", "\u00b2".encode("latin-1"))]),
    ],
    ids=[
        "nested too deep",
        "a wrong encoding",
        "a number no save can hold",
        "a wait of 5,000 digits",
        "a digit that is not ASCII",
    ],
)
def test_a_hostile_answer_gives_a_failure_value_and_raises_nothing(
    answer: httpx.Response,
) -> None:
    async def handler(sent: httpx.Request) -> httpx.Response:
        return answer

    _, got = run(lambda: one_request(handler, call()))
    assert isinstance(got, SessionFailure)
    assert got.kind in ("bad_reply", "throttled")
    assert got.retry_after_s is None


def test_an_event_nested_too_deep_is_dropped_and_the_reply_still_read() -> None:
    reply: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "result": {}}

    async def handler(sent: httpx.Request) -> httpx.Response:
        return events(b"data: " + b"[" * 100_000 + b"\n\n", event(reply))

    transport, got = run(lambda: one_request(handler, call()))
    assert got.result == {} and transport.dropped == 1


def test_an_event_no_save_can_hold_is_dropped_and_the_next_reply_read() -> None:
    reply: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "result": {}}
    unsavable = b'data: {"jsonrpc": "2.0", "id": 1, "result": {"t": "\\ud800"}}\n\n'

    async def handler(sent: httpx.Request) -> httpx.Response:
        return events(unsavable, event(reply))

    transport, got = run(lambda: one_request(handler, call()))
    assert got.result == {} and transport.dropped == 1


def test_a_404_to_a_notification_of_a_legacy_session_ends_it() -> None:
    async def handler(sent: httpx.Request) -> httpx.Response:
        body = json.loads(sent.content)
        if body.get("method") == "initialize":
            offered: dict[str, Any] = {"protocolVersion": LEGACY, "capabilities": {}}
            return replied(body["id"], offered, {"Mcp-Session-Id": "made-up-10"})
        return httpx.Response(404)

    async def scenario() -> tuple[SessionFailure | None, bool]:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        await transport.request(request(1, "initialize", {}), None)
        initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        said = await transport.notify(initialized, LEGACY)
        return said, transport.ended

    said, ended = run(scenario)
    assert isinstance(said, SessionFailure) and said.kind == "server_ended"
    assert ended


def test_a_session_id_on_a_refused_handshake_is_not_kept() -> None:
    seen: list[httpx.Request] = []

    async def handler(sent: httpx.Request) -> httpx.Response:
        seen.append(sent)
        error = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "x"}}
        return httpx.Response(400, json=error, headers={"Mcp-Session-Id": "made-up-11"})

    async def scenario() -> None:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        await transport.request(request(1, "initialize", {}), None)
        await transport.request(call(2), LEGACY)

    run(scenario)
    assert "Mcp-Session-Id" not in seen[1].headers


def test_close_twice_a_failed_delete_and_a_call_after_close() -> None:
    deletes: list[httpx.Request] = []

    async def handler(sent: httpx.Request) -> httpx.Response:
        if sent.method == "DELETE":
            deletes.append(sent)
            raise httpx.ConnectError("made-up refusal", request=sent)
        body = json.loads(sent.content)
        offered: dict[str, Any] = {"protocolVersion": LEGACY, "capabilities": {}}
        return replied(body["id"], offered, {"Mcp-Session-Id": "made-up-12"})

    async def scenario() -> Any:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        await transport.request(request(1, "initialize", {}), None)
        await transport.close()
        await transport.close()
        return await transport.request(call(2), LEGACY)

    after = run(scenario)
    assert isinstance(after, SessionFailure) and after.kind == "server_ended"
    assert len(deletes) == 1


def test_a_token_with_colons_is_sent() -> None:
    server = MadeUpServer("modern")
    # `!` and `~` are the first and last characters a token may hold.
    token = "!made-up:4f1c:token~"

    async def scenario() -> None:
        transport = HttpTransport(URL, httpx.MockTransport(server))
        transport.use_token(Secret("made_up_token", token))
        await transport.request(call(), MODERN)

    run(scenario)
    (sent,) = server.seen
    assert sent.headers["Authorization"] == f"Bearer {token}"


@pytest.mark.parametrize(
    "tail",
    ["\r\nX-Made-Up: 1", " made-up", "\tmade-up", "\x7fmade-up", "-m\u00e4de-up"],
    ids=["line break", "space", "tab", "delete", "not ASCII"],
)
def test_a_token_that_is_not_a_bearer_token_is_never_sent_or_shown(
    tail: str,
) -> None:
    seen: list[httpx.Request] = []

    async def handler(sent: httpx.Request) -> httpx.Response:
        seen.append(sent)
        return httpx.Response(202)

    async def scenario() -> Any:
        transport = HttpTransport(URL, httpx.MockTransport(handler))
        transport.use_token(Secret("made_up_token", TOKEN + tail))
        return await transport.request(call(), MODERN)

    got = run(scenario)
    assert isinstance(got, SessionFailure) and got.kind == "sign_in_needed"
    assert seen == []
    assert TOKEN not in repr(got)
