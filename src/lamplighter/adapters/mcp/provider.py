"""The rows of your mapping files as tools the model may call. A ToolProvider."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from lamplighter.adapters.mcp.call_answer import SOURCE, answer, unsent
from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import (
    Clock,
    ConnectorRow,
    ConnectorServer,
    CredentialBroker,
    Failure,
    JsonObject,
    Plan,
    Secret,
    ToolEntry,
    ToolResult,
    ToolSpec,
    saved_json,
)


class McpToolProvider:
    """Each row of every server that passed its checks. Satisfies ToolProvider.

    A call adds the row's fixed values to the model's arguments and sends
    them to the row's server tool. A read is sent once more on a new
    session when the connection broke. A change is never sent twice. A
    server that refuses its token is given a renewed one, once. A server
    held back after start keeps its entries, and its calls are denied, so
    the entries stay the same for the whole process.
    """

    def __init__(
        self,
        servers: Sequence[ConnectorServer],
        links: Mapping[str, ServerLink],
        broker: CredentialBroker,
        clock: Clock,
    ) -> None:
        """Offer the rows of `servers`, each reached through its link."""
        self._servers = {server.name: server for server in servers}
        self._links = links
        self._broker = broker
        self._clock = clock
        self._rows = {row.model_name: row for s in servers for row in s.rows}
        self._entries = tuple(
            _entry(row) for row in sorted(self._rows.values(), key=_name)
        )

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give one entry for each row, sorted by its model name."""
        return self._entries

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the model name, then each target argument's value, joined by `/`."""
        row = self._rows[name]
        values = [
            value if isinstance(value, str) else saved_json(value)
            for value in (arguments[key] for key in row.target if key in arguments)
        ]
        return "/".join((name, *values))

    async def call(self, name: str, arguments: JsonObject) -> ToolResult | Failure:
        """Run the read on its server."""
        row = self._rows.get(name)
        if row is None:
            return _unlisted(name)
        return await self._send(row, arguments)

    async def plan(self, name: str, arguments: JsonObject) -> Plan:
        """Say what the change touches. Its undo is known only from its result."""
        return Plan(self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan
    ) -> ToolResult | Failure:
        """Make the change on its server, once."""
        del plan
        row = self._rows.get(name)
        if row is None:
            return _unlisted(name)
        return await self._send(row, arguments)

    async def check(self, probe: JsonObject) -> None:
        """Give None: these tools make no probes."""
        del probe

    async def _send(
        self, row: ConnectorRow, arguments: JsonObject
    ) -> ToolResult | Failure:
        server = self._servers[row.model_name.split("__", 1)[0]]
        # The model's schema has none of the fixed names, so nothing is
        # overwritten here after the core's check.
        sent: JsonObject = {**arguments, **row.fixed}
        token = await self._first_token(server)
        if isinstance(token, Failure):
            return token
        deadline = self._clock.monotonic() + server.timeout_seconds
        renewed = retried = False
        while True:
            got = await self._attempt(server, row, sent, token, deadline)
            if (
                isinstance(got, _Unsent | _Sent)
                and got.failure.kind == "sign_in_needed"
            ):
                if token is None:
                    return Failure(
                        "denied",
                        "none",
                        f"{server.name} asks for a sign-in, and its mapping file"
                        " has none.",
                        SOURCE,
                    )
                if renewed:
                    return _final(server, row, sent, got)
                renewed = True
                token = await self._broker.renew(server.name, token)
                if isinstance(token, Failure):
                    return token
                continue
            if (
                isinstance(got, _Sent)
                and got.failure.kind == "server_ended"
                and row.action_class == "read"
                and not retried
            ):
                # The 2026-07-28 spec asks a client to send a request again
                # when its stream broke. Only a read may be.
                retried = True
                continue
            return _final(server, row, sent, got)

    async def _first_token(self, server: ConnectorServer) -> Secret | Failure | None:
        if server.sign_in.kind == "none":
            return None
        return await self._broker.token(server.name)

    async def _attempt(
        self,
        server: ConnectorServer,
        row: ConnectorRow,
        sent: JsonObject,
        token: Secret | None,
        deadline: float,
    ) -> "Failure | _Unsent | _Sent | Mapping[str, Any]":
        link = self._links[server.name]
        # Waiting for another caller's opening, starting a program and
        # finding its revision all count against the server's time.
        try:
            async with asyncio.timeout(self._left(deadline)):
                session = await link.ready(token, self._left(deadline))
        except TimeoutError:
            not_ready = SessionFailure("timed_out", "The server was not ready in time.")
            return _Unsent(not_ready)
        if isinstance(session, Failure):
            return session
        if isinstance(session, SessionFailure):
            return _Unsent(session)
        left = self._left(deadline)
        if left <= 0:
            # Opening the session used all of the server's time, so the
            # call is not sent at all.
            ran_out = SessionFailure("timed_out", "No time was left for the call.")
            return _Unsent(ran_out)
        got = await session.call_tool(row.server_tool, dict(sent), left)
        return _Sent(got) if isinstance(got, SessionFailure) else got

    def _left(self, deadline: float) -> float:
        return max(deadline - self._clock.monotonic(), 0.0)


@dataclass(frozen=True, slots=True)
class _Unsent:
    """A session failure before the call was sent: nothing reached the server."""

    failure: SessionFailure


@dataclass(frozen=True, slots=True)
class _Sent:
    """A session failure after the call was sent: the server may have run it."""

    failure: SessionFailure


def _final(
    server: ConnectorServer,
    row: ConnectorRow,
    sent: JsonObject,
    got: "Failure | _Unsent | _Sent | Mapping[str, Any]",
) -> ToolResult | Failure:
    if isinstance(got, Failure):
        return got
    if isinstance(got, _Unsent):
        return unsent(server.name, got.failure)
    if isinstance(got, _Sent):
        return answer(row, server.name, sent, got.failure)
    return answer(row, server.name, sent, got)


def _unlisted(name: str) -> Failure:
    return Failure("invalid_input", "none", f"{name} is not a connector tool.", SOURCE)


def _entry(row: ConnectorRow) -> ToolEntry:
    # Every connector tool reads or writes something outside this Mac, and
    # its text was written outside it.
    return ToolEntry(
        spec=ToolSpec(row.model_name, row.description, row.arguments_schema),
        action_class=row.action_class,
        output_cap=row.output_cap,
        taints=True,
        outward=True,
        outside=True,
        seen_by_others=row.seen_by_others,
    )


def _name(row: ConnectorRow) -> str:
    return row.model_name
