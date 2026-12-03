"""The undo call that makes up for a connector change, over the provider's links."""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from lamplighter.adapters.mcp.call_answer import (
    SOURCE,
    compensation,
    sign_in_missing,
    unsent,
)
from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp.server_send import Attempt, Sent, ServerSend, Unsent
from lamplighter.ports import (
    Clock,
    Compensated,
    ConnectorServer,
    CredentialBroker,
    Failure,
    JsonObject,
)

_SOURCE = "Compensator/mcp"


class McpCompensator:
    """Sends one recipe's call to its server, at most once. Satisfies Compensator.

    The call goes as a change does: no second send when the connection
    breaks, and one renewed token when the server refuses the first. The
    recipe's tool must be one whose definition you approved for that
    server, as a row's tool or an undo's.
    """

    def __init__(
        self,
        servers: Sequence[ConnectorServer],
        links: Mapping[str, ServerLink],
        broker: CredentialBroker,
        clock: Clock,
    ) -> None:
        """Make up for changes on `servers`, each reached through its link."""
        self._servers = {server.name: server for server in servers}
        self._send = ServerSend(links, broker, clock)

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Send the recipe's tool with its arguments as they are, once."""
        server_name, tool, arguments = _parts(recipe)
        server = self._servers.get(server_name)
        if server is None or tool not in server.hashes:
            return Failure(
                "denied",
                "none",
                f"The undo needs {server_name} {tool}, which is no longer approved.",
                _SOURCE,
            )
        got = await self._answer(server, tool, arguments)
        # The parts shared with the provider name it as their source, and
        # here the failure is the undo's. A broker's failure keeps its own.
        if isinstance(got, Failure) and got.source == SOURCE:
            return replace(got, source=_SOURCE)
        return got

    async def _answer(
        self, server: ConnectorServer, tool: str, arguments: JsonObject
    ) -> Compensated | Failure:
        got = await self._sent(server, tool, arguments)
        if isinstance(got, Failure):
            return got
        if isinstance(got, Unsent):
            return unsent(server.name, got.failure)
        return compensation(server.name, got.failure if isinstance(got, Sent) else got)

    async def _sent(
        self, server: ConnectorServer, tool: str, arguments: JsonObject
    ) -> Attempt:
        """Send the call, and once more with a renewed token if the first was refused.

        A refused token ran nothing, so the second send is the only one
        that reaches the tool.
        """
        send = self._send
        token = await send.first_token(server)
        if isinstance(token, Failure):
            return token
        deadline = send.deadline(server)
        got = await send.attempt(server, tool, arguments, token, deadline)
        refused = (
            isinstance(got, Unsent | Sent) and got.failure.kind == "sign_in_needed"
        )
        if not refused:
            return got
        if token is None:
            return sign_in_missing(server.name)
        token = await send.renewed(server, token)
        if isinstance(token, Failure):
            return token
        return await send.attempt(server, tool, arguments, token, deadline)


def _parts(recipe: JsonObject) -> tuple[str, str, JsonObject]:
    """Give the recipe's server, tool and arguments, or raise for a malformed one.

    Recipes come from this package's own results, by way of the ledger, so
    any other shape is a bug, as the port says.
    """
    server, tool = recipe.get("server"), recipe.get("tool")
    arguments = recipe.get("arguments")
    if (
        recipe.get("kind") != "compensate"
        or not isinstance(server, str)
        or not isinstance(tool, str)
        or not isinstance(arguments, dict)
    ):
        raise ValueError("not a compensate recipe")
    return server, tool, arguments
