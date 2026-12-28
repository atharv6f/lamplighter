"""What a set of tools must do to be listed beside those of a connected server."""

from collections.abc import Mapping
from typing import Any, Protocol

import httpx

from lamplighter.adapters.mcp_wire import SessionFailure


class ExtraTools(Protocol):
    """Tools that are listed beside a server's own, and that the server never sees.

    `call` is given the server's own web client, which carries its sign-in.
    """

    def listed(self) -> list[dict[str, Any]]:
        """Give each tool as a server would list it."""
        ...

    async def call(
        self, http: httpx.AsyncClient, name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any] | SessionFailure:
        """Run one of them once, and give its result or why there is none."""
        ...
