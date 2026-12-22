"""Asks a provider one question that only a good key gets an answer to."""

import asyncio
from collections.abc import Mapping

import httpx

from lamplighter.ports import Failure, FailureKind

_WAIT_S = 10.0
_OK = 200
_REFUSED = 401
# OpenAI lets you make a key that may do only some things. One that may not
# list models can still be good for a reply, and is told so in these words.
_LIMITED_KEY = b"Missing scopes"


async def ask_with_key(
    http: httpx.AsyncClient, url: str, headers: Mapping[str, str], provider: str
) -> Failure | None:
    """Get `url` with the key in `headers`, and give None when it is let in.

    `provider` is the name a person knows the provider by.
    """
    try:
        # The library's own limit is for each read; this bounds the whole answer.
        async with asyncio.timeout(_WAIT_S):
            answer = await http.get(url, headers=dict(headers), timeout=None)
    except (TimeoutError, httpx.HTTPError):
        return _failure("unavailable", f"{provider} could not be reached.", provider)
    if answer.status_code == _OK:
        return None
    refused = answer.status_code == _REFUSED
    if refused and _LIMITED_KEY not in answer.content:
        return _failure("needs_user", f"{provider} did not accept this key.", provider)
    words = f"{provider} did not say whether it takes this key."
    return _failure("unavailable", words, provider)


def _failure(kind: FailureKind, message: str, provider: str) -> Failure:
    return Failure(
        kind=kind, effect="none", message=message, source=f"KeyCheck/{provider}"
    )
