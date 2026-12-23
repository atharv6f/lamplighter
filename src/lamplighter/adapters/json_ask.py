"""Sends one small request to a service that signs you in, and reads its JSON.

Nothing of the answer but its status and its JSON goes further, and nothing
of the request: a service's error page may echo the token it was sent.
"""

import asyncio
import json

import httpx

from lamplighter.ports import Failure

_MOST_SECONDS = 30
_MOST_BYTES = 1_048_576


async def ask_json(
    http: httpx.AsyncClient,
    place: str,
    request: httpx.Request,
    source: str,
    most_seconds: float = _MOST_SECONDS,
) -> tuple[int, object] | Failure:
    """Send `request`, and give the answer's status and its JSON, or None for none.

    `place` names where it went and `source` who asked, for a failure.
    """

    def failed(message: str) -> Failure:
        return Failure("unavailable", "none", message, source)

    try:
        async with asyncio.timeout(most_seconds):
            answer = await http.send(request, stream=True, follow_redirects=False)
            try:
                body = bytearray()
                async for chunk in answer.aiter_bytes():
                    body += chunk
                    if len(body) > _MOST_BYTES:
                        return failed(f"{place} gave an answer over 1 MiB.")
                status = answer.status_code
            finally:
                await answer.aclose()
    except TimeoutError:
        return failed(f"{place} did not answer in {most_seconds:g} seconds.")
    except httpx.HTTPError:
        # The library's error may hold the request, and so a token or a
        # code, so only that it failed goes further.
        return failed(f"{place} could not be reached.")
    try:
        return status, json.loads(bytes(body))
    except (ValueError, RecursionError):
        # Deeply nested JSON runs out of stack, which is a body it cannot
        # read like any other.
        return status, None
