"""The rows of your mapping files as tools the model may call. A ToolProvider."""

from collections.abc import Mapping, Sequence

from lamplighter.adapters.mcp.call_answer import (
    SOURCE,
    answer,
    cannot_answer,
    sign_in_missing,
    unsent,
)
from lamplighter.adapters.mcp.result_images import kept_images
from lamplighter.adapters.mcp.server_form import question_of, yes_to
from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp.server_send import (
    Attempt,
    Sent,
    ServerSend,
    Unsent,
)
from lamplighter.adapters.mcp_session import InputAsked
from lamplighter.ports import (
    Clock,
    ConnectorRow,
    ConnectorServer,
    CredentialBroker,
    Failure,
    JsonObject,
    KeepImage,
    Plan,
    Secret,
    ServerQuestion,
    ToolEntry,
    ToolResult,
    ToolSpec,
    question_hash,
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

    A server whose file says how your yes answers it may ask you to
    confirm a call first. The call then gives its question, and runs
    nothing. A later call given that question's hash answers the
    question the server asks then with your yes, once, if it has the same
    hash; if not, it gives the new question.
    """

    def __init__(
        self,
        servers: Sequence[ConnectorServer],
        links: Mapping[str, ServerLink],
        broker: CredentialBroker,
        keep_image: KeepImage,
        clock: Clock,
    ) -> None:
        """Offer the rows of `servers`, each reached through its link.

        `keep_image` prepares an image a server gives and keeps its file.
        """
        self._keep_image = keep_image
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
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read on its server."""
        row = self._rows.get(name)
        if row is None:
            return _unlisted(name)
        return await self._send(row, arguments, confirmed)

    async def plan(self, name: str, arguments: JsonObject) -> Plan:
        """Say what the change touches. Its undo is known only from its result."""
        return Plan(self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Make the change on its server, once."""
        del plan
        row = self._rows.get(name)
        if row is None:
            return _unlisted(name)
        return await self._send(row, arguments, confirmed)

    async def check(self, probe: JsonObject) -> None:
        """Give None: these tools make no probes."""
        del probe

    async def _send(
        self, row: ConnectorRow, arguments: JsonObject, confirmed: str | None
    ) -> ToolResult | ServerQuestion | Failure:
        server = self._servers[row.model_name.split("__", 1)[0]]
        # The model's schema has none of the fixed names, so nothing is
        # overwritten here after the core's check.
        sent: JsonObject = {**arguments, **row.fixed}
        token = await self._sender.first_token(server)
        if isinstance(token, Failure):
            return token
        deadline = self._sender.deadline(server)
        got, token = await self._first_send(server, row, sent, token, deadline)
        if not isinstance(got, InputAsked):
            return await self._final(server, row, sent, got)
        assert server.confirm is not None, "only a server that may ask is let ask"
        read = question_of(server.name, server.confirm, got)
        if read is None:
            # The server asked before running anything, so even a change
            # did not happen.
            return cannot_answer(server.name)
        key, question = read
        if confirmed != question_hash(question):
            return question
        # Sent once: a broken connection after it is a failure like any
        # sent call's, since the server may have run it.
        responses = yes_to(key, server.confirm)
        answered = await self._sender.answer(
            server, row.server_tool, sent, got, responses, token, deadline
        )
        return await self._final(server, row, sent, answered)

    async def _final(
        self, server: ConnectorServer, row: ConnectorRow, sent: JsonObject, got: Attempt
    ) -> ToolResult | Failure:
        if isinstance(got, Failure):
            return got
        if isinstance(got, Unsent):
            return unsent(server.name, got.failure)
        if isinstance(got, Sent):
            return answer(row, server.name, sent, got.failure, {})
        images = await kept_images(got, self._keep_image)
        return answer(row, server.name, sent, got, images)

    async def _first_send(
        self,
        server: ConnectorServer,
        row: ConnectorRow,
        sent: JsonObject,
        token: Secret | None,
        deadline: float,
    ) -> tuple[Attempt | InputAsked, Secret | None]:
        # The call's first answer, after one renewed token and, for a read,
        # one new connection, with the token it was last sent with.
        renewed = retried = False
        while True:
            got = await self._try(server, row.server_tool, sent, token, deadline)
            if isinstance(got, Unsent | Sent) and got.failure.kind == "sign_in_needed":
                if token is None:
                    return sign_in_missing(server.name), token
                if renewed:
                    return got, token
                renewed = True
                fresh = await self._sender.renewed(server, token)
                if isinstance(fresh, Failure):
                    return fresh, None
                token = fresh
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
            return got, token

    async def _try(
        self,
        server: ConnectorServer,
        tool: str,
        sent: JsonObject,
        token: Secret | None,
        deadline: float,
    ) -> Attempt | InputAsked:
        # Only a server whose file says how your yes answers it may ask:
        # it alone was told this client can answer a form.
        if server.confirm is None:
            return await self._sender.attempt(server, tool, sent, token, deadline)
        return await self._sender.ask(server, tool, sent, token, deadline)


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
        # A session tells its answers apart by the id of each request, so
        # several reads can wait on one server together.
        beside_others=row.action_class == "read",
        sends=row.sends,
        sheet_into=row.sheet_into,
    )


def _name(row: ConnectorRow) -> str:
    return row.model_name
