"""One MCP session: finds the server's revision, lists its tools and calls them."""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import (
    LEGACY,
    LEGACY_VERSIONS,
    META_CAPABILITIES,
    META_VERSION,
    MODERN,
    RequestIds,
    SessionFailure,
    error_failure,
    notification,
    request,
)

type Transport = StdioTransport | HttpTransport

# The spec gives no wait for `server/discover`. This is the Python SDK's.
PROBE_SECONDS = 10.0
# The legacy handshake is never cancelled, so its wait ends the session.
_INITIALIZE_SECONDS = 30.0
# The modern errors that say the server is modern, so the client must not
# fall back: a header that does not match the body, a capability the
# request lacks, and a version the server does not speak.
_HEADER_MISMATCH = -32020
_MISSING_CAPABILITY = -32021
_UNSUPPORTED_VERSION = -32022
# Bounds on `tools/list`, so a server cannot keep the client paging.
_MOST_PAGES = 100
_MOST_TOOLS = 1_000
# A result that asks for input with none named may be retried at once.
_INPUT_RETRIES = 3
# Failures of the probe that say nothing about the revision, and end the
# opening: the server cannot be reached, or wants a sign-in first.
_ENDS_OPEN = ("unreachable", "sign_in_needed", "throttled")

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class InputAsked:
    """A call the server runs only once it is given input.

    `requests` is the result's `inputRequests`, by key, as the server sent
    them. `state` is its `requestState`, to be sent back as it came, or None
    when it gave none.
    """

    requests: dict[str, Any]
    state: str | None


class McpSession:
    """A session with one MCP server, over one transport.

    Callers can rely on this:

    - Every call gives its result or a `SessionFailure`, and raises only a
      cancellation.
    - `open` tries the modern revision first by `server/discover` and falls
      back to the legacy handshake by the spec's own rule, never keyed to
      one error code. It is called once.
    - A call's deadline is the caller's. `timed_out` sends a cancel and
      leaves the session open and usable.
    - Once the session is dead, every call gives the saved failure at once,
      and nothing starts a new process or handshake. Whoever owns it makes
      a new one. `ended` turns true when that happens, on stdio as soon as
      the server's output ends, with no call.
    - A modern session sends its client capabilities on every request,
      `server/discover` and tool lists included, and a legacy one sends
      none.
    """

    def __init__(
        self,
        transport: Transport,
        name: str,
        client_version: str,
        probe_seconds: float = PROBE_SECONDS,
        capabilities: Mapping[str, Any] | None = None,
    ) -> None:
        """Speak over `transport` to the server called `name` in the log.

        `capabilities` are the client's, which the modern revision sends in
        each request's `_meta`. None sends none.
        """
        self._transport = transport
        self._name = name
        self._client_version = client_version
        self._probe_seconds = probe_seconds
        self._capabilities = dict(capabilities or {})
        self._ids = RequestIds()
        self._revision: str | None = None
        self._failure: SessionFailure | None = None

    @property
    def revision(self) -> str | None:
        """The revision found by `open`, or None before it."""
        return self._revision

    @property
    def ended(self) -> bool:
        """Say whether the session is dead."""
        return self.failure is not None

    @property
    def failure(self) -> SessionFailure | None:
        """The failure that ended the session, or None while it lives."""
        return self._failure or self._transport.failure

    async def open(self) -> SessionFailure | None:
        """Find the server's revision, and for a legacy server make the handshake.

        A failure here leaves the session dead and closed.
        """
        assert self._revision is None, "a session is opened once"
        found = await self._find_revision()
        if isinstance(found, SessionFailure):
            await self._end(found)
            return found
        self._revision = found
        _log.info("The MCP server %s speaks %s.", self._name, found)
        return None

    async def list_tools(
        self, timeout_s: float
    ) -> list[dict[str, Any]] | SessionFailure:
        """Give every tool the server lists, as it sent them, within `timeout_s`.

        An empty cursor is a cursor, not the end, as the spec says.
        """
        try:
            async with asyncio.timeout(timeout_s):
                return await self._all_tools()
        except TimeoutError:
            return _timed_out()

    async def call_tool(
        self, name: str, arguments: dict[str, Any], timeout_s: float
    ) -> dict[str, Any] | SessionFailure:
        """Call a tool and give its result object, within `timeout_s` in all.

        A result asking for input that names none is asked again, at most
        three times, with its `requestState` sent back as it came. One with
        no `requestState` is not asked again. One that names input it
        wants is an `input_required` failure.
        """
        try:
            async with asyncio.timeout(timeout_s):
                got = await self._call(name, arguments)
        except TimeoutError:
            return _timed_out()
        if isinstance(got, dict) and _asks_input(got):
            return self._input_required()
        return got

    async def ask_tool(
        self, name: str, arguments: dict[str, Any], timeout_s: float
    ) -> dict[str, Any] | InputAsked | SessionFailure:
        """Call a tool as `call_tool` does, but give the input it names as `InputAsked`.

        Only a caller that can put the server's question to you uses it. A
        `requestState` that is not a text, or `inputRequests` that are not a
        map, are a bad reply.
        """
        try:
            async with asyncio.timeout(timeout_s):
                got = await self._call(name, arguments)
        except TimeoutError:
            return _timed_out()
        if isinstance(got, dict) and _asks_input(got):
            return _input_asked(got)
        return got

    async def answer_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        asked: InputAsked,
        responses: dict[str, Any],
        timeout_s: float,
    ) -> dict[str, Any] | SessionFailure:
        """Call the tool again once, with `responses` to what `asked` named.

        The request has a new id, the same name and arguments, and the
        state of `asked` sent back as it came, or none when it had none. A
        result that asks for input again is an `input_required` failure:
        the call is answered once, never twice. The caller gives each
        `InputAsked` to it at most once, with the name and arguments of the
        call that gave it, since a state is never used for another request.
        """
        params: dict[str, Any] = {
            "name": name,
            "arguments": arguments,
            "inputResponses": responses,
        }
        if asked.state is not None:
            params["requestState"] = asked.state
        try:
            async with asyncio.timeout(timeout_s):
                got = await self._send("tools/call", params)
        except TimeoutError:
            return _timed_out()
        if isinstance(got, SessionFailure) or not _asks_input(got):
            return got
        return self._input_required()

    async def close(self) -> None:
        """Close the transport. The session is dead after it."""
        await self._end(SessionFailure("server_ended", "The session was closed."))

    async def _find_revision(self) -> str | SessionFailure:
        probe = await self._probe()
        if probe == MODERN:
            return MODERN
        if isinstance(probe, SessionFailure):
            return probe
        return await self._initialize()

    async def _probe(self) -> str | SessionFailure | None:
        # The modern revision, a failure that ends the session, or None for
        # a server that is not modern.
        params = {"_meta": self._modern_meta()}
        try:
            async with asyncio.timeout(self._probe_seconds):
                got = await self._exchange("server/discover", params, MODERN)
        except TimeoutError:
            # A legacy server may never answer a method it does not know.
            return None
        if isinstance(got, dict):
            return _offered(got.get("supportedVersions"), self._name)
        if self.failure is not None or got.kind in _ENDS_OPEN:
            return got
        if got.code == _UNSUPPORTED_VERSION:
            return _offered(list(got.supported), self._name)
        if got.code in (_HEADER_MISMATCH, _MISSING_CAPABILITY):
            return SessionFailure(
                "protocol_error",
                f"The {self._name} server refused how Lamplighter asked.",
                code=got.code,
                detail=got.detail,
            )
        return None

    async def _initialize(self) -> str | SessionFailure:
        # The legacy handshake. Its revision forbids cancelling it, so a wait
        # that runs out, or a cancel, ends the session instead.
        params = {
            "protocolVersion": LEGACY,
            "capabilities": {},
            "clientInfo": {"name": "lamplighter", "version": self._client_version},
        }
        exchange = asyncio.ensure_future(self._exchange("initialize", params, None))
        try:
            done, _ = await asyncio.wait({exchange}, timeout=_INITIALIZE_SECONDS)
        except asyncio.CancelledError:
            await self._transport.close()
            await exchange
            raise
        if not done:
            await self._transport.close()
            await exchange
            return _timed_out()
        got = exchange.result()
        if isinstance(got, SessionFailure):
            return got
        offered = got.get("protocolVersion")
        if offered not in LEGACY_VERSIONS:
            return SessionFailure(
                "protocol_error",
                f"The {self._name} server offered another version of MCP"
                f" than {' or '.join(LEGACY_VERSIONS)}.",
            )
        version = cast(str, offered)
        self._transport.serve_legacy_requests(version)
        said = await self._transport.notify(
            notification("notifications/initialized", {}), version
        )
        return version if said is None else said

    async def _all_tools(self) -> list[dict[str, Any]] | SessionFailure:
        tools: list[dict[str, Any]] = []
        params: dict[str, Any] = {}
        for _ in range(_MOST_PAGES):
            page = await self._send("tools/list", params)
            if isinstance(page, SessionFailure):
                return page
            listed = page.get("tools")
            if not isinstance(listed, list) or not all(
                isinstance(tool, dict) for tool in cast(list[object], listed)
            ):
                return _bad_reply("A page of tools was not a list of tools.")
            tools.extend(cast(list[dict[str, Any]], listed))
            if len(tools) > _MOST_TOOLS:
                return _bad_reply(f"The server listed more than {_MOST_TOOLS} tools.")
            if "nextCursor" not in page:
                return tools
            cursor = page["nextCursor"]
            if not isinstance(cursor, str):
                return _bad_reply("A page's cursor was not a text.")
            params = {"cursor": cursor}
        return _bad_reply(f"The server's tools ran past {_MOST_PAGES} pages.")

    async def _call(
        self, name: str, arguments: dict[str, Any]
    ) -> dict[str, Any] | SessionFailure:
        # The result, which asks for input only when it names the input.
        params: dict[str, Any] = {"name": name, "arguments": arguments}
        for _ in range(_INPUT_RETRIES + 1):
            result = await self._send("tools/call", params)
            if isinstance(result, SessionFailure) or not _asks_input(result):
                return result
            if result.get("inputRequests"):
                return result
            state = result.get("requestState")
            if state is not None and not isinstance(state, str):
                return _bad_reply("A result's requestState was not a text.")
            # Only the state ties the next request to this one. Without it a
            # second request would be a second call, and a change may have
            # run already.
            if state is None:
                break
            # The spec: echo the state exactly.
            params = {"name": name, "arguments": arguments, "requestState": state}
        return self._input_required()

    def _input_required(self) -> SessionFailure:
        return SessionFailure(
            "input_required", f"The {self._name} server asked for input."
        )

    async def _send(
        self, method: str, params: dict[str, Any]
    ) -> dict[str, Any] | SessionFailure:
        # A request of an open session, with the modern `_meta` when it is
        # modern, and a result whose `resultType` this code knows.
        assert self._revision is not None, "the session is opened first"
        if self._revision == MODERN:
            params = {**params, "_meta": self._modern_meta()}
        got = await self._exchange(method, params, self._revision)
        if isinstance(got, SessionFailure):
            return got
        kind = got.get("resultType", "complete")
        if kind not in ("complete", "input_required"):
            return _bad_reply(
                "The server gave a result of a type this client does not know."
            )
        return got

    async def _exchange(
        self, method: str, params: dict[str, Any], revision: str | None
    ) -> dict[str, Any] | SessionFailure:
        if self.failure is not None:
            return self.failure
        reply = await self._transport.request(
            request(self._ids.next(), method, params), revision
        )
        if isinstance(reply, SessionFailure):
            return reply
        if reply.error is not None:
            return error_failure(reply.error)
        assert reply.result is not None
        return reply.result

    async def _end(self, failure: SessionFailure) -> None:
        if self._failure is None:
            self._failure = failure
        await self._transport.close()

    def _modern_meta(self) -> dict[str, Any]:
        # A server may ask only for what the capabilities offer, so a
        # session built with none is never asked for input.
        return {META_VERSION: MODERN, META_CAPABILITIES: self._capabilities}


def _asks_input(result: dict[str, Any]) -> bool:
    return result.get("resultType") == "input_required"


def _input_asked(result: dict[str, Any]) -> InputAsked | SessionFailure:
    # The spec makes `inputRequests` a map, whose keys the answer repeats.
    requests, state = result.get("inputRequests"), result.get("requestState")
    if state is not None and not isinstance(state, str):
        return _bad_reply("A result's requestState was not a text.")
    if not isinstance(requests, dict) or not all(
        isinstance(key, str) for key in cast(dict[object, object], requests)
    ):
        return _bad_reply("A result's inputRequests was not a map.")
    return InputAsked(cast(dict[str, Any], requests), state)


def _offered(versions: object, name: str) -> str | SessionFailure | None:
    # What a server's list of versions means: the modern revision when it
    # holds it, a legacy server when it holds a legacy one, and otherwise
    # a server this client cannot speak to.
    if not isinstance(versions, list):
        return None
    listed = [each for each in cast(list[object], versions) if isinstance(each, str)]
    if MODERN in listed:
        return MODERN
    if any(each in LEGACY_VERSIONS for each in listed):
        return None
    return SessionFailure(
        "protocol_error",
        f"The {name} server speaks MCP {', '.join(listed) or 'of no version'},"
        f" and Lamplighter speaks {', '.join((MODERN, *LEGACY_VERSIONS))}.",
    )


def _timed_out() -> SessionFailure:
    return SessionFailure("timed_out", "The server did not answer in time.")


def _bad_reply(message: str) -> SessionFailure:
    return SessionFailure("bad_reply", message)
