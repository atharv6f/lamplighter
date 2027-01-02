"""One connector server's session, opened when needed and held to the approved tools."""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from lamplighter.adapters.mcp_http import HttpTransport
from lamplighter.adapters.mcp_session import McpSession, Transport
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import (
    Clock,
    ConfirmRule,
    Failure,
    Secret,
    definition_hash,
    where_to_review,
)

# How long the live tools are trusted to match the approved ones before a
# call checks them again. A server can change its tools while it runs, and
# a new process or connection is checked at once.
CHECK_EVERY_SECONDS = 6 * 60 * 60

# A Failure from it refuses the start itself, as when a local program is not
# the one you reviewed.
type OpenTransport = Callable[
    [Secret | None], Awaitable[Transport | SessionFailure | Failure]
]
type OnHeldBack = Callable[[str, str], None]


@dataclass(frozen=True, slots=True)
class LiveTools:
    """The tools a server lists now, as it sent them, and the revision it speaks."""

    revision: str
    tools: list[dict[str, Any]]


class ServerLink:
    """The session of one server, which only `ready` and `close` replace.

    `ready` gives an open session whose live tools still have the hashes
    you approved, or why there is none. Callers that wait on it together
    share one new session, never two: a lock covers the whole opening. A
    server whose tools changed is held back for the rest of the process,
    and `on_held_back` hears of it once.

    Every session it opens, a listing's included, offers to answer a form
    when the server's file says how your yes answers one, and offers
    nothing otherwise, so a review lists the tools a run would see.
    """

    def __init__(
        self,
        server: str,
        hashes: Mapping[str, str],
        open_transport: OpenTransport,
        clock: Clock,
        on_held_back: OnHeldBack,
        client_version: str,
        confirm: ConfirmRule | None,
    ) -> None:
        """Link `server`, whose approved tools have these definition hashes.

        `confirm` is the rule of the server's file for answering its
        question, or None when it has none.
        """
        self._server = server
        self._hashes = dict(hashes)
        self._open_transport = open_transport
        self._clock = clock
        self._on_held_back = on_held_back
        self._client_version = client_version
        self._capabilities = _capabilities(confirm)
        self._opening = asyncio.Lock()
        self._session: McpSession | None = None
        self._transport: Transport | None = None
        self._checked_at: float | None = None
        self._held_back: str | None = None

    async def ready(
        self, token: Secret | None, timeout_s: float
    ) -> McpSession | SessionFailure | Failure:
        """Give an open session whose live tools match the approved ones.

        A Failure means no session may be opened: the server is held back,
        or its start was refused. A SessionFailure is the session's own,
        from opening it or listing its tools. Neither of the last two holds
        anything back, so the next call tries again.
        """
        async with self._opening:
            if self._held_back is not None:
                return self._refusal(self._held_back)
            session = await self._open_session(token)
            if isinstance(session, SessionFailure | Failure):
                return session
            if self._needs_check():
                checked = await self._check_live(session, timeout_s)
                if checked is not None:
                    return checked
            return session

    async def list_live(
        self, token: Secret | None, timeout_s: float
    ) -> "LiveTools | SessionFailure | Failure":
        """List the live tools on a session of its own, closed after.

        It compares nothing and holds nothing back: a review must see tools
        that differ from the ones approved before.
        """
        async with self._opening:
            transport = await self._open_transport(token)
            if isinstance(transport, SessionFailure | Failure):
                return transport
            session = self._new_session(transport)
            try:
                opened = await _opened(session)
                if opened is not None:
                    return opened
                tools = await session.list_tools(timeout_s)
                if isinstance(tools, SessionFailure):
                    return tools
                assert session.revision is not None, "an open session has one"
                return LiveTools(session.revision, tools)
            finally:
                await session.close()

    async def close(self) -> None:
        """Close the session, if there is one. A later call opens a new one."""
        async with self._opening:
            if self._session is not None:
                await self._session.close()
            self._session = None
            self._transport = None

    def kill_now(self) -> None:
        """Kill the local program of the session, if there is one, waiting for nothing.

        It is for a process that leaves at once, as on a second Ctrl-C, when
        `close` would wait. A remote server has nothing to kill: its
        connection ends with the process.
        """
        if isinstance(self._transport, StdioTransport):
            self._transport.kill_now()

    async def _open_session(
        self, token: Secret | None
    ) -> McpSession | SessionFailure | Failure:
        if self._session is not None and not self._session.ended:
            if isinstance(self._transport, HttpTransport):
                # A renewed token goes on the connection that is already open.
                self._transport.use_token(token)
            return self._session
        if self._session is not None:
            await self._session.close()
            self._session, self._transport = None, None
        transport = await self._open_transport(token)
        if isinstance(transport, SessionFailure | Failure):
            return transport
        # Held from the start, so a process that leaves while the session
        # is still opening kills the program too.
        self._transport = transport
        session = self._new_session(transport)
        opened = await _opened(session)
        if opened is not None:
            self._transport = None
            return opened
        self._session = session
        self._checked_at = None
        return session

    def _new_session(self, transport: Transport) -> McpSession:
        return McpSession(
            transport,
            self._server,
            self._client_version,
            capabilities=self._capabilities,
        )

    def _needs_check(self) -> bool:
        if self._checked_at is None:
            return True
        return self._clock.monotonic() - self._checked_at >= CHECK_EVERY_SECONDS

    async def _check_live(
        self, session: McpSession, timeout_s: float
    ) -> SessionFailure | Failure | None:
        live = await session.list_tools(timeout_s)
        if isinstance(live, SessionFailure):
            return live
        found = _hashes_of(live, self._hashes)
        if found == self._hashes:
            self._checked_at = self._clock.monotonic()
            return None
        self._held_back = (
            f"{self._server} changed its tools since you approved them, so it is"
            f" held back until you review it {where_to_review(self._server)}"
        )
        # Held back stays held back for the process, so this is said once.
        self._on_held_back(self._server, self._held_back)
        return self._refusal(self._held_back)

    def _refusal(self, reason: str) -> Failure:
        return Failure("denied", "none", f"{reason}.", "ToolProvider/mcp")


def _capabilities(confirm: ConfirmRule | None) -> dict[str, Any]:
    # A form is the only input this client can give a server, and only
    # through your yes, so only a server whose file says how a yes answers
    # its form is told the client can answer one.
    if confirm is None:
        return {}
    return {"elicitation": {"form": {}}}


async def _opened(session: McpSession) -> SessionFailure | None:
    """Open `session`, and close it when the opening is cancelled.

    Nothing holds a session that is still opening, so a cancel there would
    leave a local server's program running, its token in its environment.
    """
    try:
        return await session.open()
    except asyncio.CancelledError:
        await asyncio.shield(session.close())
        raise


def _hashes_of(
    live: list[dict[str, Any]], approved: Mapping[str, str]
) -> dict[str, str]:
    # Only the tools a row or an undo uses are compared, so a server that
    # adds a tool you never mapped is not held back for it. A tool listed
    # twice matches no hash, since a call could reach either definition.
    # A name that is not a text matches no approved name, and a list or a
    # table could not be counted at all.
    named = [tool for tool in live if isinstance(tool.get("name"), str)]
    names = Counter(tool["name"] for tool in named)
    by_name = {tool["name"]: tool for tool in named}
    found: dict[str, str] = {}
    for name in approved:
        if names[name] == 1:
            found[name] = definition_hash(by_name[name])
        elif names[name] > 1:
            found[name] = "listed more than once"
    return found
