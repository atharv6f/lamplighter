"""The network steps of an OAuth sign-in, from the issuer's metadata to the new item.

Every address used is the one your mapping file pins. The issuer's
metadata and the server's are fetched only to check them: a difference
stops the sign-in and shows both values, since the server or the service
changed something you pinned. The PKCE verifier and `state` live in one
call here and are never logged or kept. The verifier is never shown, and
`state` only in the sign-in address you open.
"""

import hmac
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast
from urllib.parse import quote, urlencode, urlsplit

import httpx

from lamplighter.adapters.broker.item import (
    KnownClient,
    OAuthItem,
    bound_values,
    typed_client_is_whole,
)
from lamplighter.adapters.broker.token_requests import (
    ClientRefused,
    Refreshed,
    exchange_code,
    fetched_json,
    register_client,
)
from lamplighter.adapters.broker.who import tells_who
from lamplighter.adapters.loopback import Loopback
from lamplighter.adapters.pkce import challenge, random_word
from lamplighter.ports import (
    Clock,
    Failure,
    FailureKind,
    HttpServer,
    OAuthSignIn,
    Secret,
    utc_text,
)

_SOURCE = "CredentialBroker/oauth"
_WAIT_SECONDS = 300
# RFC 6749 4.1.2.1: an error code is a short word of these characters.
_ERROR_CODE = re.compile(r"[a-z_]{1,64}")


@dataclass(frozen=True, slots=True)
class SignInParts:
    """What a sign-in needs from the command that runs it.

    `entropy(n)` gives n random bytes. `say` prints one line. `open_url`
    opens an address in your browser. `typed_client(with_secret)` reads a
    client id you type, and its secret when `with_secret`, unshown.
    """

    http: httpx.AsyncClient
    entropy: Callable[[int], bytes]
    clock: Clock
    say: Callable[[str], None]
    open_url: Callable[[str], None]
    typed_client: Callable[[bool], tuple[str, Secret | None]]


@dataclass(frozen=True, slots=True)
class _Client:
    client_id: str
    secret: Secret | None
    reused: bool


async def oauth_sign_in(
    server: str,
    transport: HttpServer,
    sign_in: OAuthSignIn,
    known: KnownClient | None,
    ask_anew: bool,
    parts: SignInParts,
) -> OAuthItem | Failure:
    """Run a browser sign-in, and give the new item, not yet saved.

    `known` is a client the issuer knows already, which the sign-in uses
    again, and `ask_anew` asks for a new one in any case.
    """
    metadata = await _issuer_checked(server, sign_in, parts.http)
    if isinstance(metadata, Failure):
        return metadata
    resource = await _resource_checked(server, sign_in, transport.url, parts.http)
    if resource is not None:
        return resource
    first = await _one_try(server, transport, sign_in, metadata, known, ask_anew, parts)
    if not isinstance(first, _TryAgain):
        return first
    # The service no longer takes the client this sign-in reused, so it
    # starts again once, from a new listener, with a new client.
    again = await _one_try(server, transport, sign_in, metadata, known, True, parts)
    assert not isinstance(again, _TryAgain), "a new client is never a reused one"
    return again


@dataclass(frozen=True, slots=True)
class _TryAgain:
    """The reused client was refused at the code's exchange."""


async def _one_try(
    server: str,
    transport: HttpServer,
    sign_in: OAuthSignIn,
    metadata: dict[str, object],
    known: KnownClient | None,
    ask_anew: bool,
    parts: SignInParts,
) -> OAuthItem | Failure | _TryAgain:
    # The listener opens before a registration needs its port.
    loopback = await Loopback.opened(
        sign_in.redirect_host, sign_in.redirect_port, "/callback", _SOURCE
    )
    if isinstance(loopback, Failure):
        return loopback
    try:
        redirect = f"http://{sign_in.redirect_host}:{loopback.port}/callback"
        client = await _client(server, sign_in, known, ask_anew, redirect, parts)
        if isinstance(client, Failure):
            return client
        state = random_word(parts.entropy)
        verifier = random_word(parts.entropy)
        url = _authorization_url(sign_in, client.client_id, redirect, state, verifier)
        parts.say(f"Open this address to sign in to {server}, if no browser opened:")
        parts.say(url)
        parts.open_url(url)
        answer = await loopback.answer(_WAIT_SECONDS)
    finally:
        await loopback.close()
    if answer is None:
        return _no_answer(server, sign_in, client.reused)
    code = _code_from(server, answer, state, sign_in.issuer, metadata)
    if isinstance(code, Failure):
        return code
    tokens = await exchange_code(
        parts.http,
        server,
        sign_in,
        client.client_id,
        client.secret,
        code,
        redirect,
        verifier,
        parts.clock.now(),
    )
    if isinstance(tokens, ClientRefused):
        if client.reused:
            return _TryAgain()
        return _failed("needs_user", f"{server} refused the client ({tokens.error}).")
    if isinstance(tokens, Failure):
        return tokens
    left_out = _left_out(sign_in, tokens.scopes)
    if left_out is not None:
        return left_out
    return _new_item(server, transport, sign_in, client, tokens, parts)


def _left_out(sign_in: OAuthSignIn, granted: frozenset[str]) -> Failure | None:
    """Refuse a sign-in where you left a box unticked, since its tools would fail.

    RFC 6749 5.1: a service names what it granted when that is not what was
    asked. One that names nothing asked for uses other words for the same
    things, so its answer says nothing here.
    """
    missing = [scope for scope in sign_in.scopes if scope not in granted]
    if not missing or len(missing) == len(sign_in.scopes):
        return None
    return _failed(
        "needs_user",
        "Some of the boxes weren't ticked, and all of them are needed. Sign in"
        " again and tick every box.",
    )


def _new_item(
    server: str,
    transport: HttpServer,
    sign_in: OAuthSignIn,
    client: _Client,
    tokens: Refreshed,
    parts: SignInParts,
) -> OAuthItem | Failure:
    if tokens.refresh_token is None:
        return _failed(
            "needs_user",
            f"{server} gave no refresh token, so jobs could not use it. Check the"
            " client's settings and sign in again.",
        )
    if tokens.who is None and tells_who(sign_in):
        # Without it, another account could take this one's place unseen.
        return _failed(
            "needs_user",
            f"{server} did not say whose account it is, so nothing was saved.",
        )
    return OAuthItem(
        bound=bound_values(sign_in, transport),
        client_id=client.client_id,
        client_secret=client.secret,
        refresh_token=tokens.refresh_token,
        refresh_expires_at=(
            None
            if tokens.refresh_expires_at is None
            else utc_text(tokens.refresh_expires_at)
        ),
        access_token=tokens.access_token,
        access_expires_at=utc_text(tokens.access_expires_at),
        scopes=sign_in.scopes,
        signed_in_at=utc_text(parts.clock.now()),
        who=tokens.who,
    )


async def _issuer_checked(
    server: str, sign_in: OAuthSignIn, http: httpx.AsyncClient
) -> dict[str, object] | Failure:
    """Fetch the issuer's metadata, and check it names what your file pins."""
    issuer = sign_in.issuer.rstrip("/")
    found: dict[str, object] | Failure | None = None
    # The order RFC 8414 and OpenID Connect give for an issuer with no path.
    for path in ("oauth-authorization-server", "openid-configuration"):
        found = await fetched_json(http, server, f"{issuer}/.well-known/{path}")
        if isinstance(found, dict):
            break
    if not isinstance(found, dict):
        return found or _failed(
            "unavailable", f"{server}'s issuer gave no metadata at its known places."
        )
    pinned = {
        "issuer": sign_in.issuer,
        "authorization_endpoint": sign_in.authorization_endpoint,
        "token_endpoint": sign_in.token_endpoint,
    }
    for key, value in pinned.items():
        if found.get(key) != value:
            return _failed(
                "denied",
                f"{server}'s issuer gives {key} {_shown(found.get(key))}, and your"
                f" file pins {_shown(value)}. Nothing was signed in.",
            )
    methods = found.get("code_challenge_methods_supported")
    if not isinstance(methods, list) or "S256" not in methods:
        return _failed(
            "denied",
            f"{server}'s issuer does not say it takes PKCE with S256. Nothing was"
            " signed in.",
        )
    return found


async def _resource_checked(
    server: str, sign_in: OAuthSignIn, url: str, http: httpx.AsyncClient
) -> Failure | None:
    """Check the server's own metadata names the issuer your file pins."""
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    found: dict[str, object] | Failure | None = None
    # RFC 9728 3.1: the path's own place first, then the origin's.
    for place in (parts.path.rstrip("/"), ""):
        found = await fetched_json(
            http, server, f"{origin}/.well-known/oauth-protected-resource{place}"
        )
        if isinstance(found, dict):
            break
    if not isinstance(found, dict):
        return found or _failed(
            "unavailable", f"{server} gave no resource metadata at its known places."
        )
    listed = found.get("authorization_servers")
    shown = _shown(listed)
    named = cast(list[object], listed) if isinstance(listed, list) else []
    if any(each in (sign_in.issuer, sign_in.issuer + "/") for each in named):
        return None
    return _failed(
        "denied",
        f"{server} names its sign-in servers as {shown}, and your file"
        f" pins {_shown(sign_in.issuer)}. Nothing was signed in.",
    )


async def _client(
    server: str,
    sign_in: OAuthSignIn,
    known: KnownClient | None,
    ask_anew: bool,
    redirect: str,
    parts: SignInParts,
) -> _Client | Failure:
    typed = sign_in.client == "typed"
    # A registered client holds the address it was registered with, so it is
    # good again only on a fixed port. Notion's page says a new registration
    # orphans earlier grants, so there it is always used again.
    if known is not None and not ask_anew and (typed or sign_in.redirect_port != 0):
        return _Client(known.client_id, known.secret, reused=True)
    if typed:
        return _typed_client(server, sign_in.client_secret, parts)
    assert sign_in.registration_endpoint is not None, "the file check needs one"
    registered = await register_client(
        parts.http, server, sign_in.registration_endpoint, redirect
    )
    if isinstance(registered, Failure):
        return registered
    return _Client(registered, None, reused=False)


def _typed_client(
    server: str, with_secret: bool, parts: SignInParts
) -> _Client | Failure:
    client_id, secret = parts.typed_client(with_secret)
    if not typed_client_is_whole(client_id, secret):
        asked = "a client's id and its secret" if with_secret else "a client's id"
        return _failed("needs_user", f"{server} needs {asked} to sign in.")
    return _Client(client_id, secret, reused=False)


def _authorization_url(
    sign_in: OAuthSignIn, client_id: str, redirect: str, state: str, verifier: str
) -> str:
    query = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect,
        "scope": " ".join(sign_in.scopes),
        "state": state,
        "code_challenge": challenge(verifier),
        "code_challenge_method": "S256",
        "resource": sign_in.resource,
        **sign_in.extra_authorization,
    }
    return f"{sign_in.authorization_endpoint}?{urlencode(query, quote_via=quote)}"


def _code_from(
    server: str,
    answer: list[tuple[str, str]],
    state: str,
    issuer: str,
    metadata: dict[str, object],
) -> str | Failure:
    """Give the code of the browser's answer, once each check holds.

    On any mismatch nothing of the answer is shown, since it may hold a
    code meant for someone else's sign-in.
    """
    keys = [key for key, _ in answer]
    if len(keys) != len(set(keys)):
        return _failed("denied", f"The answer for {server} named a value twice.")
    given = dict(answer)
    # As bytes, since compare_digest refuses text that is not ASCII.
    if not hmac.compare_digest(given.get("state", "").encode(), state.encode()):
        return _failed("denied", f"The answer for {server} was not for this sign-in.")
    # RFC 9207 2.4: an issuer that says it names itself must, and a name
    # given must be the one pinned. This holds for an error answer too, so
    # an error from another issuer is never shown as this one's.
    if metadata.get("authorization_response_iss_parameter_supported") is True and (
        "iss" not in given
    ):
        return _failed("denied", f"The answer for {server} did not name its issuer.")
    if "iss" in given and given["iss"] != issuer:
        return _failed("denied", f"The answer for {server} named another issuer.")
    if "error" in given:
        code = given["error"]
        named = code if _ERROR_CODE.fullmatch(code) else "an error"
        return _failed("needs_user", f"The sign-in page of {server} answered {named}.")
    code = given.get("code", "")
    if not code:
        return _failed("denied", f"The answer for {server} held no code.")
    return code


def _no_answer(server: str, sign_in: OAuthSignIn, reused: bool) -> Failure:
    message = f"No answer came back for {server} in 5 minutes."
    if sign_in.client == "typed":
        # Google and Slack let nobody but its maker use such a key, say so in the
        # browser, and never call back. The key itself is good.
        message += (
            " If the page said you're blocked, that account isn't the one the key"
            " was made with. Sign in with that one, or make a key for this one."
        )
    elif reused:
        # RFC 6749 4.1.2.1: a service that does not know a client shows its
        # error in the browser and never calls back.
        message += (
            " If the page showed an error about the app, sign out of"
            f" {server} and sign in again."
        )
    return _failed("needs_user", message)


def _shown(value: object) -> str:
    # ASCII JSON, so no text of a service can move the cursor.
    return json.dumps(value, ensure_ascii=True)


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
