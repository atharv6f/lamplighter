"""The sign-ins of connector servers, kept from the model and from their tools."""

from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.secret_store import Secret


class CredentialBroker(Protocol):
    """Gives the token a connector server's requests carry.

    Callers can rely on this:

    - A token is only ever given for the server whose saved sign-in it
      came from, and that sign-in was made for the server's own address or
      program, as its mapping file names it now.
    - `renew` is called after the server refused `refused`. It gives a
      newer token, made by a refresh unless another caller already made
      one. At most one refresh of one server runs at a time.
    - `needs_user` means only you can fix it, by signing in again with
      `lamplighter connectors sign-in <server>`. The broker never deletes
      a sign-in on its own.
    - No Failure, log line or exception holds any part of a token.
    - The broker never asks anyone anything.
    """

    async def token(self, server: str) -> Secret | Failure:
        """Give the token for the server's next request."""
        ...

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        """Give a newer token than `refused`, which the server turned down."""
        ...
