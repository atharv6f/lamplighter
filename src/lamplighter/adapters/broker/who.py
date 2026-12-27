"""Reads who signed in, from the answer that gave the tokens.

Each service says it in its own words, so each has its own reader here,
found by the issuer your file pins. A service with no reader says nobody's
name, and its sign-in is taken as it comes.
"""

import base64
import binascii
import json
from collections.abc import Callable, Mapping
from typing import cast

from lamplighter.ports import OAuthSignIn, SignedInAs

type _Fields = Mapping[str, object]

_GOOGLE = "https://accounts.google.com"


def tells_who(sign_in: OAuthSignIn) -> bool:
    """Say whether this service's answer names who signed in."""
    return sign_in.issuer in _READERS


def who_in(sign_in: OAuthSignIn, answer: object, client_id: str) -> SignedInAs | None:
    """Give who signed in, or None when the answer does not say it.

    `answer` is the token endpoint's own, read over HTTPS from the address
    your file pins.
    """
    reader = _READERS.get(sign_in.issuer)
    if reader is None or not isinstance(answer, dict):
        return None
    return reader(cast(_Fields, answer), client_id)


def _google(answer: _Fields, client_id: str) -> SignedInAs | None:
    # The token's signature is not checked: Google's guide allows that for one
    # that came straight from Google over HTTPS, as this one did.
    claims = _claims(answer.get("id_token"))
    if claims.get("iss") not in (_GOOGLE, "accounts.google.com"):
        return None
    if claims.get("aud") != client_id:
        return None
    # Google never gives a `sub` twice, and an address may change hands.
    key, address = _text(claims, "sub"), _text(claims, "email")
    if key is None or address is None:
        return None
    # `hd` names the organization that runs the account, and only then is there.
    return SignedInAs(key, address, company=_text(claims, "hd") is not None)


def _slack(answer: _Fields, client_id: str) -> SignedInAs | None:
    del client_id
    team = _table(answer.get("team"))
    workspace, name = _text(team, "id"), _text(team, "name")
    user = _text(answer, "user_id")
    if workspace is None or user is None:
        return None
    # A workspace is someone's shared place, so it counts as a company's.
    return SignedInAs(f"{workspace}/{user}", name or workspace, company=True)


def _notion(answer: _Fields, client_id: str) -> SignedInAs | None:
    del client_id
    workspace, user = _text(answer, "workspace_id"), _text(answer, "user_id")
    if workspace is None or user is None:
        return None
    name = _text(answer, "workspace_name")
    # The answer does not say whether others are in the workspace.
    return SignedInAs(f"{workspace}/{user}", name or workspace, company=False)


_READERS: Mapping[str, Callable[[_Fields, str], SignedInAs | None]] = {
    _GOOGLE: _google,
    "https://mcp.slack.com": _slack,
    "https://mcp.notion.com": _notion,
}


def _claims(token: object) -> _Fields:
    # The middle part of an ID token is its claims, as JSON in base64url.
    parts = token.split(".") if isinstance(token, str) else []
    if len(parts) != 3:
        return {}
    padded = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        return _table(json.loads(base64.urlsafe_b64decode(padded.encode("ascii"))))
    except (ValueError, binascii.Error, RecursionError):
        return {}


def _table(value: object) -> _Fields:
    return cast(_Fields, value) if isinstance(value, dict) else {}


def _text(fields: _Fields, key: str) -> str | None:
    value = fields.get(key)
    return value if isinstance(value, str) and value else None
