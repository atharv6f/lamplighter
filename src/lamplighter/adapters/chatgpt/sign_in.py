"""Signs you in to ChatGPT in your browser, and gives the tokens of your plan.

The first sign-in also registers this app with OpenAI, which gives it a
client id with the browser's answer. Later ones use that id again.
"""

import base64
import binascii
import hmac
import json
import re
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import cast
from urllib.parse import urlencode

import httpx

from lamplighter.adapters.chatgpt.saved import App, PlanSignIn
from lamplighter.adapters.chatgpt.tokens import (
    ISSUER,
    NOT_SIGNED_IN,
    RESOURCE,
    SOURCE,
    exchanged,
    failed,
    sign_in_of,
)
from lamplighter.adapters.loopback import Loopback
from lamplighter.adapters.pkce import challenge, random_word
from lamplighter.ports import Clock, Failure

_AUTHORIZE = f"{ISSUER}/api/accounts/authorize"
# Asked for in place of a client id at the first sign-in only.
_NOT_REGISTERED = "dynamic_agent_client"
_PATH = "/auth/callback"
_USE_PLAN = "chatgpt.tokens.use.direct"
_SCOPES = f"openid profile email offline_access resource.invoke {_USE_PLAN}"
_WAIT_SECONDS = 300
_CLIENT_ID = re.compile(r"[A-Za-z0-9_-]{1,200}")


@dataclass(frozen=True, slots=True)
class PlanSignInParts:
    """What a sign-in needs from the command that runs it.

    `entropy(n)` gives n random bytes. `open_url` opens an address in your
    browser, and `say` prints a line. `keep_app` saves the registration, as
    soon as there is one.
    """

    http: httpx.AsyncClient
    entropy: Callable[[int], bytes]
    clock: Clock
    say: Callable[[str], None]
    open_url: Callable[[str], None]
    keep_app: Callable[[App], Awaitable[Failure | None]]


@dataclass(frozen=True, slots=True)
class _Try:
    """The words of one sign-in, which its answers must hold again."""

    state: str
    nonce: str
    verifier: str
    redirect: str


def new_app(entropy: Callable[[int], bytes]) -> App:
    """Name this Mac to OpenAI by a random word, before its first sign-in."""
    return App(host=uuid.UUID(bytes=entropy(16), version=4).urn, client=None)


async def chatgpt_sign_in(app: App, parts: PlanSignInParts) -> PlanSignIn | Failure:
    """Run one sign-in in the browser, and give its tokens, not yet saved."""
    loopback = await Loopback.opened("127.0.0.1", 0, _PATH, SOURCE)
    if isinstance(loopback, Failure):
        return loopback
    try:
        one = _Try(
            state=random_word(parts.entropy),
            nonce=random_word(parts.entropy),
            verifier=random_word(parts.entropy),
            redirect=f"http://127.0.0.1:{loopback.port}{_PATH}",
        )
        url = _address(app, one)
        parts.say("Open this address to sign in to ChatGPT, if no browser opened:")
        parts.say(url)
        parts.open_url(url)
        answer = await loopback.answer(_WAIT_SECONDS)
    finally:
        await loopback.close()
    if answer is None:
        return failed("needs_user", "No answer came from ChatGPT in 5 minutes.")
    given = _checked(answer, app, one)
    if isinstance(given, Failure):
        return given
    client, code = given
    # Kept before the code is used: a sign-in that fails now has registered
    # the app all the same.
    unsaved = await parts.keep_app(App(app.host, client))
    if unsaved is not None:
        return unsaved
    now = parts.clock.now()
    fields = await exchanged(parts.http, client, code, one.verifier, one.redirect)
    if isinstance(fields, Failure):
        return fields
    wrong = _wrong_with(fields, client, one.nonce, now)
    return sign_in_of(fields, now) if wrong is None else wrong


def _address(app: App, one: _Try) -> str:
    query = {
        "response_type": "code",
        "client_id": app.client or _NOT_REGISTERED,
        "redirect_uri": one.redirect,
        "scope": _SCOPES,
        "resource": RESOURCE,
        "state": one.state,
        "nonce": one.nonce,
        "code_challenge": challenge(one.verifier),
        "code_challenge_method": "S256",
        "ext_agent_host_id": app.host,
    }
    if app.client is None:
        query["agent_name_hint"] = "Lamplighter"
    else:
        # You may have said no to the use of your plan before. Without this
        # you would not be asked again.
        query["prompt"] = "consent"
    return f"{_AUTHORIZE}?{urlencode(query)}"


def _checked(
    answer: list[tuple[str, str]], app: App, one: _Try
) -> tuple[str, str] | Failure:
    """Give the client id and the code of the browser's answer, or what is wrong.

    Nothing of a wrong answer is shown: it may hold a code meant for someone
    else's sign-in.
    """
    given = dict(answer)
    if len(given) != len(answer):
        return failed("denied", "ChatGPT's answer named a value twice.")
    # As bytes, since compare_digest refuses text that is not ASCII.
    if not hmac.compare_digest(given.get("state", "").encode(), one.state.encode()):
        return failed("denied", "ChatGPT's answer was not for this sign-in.")
    if "error" in given:
        return failed("needs_user", NOT_SIGNED_IN)
    client = given.get("client_id", app.client)
    if client is None or not _CLIENT_ID.fullmatch(client) or client == _NOT_REGISTERED:
        return failed("unavailable", "ChatGPT did not register this app.")
    if app.client is not None and client != app.client:
        return failed("denied", "ChatGPT's answer was for another app.")
    if not given.get("code"):
        return failed("denied", "ChatGPT's answer held no code.")
    return client, given["code"]


def _wrong_with(
    fields: Mapping[str, object], client: str, nonce: str, now: datetime
) -> Failure | None:
    """Say what is wrong with the tokens, or None."""
    scopes = fields.get("scope")
    if not isinstance(scopes, str) or _USE_PLAN not in scopes.split():
        why = "ChatGPT didn't allow Lamplighter to use your plan."
        return failed("needs_user", why)
    # The signature is not checked: the token comes straight from OpenAI over
    # TLS, which OpenID Connect Core 3.1.3.7 takes in its place, and nothing
    # here goes by who you are.
    claims = _claims(fields.get("id_token"))
    audience, ends = claims.get("aud"), claims.get("exp")
    named = cast(list[object], audience) if isinstance(audience, list) else [audience]
    good = (
        claims.get("iss") == ISSUER
        and client in named
        and claims.get("nonce") == nonce
        and isinstance(ends, int)
        and ends > now.timestamp()
    )
    return (
        None if good else failed("denied", "ChatGPT's answer was for another sign-in.")
    )


def _claims(token: object) -> dict[str, object]:
    """Read what an ID token says, or give nothing for one that can't be read."""
    if not isinstance(token, str) or token.count(".") != 2:
        return {}
    middle = token.split(".")[1]
    try:
        raw = base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4))
        found = json.loads(raw)
    except (ValueError, binascii.Error, RecursionError):
        return {}
    return cast(dict[str, object], found) if isinstance(found, dict) else {}
