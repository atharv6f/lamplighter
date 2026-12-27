"""Asks GitHub whose token you typed, and when it ends, so you never type the day."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import cast

import httpx

from lamplighter.ports import Failure, Secret, SignedInAs

_SOURCE = "GitHubAccount"
# Every kind of token may ask this, whatever it was allowed.
_URL = "https://api.github.com/user"
_ENDS = "GitHub-Authentication-Token-Expiration"
_SECONDS = 10.0
_HEADERS = {
    # GitHub refuses a request that names no client.
    "User-Agent": "lamplighter",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}
# GitHub gives the zone as a name or as its distance from UTC.
_FORMATS = ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%d %H:%M:%S UTC")


@dataclass(frozen=True, slots=True)
class TokenOwner:
    """Whose token it is, and the day in UTC it ends, None when it has no end."""

    who: SignedInAs
    ends: date | None


async def github_token_owner(
    token: Secret, transport: httpx.AsyncBaseTransport | None = None
) -> TokenOwner | Failure:
    """Give whose token it is, or why GitHub did not say.

    A test gives its own `transport`. No proxy and no redirect ever sees
    the token.
    """
    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=_SECONDS,
        headers={**_HEADERS, "Authorization": f"Bearer {token.reveal()}"},
        transport=transport,
    ) as http:
        try:
            answer = await http.get(_URL)
        except httpx.HTTPError:
            return _failed("GitHub could not be reached.")
    if answer.status_code != 200:
        return _failed(f"GitHub answered {answer.status_code}.")
    who = _who(answer)
    if who is None:
        return _failed("GitHub did not say whose token it is.")
    return TokenOwner(who, _day(answer.headers.get(_ENDS, "")))


def _who(answer: httpx.Response) -> SignedInAs | None:
    try:
        body = answer.json()
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    fields = cast(Mapping[str, object], body)
    # A login can be given up and taken by someone else. The number cannot.
    number, login = fields.get("id"), fields.get("login")
    if type(number) is not int or not isinstance(login, str) or not login:
        return None
    return SignedInAs(str(number), login, company=False)


def _day(text: str) -> date | None:
    for layout in _FORMATS:
        try:
            ends = datetime.strptime(text, layout)
        except ValueError:
            continue
        return (
            (ends if ends.tzinfo else ends.replace(tzinfo=UTC)).astimezone(UTC).date()
        )
    return None


def _failed(message: str) -> Failure:
    return Failure("unavailable", "none", message, _SOURCE)
