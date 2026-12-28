"""What the place a connector call sends to is called, asked of its own server."""

from collections.abc import Mapping, Sequence
from typing import cast

from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp.server_send import ServerSend
from lamplighter.ports import (
    Clock,
    ConnectorRow,
    ConnectorServer,
    CredentialBroker,
    JsonObject,
    PlaceNamed,
)

# Your question waits for it, so a slow service costs you the name and no more.
_MOST_SECONDS = 5.0


class McpPlaceNames:
    """Asks the tool a row says its place is named by. Satisfies PlaceNames.

    That tool is one whose definition you approved with the row's own, and the
    model is never told of it.
    """

    def __init__(
        self,
        servers: Sequence[ConnectorServer],
        links: Mapping[str, ServerLink],
        broker: CredentialBroker,
        clock: Clock,
    ) -> None:
        """Name the places of the rows of `servers`, each reached through its link."""
        self._rows = {
            row.model_name: (server, row) for server in servers for row in server.rows
        }
        self._send = ServerSend(links, broker, clock)
        self._clock = clock

    async def name_of(self, tool: str, arguments: JsonObject) -> PlaceNamed | None:
        """Give the place, with the name its server tells, or with none."""
        server, row = self._rows.get(tool, (None, None))
        if server is None or row is None or row.named_by is None:
            return None
        [argument] = row.target
        place = arguments.get(argument)
        if not isinstance(place, str) or not place:
            return None
        return PlaceNamed(place, await self._name(server, row, {argument: place}))

    async def _name(
        self, server: ConnectorServer, row: ConnectorRow, asked: JsonObject
    ) -> str | None:
        assert row.named_by is not None, "only a row with a tool for it is named"
        deadline = self._clock.monotonic() + _MOST_SECONDS
        got = await self._send.once(server, row.named_by, asked, deadline)
        # Whatever failed, the question says only that the name is not known.
        if not isinstance(got, Mapping) or got.get("isError") is True:
            return None
        found = got.get("structuredContent")
        if not isinstance(found, dict):
            return None
        name = cast(dict[str, object], found).get("name")
        return name if isinstance(name, str) and name else None
