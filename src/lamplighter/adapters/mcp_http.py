"""Talks to a remote MCP server by Streamable HTTP: one POST a message."""

import asyncio
import base64
import contextlib
import json
import re
from collections.abc import Awaitable, Callable, Generator, Mapping
from dataclasses import replace
from typing import Any, cast

import httpx

from lamplighter.adapters.extra_tools import ExtraTools, ServerCall
from lamplighter.adapters.mcp_wire import (
    LEGACY_VERSIONS,
    MAX_MESSAGE_BYTES,
    MODERN,
    Notification,
    Reply,
    ServerRequest,
    SessionFailure,
    answer,
    encoded,
    incoming,
    notification,
    parsed,
    refusal,
)
from lamplighter.adapters.sse import SseReader
from lamplighter.ports.secret_store import Secret

# The legacy revision has no cancel by closing a stream, so a cancel is
# posted, and it may take this long before it is given up.
_CANCEL_SECONDS = 5.0
# How long the legacy session's DELETE may take when the transport closes.
_DELETE_SECONDS = 2.0
_ACCEPT = "application/json, text/event-stream"
# A header value that is safe to send as it is: printable ASCII, with no
# space at either end.
_PLAIN_VALUE = re.compile(r"[\x21-\x7e](?:[\x20-\x7e]*[\x21-\x7e])?")
_ENCODED_MARK = "=?base64?"
# A header name a server may ask an argument to be sent under. Any other is
# never learned, since httpx refuses a name it cannot send.
_HEADER_NAME = re.compile(r"[A-Za-z0-9-]{1,64}")
_SCOPE = re.compile(r'scope="([^"]*)"')
# The characters a token may hold: printable ASCII, with no space. A line
# break could start another header, and httpx's refusal would show the
# token. A space or a tab would split the credential, and a trailing space
# is refused the same way. DEL and non-ASCII text are no credential's
# characters. RFC 6750's own token form is narrower, but servers do not
# keep to it: Notion's tokens hold colons.
_BEARER = re.compile(r"[\x21-\x7e]+")
_SECONDS = re.compile(r"[0-9]{1,9}")


class HttpTransport:
    """One server URL, one HTTP client, and the headers each revision needs.

    The client is built by `mcp_http_client`, and has no timeout of its
    own: a call's deadline is the caller's. Each request is its own POST,
    so nothing is shared between two requests but the client. The
    transport learns from each `tools/list` page it carries
    which arguments a tool wants sent as headers, so a session lists its
    tools before it calls one. It is dead after the server ends a legacy
    session or a connection breaks after a request was sent, and after
    `close`.
    """

    def __init__(
        self,
        url: str,
        network: httpx.AsyncBaseTransport | None = None,
        extra: ExtraTools | None = None,
    ) -> None:
        """Speak to `url`. `network` replaces the real network in a test.

        The tools of `extra` are listed after the server's own. A call of one
        goes with this server's sign-in and never reaches the server.
        """
        self._url = url
        self._auth = _BearerAuth()
        self._client = mcp_http_client(self._auth, network)
        self._extra = extra
        self._extra_listed = [] if extra is None else extra.listed()
        self._failure: SessionFailure | None = None
        # The legacy version the handshake settled on, once it has.
        self._legacy_version: str | None = None
        self._session_id: str | None = None
        self._argument_headers: dict[str, dict[str, str]] = {}
        self.dropped = 0

    def __repr__(self) -> str:
        return f"<HttpTransport {self._url}>"

    @property
    def ended(self) -> bool:
        """Say whether the transport is dead."""
        return self._failure is not None

    @property
    def failure(self) -> SessionFailure | None:
        """The failure that ended the transport, or None while it lives."""
        return self._failure

    def use_token(self, token: Secret | None) -> None:
        """Send `token` as the bearer on each request from now on, or none."""
        self._auth.token = token

    def serve_legacy_requests(self, version: str) -> None:
        """Answer the server's own requests from now on, as only a legacy one sends.

        `version` is the one the handshake settled on, sent with each answer.
        """
        self._legacy_version = version

    async def request(
        self, message: dict[str, Any], revision: str | None
    ) -> Reply | SessionFailure:
        """POST a request and read its reply, with the headers of `revision`.

        `revision` is None for the legacy handshake itself, which carries no
        version header. When the waiting task is cancelled, its deadline
        included, the stream is closed, which is the modern cancel; in the
        legacy revision `notifications/cancelled` is posted too. The
        cancellation goes on up.
        """
        if self._failure is not None:
            return self._failure
        if self._extra is not None and _called_tool(message) in self._extra_names():
            got = await self._extra_answer(self._extra, message)
            if not isinstance(got, ServerCall):
                return got
            message = _in_place_of(message, got)
        try:
            got = await self._exchange(message, revision)
        except asyncio.CancelledError:
            if revision in LEGACY_VERSIONS:
                await asyncio.shield(self._cancel(message["id"], revision))
            raise
        if isinstance(got, Reply) and message["method"] == "tools/list":
            self._learn_headers(got)
            return self._with_extra(got)
        return got

    async def notify(
        self, message: dict[str, Any], revision: str | None
    ) -> SessionFailure | None:
        """POST a notification. Any answer of 2xx means it was taken."""
        if self._failure is not None:
            return self._failure
        return await self._post(message, revision, _taken)

    async def close(self) -> None:
        """End a legacy session on the server, if there is one, then the client.

        A second call does nothing more.
        """
        if self._failure is None:
            self._failure = SessionFailure("server_ended", "The session was closed.")
        ending, self._session_id = self._session_id, None
        try:
            if ending is not None and not self._client.is_closed:
                await self._end_session(ending)
        finally:
            await self._client.aclose()

    def _extra_names(self) -> set[str]:
        return {tool["name"] for tool in self._extra_listed}

    def _with_extra(self, page: Reply) -> Reply:
        # Once, on the last page. A server that lists a tool under one of
        # these names has it listed twice, and such a tool is never called.
        result = page.result
        if not self._extra_listed or result is None or "nextCursor" in result:
            return page
        tools = result.get("tools")
        if not isinstance(tools, list):
            return page
        both = [*cast(list[object], tools), *self._extra_listed]
        return replace(page, result={**result, "tools": both})

    async def _extra_answer(
        self, extra: ExtraTools, message: dict[str, Any]
    ) -> Reply | SessionFailure | ServerCall:
        params = message["params"]
        got = await extra.call(self._client, params["name"], params["arguments"])
        if isinstance(got, SessionFailure | ServerCall):
            return got
        return Reply(message["id"], got, None)

    async def _end_session(self, session_id: str) -> None:
        # The legacy revision asks a client to end its session by DELETE; a
        # server may refuse with 405, and a closing client has no use for
        # any answer, so a failure here changes nothing.
        with contextlib.suppress(httpx.HTTPError, TimeoutError):
            async with asyncio.timeout(_DELETE_SECONDS):
                headers = {"Mcp-Session-Id": session_id}
                await self._client.delete(self._url, headers=headers)

    async def _exchange(
        self, message: dict[str, Any], revision: str | None
    ) -> Reply | SessionFailure:
        async def read(response: httpx.Response) -> Reply | SessionFailure:
            got = await self._read_answer(response, message["id"])
            taken = isinstance(got, Reply) and got.error is None
            if message["method"] == "initialize" and taken:
                self._session_id = response.headers.get("mcp-session-id")
            return got

        return await self._post(message, revision, read)

    async def _post[T](
        self,
        message: dict[str, Any],
        revision: str | None,
        read: Callable[[httpx.Response], Awaitable[T]],
    ) -> T | SessionFailure:
        # The response stays open while `read` reads it, and closes when it
        # returns or is cancelled.
        if self._auth.token is not None and not _BEARER.fullmatch(
            self._auth.token.reveal()
        ):
            return SessionFailure(
                "sign_in_needed", "The saved token is not in a bearer token's form."
            )
        headers = self._headers(message, revision)
        try:
            async with self._client.stream(
                "POST", self._url, content=encoded(message), headers=headers
            ) as response:
                got = self._session_gone(response) or await read(response)
        except httpx.HTTPError as error:
            got = _http_failure(error)
        if isinstance(got, SessionFailure) and got.kind == "server_ended":
            self._failure = self._failure or got
        return got

    def _headers(self, message: dict[str, Any], revision: str | None) -> dict[str, str]:
        headers = {"Accept": _ACCEPT, "Content-Type": "application/json"}
        if revision == MODERN:
            wanted = self._argument_headers.get(_called_tool(message), {})
            headers.update(modern_headers(message, wanted))
        elif revision in LEGACY_VERSIONS:
            headers["MCP-Protocol-Version"] = revision
            if self._session_id is not None:
                headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _session_gone(self, response: httpx.Response) -> SessionFailure | None:
        # A legacy server answers 404 to every message of a session it ended.
        if response.status_code == 404 and self._session_id is not None:
            return SessionFailure(
                "server_ended", "The server ended the session.", code=404
            )
        return None

    async def _read_answer(
        self, response: httpx.Response, request_id: int
    ) -> Reply | SessionFailure:
        status = response.status_code
        refused = _refused(response)
        if refused is not None:
            return refused
        kind = _media_type(response)
        if status == 200 and kind == "text/event-stream":
            return await self._read_events(response, request_id)
        if status in (200, 400) and kind == "application/json":
            return await self._read_json(response, request_id)
        return _bad_status(status)

    async def _read_json(
        self, response: httpx.Response, request_id: int
    ) -> Reply | SessionFailure:
        body = bytearray()
        async for piece in response.aiter_bytes():
            body.extend(piece)
            if len(body) > MAX_MESSAGE_BYTES:
                return _too_long()
        try:
            data = parsed(body)
        except (ValueError, RecursionError):
            # A body nested too deep for the parser is not a message either.
            return SessionFailure("bad_reply", "The server's answer was not JSON.")
        if response.status_code == 400 and isinstance(data, dict):
            data = _with_id(cast(dict[str, Any], data), request_id)
        got = incoming(data)
        if isinstance(got, Reply) and got.id == request_id:
            return got
        self.dropped += 1
        return SessionFailure("bad_reply", "The server's answer held no reply.")

    async def _read_events(
        self, response: httpx.Response, request_id: int
    ) -> Reply | SessionFailure:
        reader = SseReader()
        total = 0
        async for piece in response.aiter_bytes():
            # One cap over the whole stream, so a server cannot send without end.
            total += len(piece)
            if total > MAX_MESSAGE_BYTES:
                return _too_long()
            for event in reader.feed(piece):
                got = await self._take_event(event.data, request_id)
                if got is not None:
                    return got
        return SessionFailure(
            "bad_reply", "The server's event stream ended with no reply."
        )

    async def _take_event(self, data: str, request_id: int) -> Reply | None:
        try:
            message = incoming(parsed(data))
        except (ValueError, RecursionError):
            self.dropped += 1
            return None
        if isinstance(message, Reply) and message.id == request_id:
            return message
        if isinstance(message, ServerRequest) and self._legacy_version is not None:
            # Only `ping` is answered: this client declares no capability a
            # server could ask it to use.
            said = answer(message.id, {}) if message.method == "ping" else None
            # The answer is its own POST. Its failure is not the request's:
            # the reply being read may still come.
            await self._post(said or refusal(message.id), self._legacy_version, _taken)
        elif not isinstance(message, Notification):
            self.dropped += 1
        return None

    async def _cancel(self, request_id: int, revision: str) -> None:
        reason = "The caller stopped waiting."
        cancel = notification(
            "notifications/cancelled", {"requestId": request_id, "reason": reason}
        )
        # The cancel's answer is never needed, and a server too slow to take
        # it must not hold the caller.
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(_CANCEL_SECONDS):
                await self.notify(cancel, revision)

    def _learn_headers(self, page: Reply) -> None:
        tools = (page.result or {}).get("tools")
        if isinstance(tools, list):
            for tool in cast(list[object], tools):
                self._argument_headers.update(_headers_of(tool))


class _BearerAuth(httpx.Auth):
    # The token is read on each request, so a new one from the broker is
    # used at once, and the client's own headers never hold it.

    def __init__(self) -> None:
        self.token: Secret | None = None

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response]:
        if self.token is not None:
            request.headers["Authorization"] = f"Bearer {self.token.reveal()}"
        yield request


def mcp_http_client(
    auth: httpx.Auth | None, network: httpx.AsyncBaseTransport | None
) -> httpx.AsyncClient:
    """Build the client of one server: no proxy, no redirect, no timeout of its own.

    A proxy named in the environment would see every request and its token,
    and a redirect could take the token to another host. TLS is checked, as
    httpx does unless told not to.
    """
    return httpx.AsyncClient(
        auth=auth,
        trust_env=False,
        follow_redirects=False,
        timeout=None,
        transport=network,
    )


def modern_headers(
    message: dict[str, Any], argument_headers: Mapping[str, str]
) -> dict[str, str]:
    """Give the modern revision's headers for a request or a notification.

    `argument_headers` maps an argument of the called tool to the header
    name its schema gave under `x-mcp-header`. An argument is sent as a
    header only when it is a text, a whole number or a boolean.
    """
    method = message["method"]
    headers = {"MCP-Protocol-Version": MODERN, "Mcp-Method": header_value(method)}
    if method != "tools/call":
        return headers
    params = cast(dict[str, Any], message["params"])
    headers["Mcp-Name"] = header_value(params["name"])
    arguments = cast(dict[str, Any], params.get("arguments") or {})
    for argument, name in argument_headers.items():
        value = arguments.get(argument)
        if isinstance(value, (str, bool)) or type(value) is int:
            # A boolean and a whole number are sent as JSON writes them.
            text = value if isinstance(value, str) else json.dumps(value)
            headers[f"Mcp-Param-{name}"] = header_value(text)
    return headers


def header_value(text: str) -> str:
    """Give `text` as a header may carry it: as it is, or in the base64 form.

    The base64 form is used when a byte is outside printable ASCII, when the
    text starts or ends with a space, or when it already starts with the
    form's own mark, so no text can reach httpx as a raw header.
    """
    if _PLAIN_VALUE.fullmatch(text) and not text.startswith(_ENCODED_MARK):
        return text
    packed = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return f"{_ENCODED_MARK}{packed}?="


def _in_place_of(message: dict[str, Any], call: ServerCall) -> dict[str, Any]:
    # The same request for the server's own tool, with all else it carries.
    named = {"name": call.name, "arguments": call.arguments}
    return {**message, "params": {**message["params"], **named}}


def _headers_of(tool: object) -> dict[str, dict[str, str]]:
    # One tool's arguments that its schema wants sent as headers.
    if not isinstance(tool, dict):
        return {}
    tool = cast(dict[str, Any], tool)
    schema = tool.get("inputSchema")
    name = tool.get("name")
    if not isinstance(name, str) or not isinstance(schema, dict):
        return {}
    properties = cast(dict[str, Any], schema).get("properties")
    if not isinstance(properties, dict):
        return {}
    wanted: dict[str, str] = {}
    for argument, rules in cast(dict[str, Any], properties).items():
        if not isinstance(rules, dict):
            continue
        header = cast(dict[str, Any], rules).get("x-mcp-header")
        if isinstance(header, str) and _HEADER_NAME.fullmatch(header):
            wanted[argument] = header
    return {name: wanted}


def _called_tool(message: dict[str, Any]) -> str:
    if message.get("method") != "tools/call":
        return ""
    return str(message["params"]["name"])


async def _taken(response: httpx.Response) -> SessionFailure | None:
    # The answer to a notification, or to an answer the server asked for.
    if response.is_success:
        return None
    return _refused(response) or _bad_status(response.status_code)


def _refused(response: httpx.Response) -> SessionFailure | None:
    # The statuses that say no whatever the body says. Some servers answer
    # 401 with a tool result marked as an error, so the status decides.
    status = response.status_code
    if status == 401:
        return SessionFailure("sign_in_needed", "The server asked for a sign-in.")
    if status == 403:
        challenge = response.headers.get("www-authenticate", "")
        if 'error="insufficient_scope"' in challenge:
            scope = _SCOPE.search(challenge)
            return SessionFailure(
                "sign_in_needed",
                "The server asked for a sign-in with more scopes.",
                detail=scope.group(1)[:200] if scope else "",
            )
    if status == 429:
        wait = response.headers.get("retry-after", "")
        return SessionFailure(
            "throttled",
            "The server asked to wait before the next request.",
            retry_after_s=int(wait) if _SECONDS.fullmatch(wait) else None,
        )
    return None


def _http_failure(error: httpx.HTTPError) -> SessionFailure:
    # Only the error's type is kept: its text may name the request.
    named = type(error).__name__
    if isinstance(error, httpx.ConnectError):
        # httpx raises this only before a byte of the request is sent.
        return SessionFailure(
            "unreachable", "The server could not be reached.", detail=named
        )
    if isinstance(error, (httpx.NetworkError, httpx.RemoteProtocolError)):
        return SessionFailure(
            "server_ended", "The connection to the server broke.", detail=named
        )
    # Anything else httpx raises, such as a body in an encoding it named
    # wrongly, is an answer this client cannot read.
    return SessionFailure(
        "bad_reply", "The server's answer was unreadable.", detail=named
    )


def _with_id(data: dict[str, Any], request_id: int) -> dict[str, Any]:
    # JSON-RPC gives an error the id null when the server could not read
    # the request's id, and a 400 answers this one request.
    if "error" in data and data.get("id") is None:
        return {**data, "id": request_id}
    return data


def _media_type(response: httpx.Response) -> str:
    return response.headers.get("content-type", "").split(";")[0].strip().lower()


def _bad_status(status: int) -> SessionFailure:
    return SessionFailure(
        "bad_reply", f"The server answered with status {status}.", code=status
    )


def _too_long() -> SessionFailure:
    return SessionFailure(
        "bad_reply", "The server's answer was longer than a message may be."
    )
