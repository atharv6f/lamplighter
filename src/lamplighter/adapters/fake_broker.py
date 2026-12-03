"""Tokens a test gives, in order, for each server. A CredentialBroker for tests."""

from collections.abc import Mapping, Sequence
from datetime import datetime

from lamplighter.ports import Failure, FreshnessReport, Secret

_SOURCE = "CredentialBroker/fake"


class FakeBroker:
    """Gives each server's tokens one at a time. Satisfies CredentialBroker.

    `token` gives the server's current token. `renew` of the current one
    moves on to the next, as a refresh would, and past the last gives
    `needs_user`. `renew` of an older one gives the current, as when
    another caller renewed first. `ensure_fresh` says `fresh` while there
    is a current token. `calls` lists each call by its name and server, so
    a test can see how often each was asked.
    """

    def __init__(self, tokens: Mapping[str, Sequence[str]]) -> None:
        """Hold each server's tokens, oldest first."""
        # One Secret for each token, so `renew` knows a token by which one
        # it is, never by revealing it.
        self._tokens = {
            server: tuple(Secret(f"connector_{server}", value) for value in values)
            for server, values in tokens.items()
        }
        self._current = dict.fromkeys(self._tokens, 0)
        self.calls: list[tuple[str, str]] = []

    async def token(self, server: str) -> Secret | Failure:
        """Give the server's current token, or `needs_user` when it has none."""
        self.calls.append(("token", server))
        return self._now(server)

    async def renew(self, server: str, refused: Secret) -> Secret | Failure:
        """Move past `refused` when it is the current token, then give the current."""
        self.calls.append(("renew", server))
        current = self._now(server)
        if current is refused:
            self._current[server] += 1
            return self._now(server)
        return current

    async def ensure_fresh(
        self, server: str, needed_until: datetime
    ) -> FreshnessReport:
        """Say `fresh` while the server has a current token, else `needs_user`."""
        self.calls.append(("ensure_fresh", server))
        current = self._now(server)
        if isinstance(current, Failure):
            return FreshnessReport("needs_user", None, current.message)
        return FreshnessReport("fresh", None, f"{server} is signed in.")

    def _now(self, server: str) -> Secret | Failure:
        values = self._tokens.get(server, ())
        place = self._current.get(server, 0)
        if place >= len(values):
            return Failure(
                "needs_user",
                "none",
                f"{server} needs you to sign in again: lamplighter connectors"
                f" sign-in {server}.",
                _SOURCE,
            )
        return values[place]
