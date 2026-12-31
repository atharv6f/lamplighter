"""Asking Google's plain web API with an account's sign-in, and why it refused."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from lamplighter.adapters.wire_json import Unreadable, as_object, list_or_empty
from lamplighter.ports import Failure, Secret

_SOURCE = "GoogleAsking"
_SIGNED_OUT, _DENIED, _SLOWER = 401, 403, 429
_TOO_OFTEN = frozenset(
    {"rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded"}
)
_API_OFF = frozenset({"accessNotConfigured", "SERVICE_DISABLED"})
_NOT_GRANTED = frozenset({"insufficientPermissions"})

type Tokens = Callable[[str], Awaitable[Secret | Failure]]
type Renewals = Callable[[str, Secret], Awaitable[Secret | Failure]]
type WhyRefused = Literal["too_often", "api_off", "signed_out", "denied", "other"]


@dataclass
class GoogleAsking:
    """The requests of one look, signed in to one account.

    A token that Google turns down is renewed once. `app` is what the app asked is
    called, for the line that says it could not be reached.
    """

    http: httpx.AsyncClient
    account: str
    token: Secret
    renew: Renewals
    app: str
    renewed: bool = False

    async def get(self, path: str, asked: dict[str, Any]) -> httpx.Response | Failure:
        """Ask, and give the answer, whatever its status."""
        answer = await self._sent(path, asked)
        if isinstance(answer, Failure) or answer.status_code != _SIGNED_OUT:
            return answer
        if self.renewed:
            return answer
        newer = await self.renew(self.account, self.token)
        if isinstance(newer, Failure):
            return newer
        self.token, self.renewed = newer, True
        return await self._sent(path, asked)

    async def _sent(self, path: str, asked: dict[str, Any]) -> httpx.Response | Failure:
        signed = {"Authorization": f"Bearer {self.token.reveal()}"}
        try:
            return await self.http.get(path, params=asked, headers=signed)
        except httpx.HTTPError:
            # Its own words may name the request, so they are not passed on.
            return Failure(
                "unavailable", "none", f"{self.app} could not be reached.", _SOURCE
            )


def why_refused(answer: httpx.Response) -> WhyRefused:
    """Say why Google refused, from the status and its own short words."""
    status, reasons = answer.status_code, _reasons(answer)
    if status == _SLOWER or reasons & _TOO_OFTEN:
        return "too_often"
    if status == _DENIED and reasons & _API_OFF:
        return "api_off"
    if status == _SIGNED_OUT or reasons & _NOT_GRANTED:
        return "signed_out"
    return "denied" if status == _DENIED else "other"


def _reasons(answer: httpx.Response) -> set[str]:
    # Google's words are only compared, and never passed on.
    try:
        error = as_object(as_object(answer.json()).get("error"))
        errors = (*list_or_empty(error.get("errors")),)
        details = (*list_or_empty(error.get("details")),)
        return {str(as_object(each).get("reason")) for each in (*errors, *details)}
    except (Unreadable, ValueError):
        return set()
