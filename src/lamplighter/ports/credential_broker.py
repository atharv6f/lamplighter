"""The sign-ins of connector servers, kept from the model and from their tools."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.secret_store import Secret

type Freshness = Literal[
    "fresh", "refreshed", "expires_soon", "needs_user", "unavailable"
]


@dataclass(frozen=True, slots=True)
class FreshnessReport:
    """Whether a server's sign-in holds until a time asked, and the line that says so.

    `fresh`: the token in hand lasts past the time. `refreshed`: a refresh
    worked just now, so the sign-in does. `expires_soon`: either of those,
    and the sign-in's known end comes within 7 days after the time.
    `needs_user`: only a new sign-in fixes it. `unavailable`: the service
    could not be reached. `until` is the sign-in's known end, if any.
    """

    state: Freshness
    until: datetime | None
    message: str


def where_to_sign_in(server: str) -> str:
    """Say where you sign in, as the end of a sentence that says you have to.

    The app comes first: someone who only has the app has no command.
    """
    return (
        "in the app, under Connections, or with"
        f" lamplighter connectors sign-in {server}"
    )


def where_to_review(server: str) -> str:
    """Say where you review a server's tools, as the end of a sentence, app first."""
    return (
        f"in the app, under Connections, or with lamplighter connectors review {server}"
    )


class CredentialBroker(Protocol):
    """Gives the token a connector server's requests carry.

    Callers can rely on this:

    - A token is only ever given for the server whose saved sign-in it
      came from, and that sign-in was made for the server's own address or
      program, as its mapping file names it now.
    - `renew` is called after the server refused `refused`. It gives a
      newer token, made by a refresh unless another caller already made
      one. At most one refresh of one server runs at a time.
    - `needs_user` means only you can fix it, by signing in again, and
      its message ends with `where_to_sign_in`. The broker never deletes
      a sign-in on its own.
    - `ensure_fresh` says yes, with `fresh`, `refreshed` or
      `expires_soon`, only when the sign-in holds until the time asked,
      or was refreshed just now.
    - The tokens a refresh gives are saved before either is used.
    - `signed_in_at` reads what is saved and sends nothing. The time moves
      only when you sign in again, never by a refresh, so a time later than
      a refusal says that you have signed in since.
    - No Failure, log line or exception holds any part of a token.
    - The broker never asks anyone anything.
    """

    async def token(self, server: str) -> Secret | Failure:
        """Give the token for the server's next request."""
        ...

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        """Give a newer token than `refused`, which the server turned down."""
        ...

    async def ensure_fresh(
        self, server: str, needed_until: datetime
    ) -> FreshnessReport:
        """Say whether the server's sign-in holds until `needed_until`."""
        ...

    async def signed_in_at(self, server: str) -> datetime | Failure:
        """Give when you made the server's saved sign-in, or `needs_user` with none."""
        ...
