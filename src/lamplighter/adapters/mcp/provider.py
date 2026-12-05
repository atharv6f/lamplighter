"""The rows of your mapping files as tools the model may call. A ToolProvider."""

from collections.abc import Mapping, Sequence

from lamplighter.adapters.mcp.call_answer import (
    SOURCE,
    answer,
    sign_in_missing,
    unsent,
)
from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp.server_send import Attempt, Sent, ServerSend, Unsent
from lamplighter.ports import (
    Clock,
    ConnectorRow,
    ConnectorServer,
    CredentialBroker,
    Failure,
    JsonObject,
    Plan,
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
        self._sender = ServerSend(links, broker, clock)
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

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run the read on its server."""
        row = self._rows.get(name)
        if row is None:
            return _unlisted(name)
        return await self._send(row, arguments)

    async def plan(self, name: str, arguments: JsonObject) -> Plan:
        """Say what the change touches. Its undo is known only from its result."""
        return Plan(self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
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
        send = self._sender
        # The model's schema has none of the fixed names, so nothing is
        # overwritten here after the core's check.
        sent: JsonObject = {**arguments, **row.fixed}
        token = await send.first_token(server)
        if isinstance(token, Failure):
            return token
        deadline = send.deadline(server)
        renewed = retried = False
        while True:
            got = await send.attempt(server, row.server_tool, sent, token, deadline)
            if isinstance(got, Unsent | Sent) and got.failure.kind == "sign_in_needed":
                if token is None:
                    return sign_in_missing(server.name)
                if renewed:
                    return _final(server, row, sent, got)
                renewed = True
                token = await send.renewed(server, token)
                if isinstance(token, Failure):
                    return token
                continue
            if (
                isinstance(got, Sent)
                and got.failure.kind == "server_ended"
                and row.action_class == "read"
                and not retried
            ):
                # The 2026-07-28 spec asks a client to send a request again
                # when its stream broke. Only a read may be.
                retried = True
                continue
            return _final(server, row, sent, got)


def _final(
    server: ConnectorServer, row: ConnectorRow, sent: JsonObject, got: Attempt
) -> ToolResult | Failure:
    if isinstance(got, Failure):
        return got
    if isinstance(got, Unsent):
        return unsent(server.name, got.failure)
    if isinstance(got, Sent):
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
