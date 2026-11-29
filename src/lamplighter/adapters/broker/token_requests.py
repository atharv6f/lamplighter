"""The refresh of a sign-in at its pinned token endpoint, and the reading of its answer.

Nothing of an answer but the fields read here goes further: a service's
error page may echo what it was sent, so a failure names only the status
and, for a refusal, the error's code.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import cast

import httpx

from lamplighter.adapters.broker.item import OAuthItem, item_name
from lamplighter.ports import Failure, FailureKind, OAuthSignIn, Secret

_SOURCE = "CredentialBroker/oauth"
_MOST_SECONDS = 30
_MOST_BYTES = 1_048_576
# An access token that says nothing of its life lasts an hour, as the
# OAuth 2.0 spec's example and the services in the mapping files give.
_DEFAULT_LIFE_SECONDS = 3_600
# No service gives a token a life of a century, and a larger one would
# run past the last date Python can hold.
_LONGEST_LIFE_SECONDS = 100 * 366 * 86_400
# RFC 6749 5.2: the errors that say the grant or the client is no longer
# good, which only a new sign-in fixes.
_SIGN_IN_AGAIN = frozenset({"invalid_grant", "invalid_client", "unauthorized_client"})


@dataclass(frozen=True, slots=True)
class Refreshed:
    """What a refresh gave: an access token, and a refresh token if it was rotated."""

    access_token: Secret
    access_expires_at: datetime
    refresh_token: Secret | None
    refresh_expires_at: datetime | None


async def refresh(
    http: httpx.AsyncClient,
    server: str,
    sign_in: OAuthSignIn,
    item: OAuthItem,
    now: datetime,
) -> Refreshed | Failure:
    """POST a refresh of `item` to the pinned token endpoint, and read the answer.

    `now` is the time the request is sent, which each expiry counts from.
    """
    form = {
        "grant_type": "refresh_token",
        "refresh_token": item.refresh_token.reveal(),
        "client_id": item.client_id,
        "resource": sign_in.resource,
    }
    if item.client_secret is not None:
        form["client_secret"] = item.client_secret.reveal()
    answer = await _posted(http, server, sign_in.token_endpoint, form)
    if isinstance(answer, Failure):
        return answer
    status, body = answer
    if status != 200:
        return _refused(server, status, body)
    return _read(server, body, now)


async def _posted(
    http: httpx.AsyncClient, server: str, url: str, form: dict[str, str]
) -> tuple[int, object] | Failure:
    """Give the answer's status and its JSON, or None for a body that is not JSON."""
    try:
        async with asyncio.timeout(_MOST_SECONDS):
            async with http.stream(
                "POST", url, data=form, follow_redirects=False
            ) as answer:
                body = bytearray()
                async for chunk in answer.aiter_bytes():
                    body += chunk
                    if len(body) > _MOST_BYTES:
                        return _failed(
                            "unavailable",
                            f"{server}'s token endpoint gave an answer over 1 MiB.",
                        )
                status = answer.status_code
    except TimeoutError:
        return _failed(
            "unavailable",
            f"{server}'s token endpoint did not answer in {_MOST_SECONDS} seconds.",
        )
    except httpx.HTTPError:
        # The library's error may hold the request, and so the refresh
        # token, so only that it failed goes further.
        return _failed(
            "unavailable", f"{server}'s token endpoint could not be reached."
        )
    try:
        return status, json.loads(bytes(body))
    except (ValueError, RecursionError):
        # Deeply nested JSON runs out of stack, which is a body it cannot
        # read like any other.
        return status, None


def _refused(server: str, status: int, body: object) -> Failure:
    error = (
        cast(dict[str, object], body).get("error") if isinstance(body, dict) else None
    )
    if status in (400, 401) and error in _SIGN_IN_AGAIN:
        return _failed(
            "needs_user",
            f"{server} turned down the saved sign-in ({error}). Sign in again:"
            f" lamplighter connectors sign-in {server}.",
        )
    if status == 429:
        return _failed("throttled", f"{server}'s token endpoint asked to wait (429).")
    return _failed(
        "unavailable",
        f"{server}'s token endpoint did not refresh the sign-in ({status}).",
    )


def _read(server: str, body: object, now: datetime) -> Refreshed | Failure:
    fields = cast(dict[str, object], body) if isinstance(body, dict) else {}
    access = fields.get("access_token")
    refresh_token = fields.get("refresh_token")
    token_type = fields.get("token_type", "Bearer")
    life = fields.get("expires_in", _DEFAULT_LIFE_SECONDS)
    refresh_life = fields.get("refresh_token_expires_in")
    if (
        not _filled(access)
        or not (refresh_token is None or _filled(refresh_token))
        or not isinstance(token_type, str)
        or token_type.lower() != "bearer"
        or not _seconds(life)
        or not (refresh_life is None or _seconds(refresh_life))
    ):
        return _failed(
            "unavailable", f"{server}'s token endpoint gave an answer it cannot use."
        )
    name = item_name(server)
    return Refreshed(
        access_token=Secret(f"{name}_access", cast(str, access)),
        access_expires_at=now + timedelta(seconds=cast(int, life)),
        refresh_token=(
            None
            if refresh_token is None
            else Secret(f"{name}_refresh", cast(str, refresh_token))
        ),
        refresh_expires_at=(
            None
            if refresh_life is None
            else now + timedelta(seconds=cast(int, refresh_life))
        ),
    )


def _filled(value: object) -> bool:
    return isinstance(value, str) and value != ""


def _seconds(value: object) -> bool:
    # A bool is an int in Python, and no service means `true` seconds.
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 < value <= _LONGEST_LIFE_SECONDS
    )


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
