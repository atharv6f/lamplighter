"""What a set of tools must do to be listed beside those of a connected server."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from lamplighter.adapters.mcp_wire import SessionFailure


@dataclass(frozen=True, slots=True)
class ServerCall:
    """A call of one of the server's own tools, made in the place of one of these."""

    name: str
    arguments: dict[str, Any]


class ExtraTools(Protocol):
    """Tools that are listed beside a server's own, and that the server never sees.

    `call` is given the server's own web client, which carries its sign-in. It
    may also answer with a call for the server itself, whose result is then the
    result.
    """

    def listed(self) -> list[dict[str, Any]]:
        """Give each tool as a server would list it."""
        ...

    async def call(
        self, http: httpx.AsyncClient, name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any] | SessionFailure | ServerCall:
        """Run one of them once, and give its result or why there is none."""
        ...
