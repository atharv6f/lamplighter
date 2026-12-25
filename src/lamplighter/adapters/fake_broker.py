"""Tokens a test gives, in order, for each server. A CredentialBroker for tests."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from lamplighter.ports import Failure, FreshnessReport, Secret, where_to_sign_in

_SOURCE = "CredentialBroker/fake"


class FakeBroker:
    """Gives each server's tokens one at a time. Satisfies CredentialBroker.

    `token` gives the server's current token. `renew` of the current one
    moves on to the next, as a refresh would, and past the last gives
    `needs_user`. `renew` of an older one gives the current, as when
    another caller renewed first. `ensure_fresh` says `fresh` while there
    is a current token. `sign_in` is a new sign-in you make, with its
    tokens and its time; those the test begins with were made at `made_at`.
    `calls` lists each call by its name and server, so
    a test can see how often each was asked.
    """

    def __init__(
        self,
        tokens: Mapping[str, Sequence[str]],
        made_at: datetime = datetime(2026, 1, 1, tzinfo=UTC),
    ) -> None:
        """Hold each server's tokens, oldest first."""
        self._tokens: dict[str, tuple[Secret, ...]] = {}
        self._current: dict[str, int] = {}
        self._made_at: dict[str, datetime] = {}
        for server, values in tokens.items():
            self.sign_in(server, values, made_at)
        self.calls: list[tuple[str, str]] = []

    def sign_in(self, server: str, values: Sequence[str], at: datetime) -> None:
        """Take a new sign-in to the server, made at `at`, in place of the last."""
        # One Secret for each token, so `renew` knows a token by which one
        # it is, never by revealing it.
        self._tokens[server] = tuple(
            Secret(f"connector_{server}", value) for value in values
        )
        self._current[server] = 0
        self._made_at[server] = at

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

    async def signed_in_at(self, server: str) -> datetime | Failure:
        """Give when the server's last sign-in was made, spent or not."""
        self.calls.append(("signed_in_at", server))
        made_at = self._made_at.get(server)
        return _needs_you(server) if made_at is None else made_at

    def _now(self, server: str) -> Secret | Failure:
        values = self._tokens.get(server, ())
        place = self._current.get(server, 0)
        if place >= len(values):
            return _needs_you(server)
        return values[place]


def _needs_you(server: str) -> Failure:
    return Failure(
        "needs_user",
        "none",
        f"{server} needs you to sign in again {where_to_sign_in(server)}.",
        _SOURCE,
    )
