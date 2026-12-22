"""The requests a sign-in sends to its pinned endpoints, and the reading of each answer.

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
    """What a refresh gave: an access token, and a refresh token if it was rotated.

    `scopes` is what the answer says was granted, empty when it says nothing.
    """

    access_token: Secret
    access_expires_at: datetime
    refresh_token: Secret | None
    refresh_expires_at: datetime | None
    scopes: frozenset[str]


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
    sent = http.build_request("POST", sign_in.token_endpoint, data=form)
    answer = await _sent(http, f"{server}'s token endpoint", sent)
    if isinstance(answer, Failure):
        return answer
    status, body = answer
    if status != 200:
        return _refused(server, status, body)
    return _read(server, body, now)


@dataclass(frozen=True, slots=True)
class ClientRefused:
    """The token endpoint no longer takes the client: `invalid_client` or its kin."""

    error: str


async def exchange_code(
    http: httpx.AsyncClient,
    server: str,
    sign_in: OAuthSignIn,
    client_id: str,
    client_secret: Secret | None,
    code: str,
    redirect: str,
    verifier: str,
    now: datetime,
) -> Refreshed | ClientRefused | Failure:
    """POST the browser's code with its PKCE verifier, and read the tokens.

    `redirect` is sent as it was in the browser's ask, as RFC 6749 4.1.3
    requires.
    """
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect,
        "code_verifier": verifier,
        "client_id": client_id,
        "resource": sign_in.resource,
    }
    if client_secret is not None:
        form["client_secret"] = client_secret.reveal()
    sent = http.build_request("POST", sign_in.token_endpoint, data=form)
    answer = await _sent(http, f"{server}'s token endpoint", sent)
    if isinstance(answer, Failure):
        return answer
    status, body = answer
    error = _error_of(body)
    # A client the service forgot is told apart, since a reused one can
    # be registered anew.
    if status in (400, 401) and error in ("invalid_client", "unauthorized_client"):
        return ClientRefused(error)
    if status != 200:
        return _refused(server, status, body)
    return _read(server, body, now)


async def register_client(
    http: httpx.AsyncClient, server: str, endpoint: str, redirect: str
) -> str | Failure:
    """Register a public client at `redirect` (RFC 7591), and give its id."""
    asked = {
        "client_name": "Lamplighter",
        "redirect_uris": [redirect],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "application_type": "native",
    }
    sent = http.build_request("POST", endpoint, json=asked)
    answer = await _sent(http, f"{server}'s registration endpoint", sent)
    if isinstance(answer, Failure):
        return answer
    status, body = answer
    fields = cast(dict[str, object], body) if isinstance(body, dict) else {}
    client_id = fields.get("client_id")
    if status not in (200, 201) or not _filled(client_id):
        return _failed(
            "unavailable", f"{server}'s registration did not give a client ({status})."
        )
    return cast(str, client_id)


async def revoke(
    http: httpx.AsyncClient, server: str, endpoint: str, item: OAuthItem
) -> Failure | None:
    """Ask the service to end the grant of `item`'s refresh token (RFC 7009)."""
    form = {
        "token": item.refresh_token.reveal(),
        "token_type_hint": "refresh_token",
        "client_id": item.client_id,
    }
    if item.client_secret is not None:
        form["client_secret"] = item.client_secret.reveal()
    sent = http.build_request("POST", endpoint, data=form)
    answer = await _sent(http, f"{server}'s revocation endpoint", sent)
    if isinstance(answer, Failure):
        return answer
    # RFC 7009 2.2: a token the service did not know is answered 200 too.
    if answer[0] != 200:
        return _failed(
            "unavailable", f"{server} did not revoke the old sign-in ({answer[0]})."
        )
    return None


async def fetched_json(
    http: httpx.AsyncClient, server: str, url: str
) -> dict[str, object] | Failure | None:
    """GET a metadata document, and give it, or None when there is none there."""
    answer = await _sent(http, f"{server}'s metadata", http.build_request("GET", url))
    if isinstance(answer, Failure):
        return answer
    status, body = answer
    if status != 200 or not isinstance(body, dict):
        return None
    return cast(dict[str, object], body)


async def _sent(
    http: httpx.AsyncClient, place: str, request: httpx.Request
) -> tuple[int, object] | Failure:
    """Send `request`, and give the answer's status and its JSON, or None for none.

    `place` names where it went, for a failure's message.
    """
    try:
        async with asyncio.timeout(_MOST_SECONDS):
            answer = await http.send(request, stream=True, follow_redirects=False)
            try:
                body = bytearray()
                async for chunk in answer.aiter_bytes():
                    body += chunk
                    if len(body) > _MOST_BYTES:
                        return _failed(
                            "unavailable", f"{place} gave an answer over 1 MiB."
                        )
                status = answer.status_code
            finally:
                await answer.aclose()
    except TimeoutError:
        return _failed(
            "unavailable", f"{place} did not answer in {_MOST_SECONDS} seconds."
        )
    except httpx.HTTPError:
        # The library's error may hold the request, and so a token or a
        # code, so only that it failed goes further.
        return _failed("unavailable", f"{place} could not be reached.")
    try:
        return status, json.loads(bytes(body))
    except (ValueError, RecursionError):
        # Deeply nested JSON runs out of stack, which is a body it cannot
        # read like any other.
        return status, None


def _error_of(body: object) -> object:
    return (
        cast(dict[str, object], body).get("error") if isinstance(body, dict) else None
    )


def _refused(server: str, status: int, body: object) -> Failure:
    error = _error_of(body)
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
        scopes=_scopes(fields.get("scope")),
    )


def _scopes(said: object) -> frozenset[str]:
    # RFC 6749 3.3 puts spaces between them, and Slack puts commas.
    if not isinstance(said, str):
        return frozenset()
    return frozenset(said.replace(",", " ").split())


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
