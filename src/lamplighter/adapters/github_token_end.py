"""Asks GitHub when a token made there ends, so you never have to type the day."""

from datetime import UTC, date, datetime

import httpx

from lamplighter.ports import Secret

# Any call signed in with the token is answered with its end. This one is
# allowed for every kind of token, and asks for as little as it can.
_URL = "https://api.github.com/user/repos"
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


async def github_token_end(
    token: Secret, transport: httpx.AsyncBaseTransport | None = None
) -> date | None:
    """Give the day in UTC the token ends, or None when GitHub gives none.

    A token may have no end, and then GitHub's answer names none. A call that
    fails gives None too: the day only lets the app warn you ahead of it, so
    not knowing it is no reason to refuse a sign-in that works. A test gives
    its own `transport`. No proxy and no redirect ever sees the token.
    """
    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=_SECONDS,
        headers={**_HEADERS, "Authorization": f"Bearer {token.reveal()}"},
        transport=transport,
    ) as http:
        try:
            answer = await http.get(_URL, params={"per_page": 1})
        except httpx.HTTPError:
            return None
    return _day(answer.headers.get(_ENDS, ""))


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
