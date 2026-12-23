"""The requests that turn a code or an old token into new tokens, and end them."""

from datetime import datetime, timedelta
from typing import cast

import httpx

from lamplighter.adapters.chatgpt.saved import PlanSignIn
from lamplighter.adapters.json_ask import ask_json
from lamplighter.ports import Failure, FailureKind, Secret

ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
SOURCE = "CredentialBroker/chatgpt"
_TOKENS = f"{ISSUER}/api/accounts/oauth/token"
_ABOUT = f"{ISSUER}/.well-known/openid-configuration"
_PLACE = "ChatGPT's sign-in"
_HOUR = 3_600
# You wait for a sign-out, which goes on here even when OpenAI is not told.
_END_SECONDS = 5
_LONGEST_LIFE_SECONDS = 366 * 86_400
NOT_SIGNED_IN = "You're not signed in to ChatGPT."
SIGN_IN_AGAIN = "Your ChatGPT sign-in has ended. Sign in again in Settings > Models."
# OpenAI answers a code with `invalid_grant` for a plan it does not share too:
# https://github.com/existence-master/Sentient/pull/247
NOT_ACCEPTED = (
    "ChatGPT didn't accept the sign-in ({error}). It needs a personal account"
    " with Plus or Pro."
)
# What OpenAI says of a code or a refresh token that no wait makes good again:
# https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery
_ENDED = frozenset(
    {
        "invalid_grant",
        "invalid_refresh_token",
        "token_expired",
        "refresh_token_expired",
        "refresh_token_invalidated",
        "refresh_token_reused",
    }
)

type Fields = dict[str, object]


async def exchanged(
    http: httpx.AsyncClient, client: str, code: str, verifier: str, redirect: str
) -> Fields | Failure:
    """Give what OpenAI answers for the browser's code: the tokens and their scopes.

    A Failure of kind `needs_user` means that OpenAI turned the sign-in down.
    """
    form = {
        "grant_type": "authorization_code",
        "client_id": client,
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": redirect,
        "resource": RESOURCE,
    }
    return await _tokens(http, form, NOT_ACCEPTED)


async def renewed(
    http: httpx.AsyncClient, client: str, old: PlanSignIn, now: datetime
) -> PlanSignIn | Failure:
    """Give new tokens for the refresh token of `old`, which is then spent.

    A Failure of kind `needs_user` means only a new sign-in helps. After any
    other the old token may still be good.
    """
    form = {
        "grant_type": "refresh_token",
        "client_id": client,
        "refresh_token": old.refresh.reveal(),
        "resource": RESOURCE,
    }
    fields = await _tokens(http, form, SIGN_IN_AGAIN)
    return fields if isinstance(fields, Failure) else sign_in_of(fields, now)


async def revoked(
    http: httpx.AsyncClient, client: str, old: PlanSignIn
) -> Failure | None:
    """End the sign-in at OpenAI, so no copy of its tokens works any more."""
    sent = http.build_request("GET", _ABOUT)
    about = await ask_json(http, _PLACE, sent, SOURCE, _END_SECONDS)
    if isinstance(about, Failure):
        return about
    where = _fields(about[1]).get("revocation_endpoint")
    # The refresh token goes there, so it must be OpenAI's own.
    if not isinstance(where, str) or not where.startswith(f"{ISSUER}/"):
        return failed("unavailable", f"{_PLACE} does not say how to end one.")
    form = {
        "token": old.refresh.reveal(),
        "token_type_hint": "refresh_token",
        "client_id": client,
    }
    sent = http.build_request("POST", where, data=form)
    answer = await ask_json(http, _PLACE, sent, SOURCE, _END_SECONDS)
    if isinstance(answer, Failure):
        return answer
    if answer[0] != 200:
        return failed("unavailable", f"{_PLACE} was not ended there ({answer[0]}).")
    return None


def sign_in_of(fields: Fields, now: datetime) -> PlanSignIn | Failure:
    """Give the tokens of an answer. `now` is when it was asked for."""
    access, refresh = fields.get("access_token"), fields.get("refresh_token")
    life = fields.get("expires_in", _HOUR)
    if (
        not (isinstance(access, str) and access)
        or not (isinstance(refresh, str) and refresh)
        # A bool is an int in Python.
        or type(life) is not int
        or not 0 < life <= _LONGEST_LIFE_SECONDS
    ):
        return failed("unavailable", f"{_PLACE} gave an answer that can't be used.")
    return PlanSignIn(
        refresh=Secret("chatgpt_refresh", refresh),
        access=Secret("chatgpt_access", access),
        runs_out=now + timedelta(seconds=life),
    )


def failed(kind: FailureKind, message: str) -> Failure:
    """Give a failure of the sign-in. None of these changes anything."""
    return Failure(kind, "none", message, SOURCE)


async def _tokens(
    http: httpx.AsyncClient, form: dict[str, str], when_over: str
) -> Fields | Failure:
    # `when_over` says what it means that the code or the token is no good.
    sent = http.build_request("POST", _TOKENS, data=form)
    answer = await ask_json(http, _PLACE, sent, SOURCE)
    if isinstance(answer, Failure):
        return answer
    status, fields = answer[0], _fields(answer[1])
    if status == 200:
        return fields
    error = _error_in(fields)
    if error in _ENDED:
        return failed("needs_user", when_over.format(error=error))
    kind: FailureKind = "throttled" if status == 429 else "unavailable"
    return failed(kind, f"{_PLACE} did not work ({status}).")


def _error_in(fields: Fields) -> str | None:
    # The token endpoint names its error as OAuth does, or as OpenAI's API
    # does, with the code inside.
    error = fields.get("error")
    named = _fields(error).get("code", error)
    return named if isinstance(named, str) else None


def _fields(value: object) -> Fields:
    return cast(Fields, value) if isinstance(value, dict) else {}
