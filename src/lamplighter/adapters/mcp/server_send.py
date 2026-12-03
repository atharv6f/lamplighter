"""One call on its way to a server: the session made ready in time, then sent once."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from lamplighter.adapters.mcp.server_link import ServerLink
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import (
    Clock,
    ConnectorServer,
    CredentialBroker,
    Failure,
    JsonObject,
    Secret,
)


@dataclass(frozen=True, slots=True)
class Unsent:
    """A session failure before the call was sent: nothing reached the server."""

    failure: SessionFailure


@dataclass(frozen=True, slots=True)
class Sent:
    """A session failure after the call was sent: the server may have run it."""

    failure: SessionFailure


# What one try gives: the link's refusal, a session failure on one side of
# the send, or the result object.
type Attempt = Failure | Unsent | Sent | Mapping[str, Any]


class ServerSend:
    """Sends calls through each server's link, with its token, within its time.

    The provider and the compensator share the links, so the two never
    start two processes of one server.
    """

    def __init__(
        self, links: Mapping[str, ServerLink], broker: CredentialBroker, clock: Clock
    ) -> None:
        """Send through `links`, by server name, with the broker's tokens."""
        self._links = links
        self._broker = broker
        self._clock = clock

    def deadline(self, server: ConnectorServer) -> float:
        """Give the monotonic time by which a call that starts now must end."""
        return self._clock.monotonic() + server.timeout_seconds

    async def first_token(self, server: ConnectorServer) -> Secret | Failure | None:
        """Give the token of the server's first try, or None when it has no sign-in."""
        if server.sign_in.kind == "none":
            return None
        return await self._broker.token(server.name)

    async def renewed(
        self, server: ConnectorServer, refused: Secret
    ) -> Secret | Failure:
        """Give a newer token than the one the server refused."""
        return await self._broker.renew(server.name, refused)

    async def attempt(
        self,
        server: ConnectorServer,
        tool: str,
        sent: JsonObject,
        token: Secret | None,
        deadline: float,
    ) -> Attempt:
        """Make the server's session ready, then send the call once, by `deadline`."""
        link = self._links[server.name]
        # Waiting for another caller's opening, starting a program and
        # finding its revision all count against the server's time.
        try:
            async with asyncio.timeout(self._left(deadline)):
                session = await link.ready(token, self._left(deadline))
        except TimeoutError:
            not_ready = SessionFailure("timed_out", "The server was not ready in time.")
            return Unsent(not_ready)
        if isinstance(session, Failure):
            return session
        if isinstance(session, SessionFailure):
            return Unsent(session)
        left = self._left(deadline)
        if left <= 0:
            # Opening the session used all of the server's time, so the
            # call is not sent at all.
            ran_out = SessionFailure("timed_out", "No time was left for the call.")
            return Unsent(ran_out)
        got = await session.call_tool(tool, dict(sent), left)
        return Sent(got) if isinstance(got, SessionFailure) else got

    def _left(self, deadline: float) -> float:
        return max(deadline - self._clock.monotonic(), 0.0)
