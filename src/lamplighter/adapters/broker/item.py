"""A server's sign-in as one Keychain item: compact JSON, in base64url.

The item is the only place a sign-in is kept. It holds what the sign-in
was made for, its `bound` values, so a mapping file edited since can never
send a saved token, refresh token or client secret to another host or
another program. Base64url uses only letters, digits, `-` and `_`, so the
value is one word of printable text, and JSON that starts with `{"`
always encodes to `eyJ`, so it is never all hex.
"""

import base64
import binascii
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, cast

from lamplighter.ports import (
    OAuthSignIn,
    Secret,
    ServerTransport,
    SignedInAs,
    SignIn,
    StaticSignIn,
    saved_json,
    signed_in_as,
    utc_text,
    where_to_sign_in,
)

# The whole `security` line must fit in 4,095 bytes, and its fixed part
# with the longest server name and a test keychain's path takes the rest.
MOST_ITEM_CHARACTERS = 4_000
_VERSION = 1
# A token you type: printable ASCII with no space, which every service's
# tokens are, and short enough that its item fits.
_TYPED_TOKEN = re.compile(r"[!-~]{1,1000}")
# The words a refusal uses for each bound value.
_BOUND_WORDS = {
    "issuer": "issuer",
    "token_endpoint": "token endpoint",
    "resource": "resource",
    "revocation_endpoint": "revocation endpoint",
    "url": "address",
    "command_sha256": "program",
}


@dataclass(frozen=True, slots=True)
class OAuthItem:
    """A sign-in through OAuth: its client, its refresh token, its last access token.

    Times are `utc_text` forms. The access token is kept with its expiry,
    so a second process uses it in place of refreshing again.
    """

    bound: Mapping[str, str]
    client_id: str
    client_secret: Secret | None
    refresh_token: Secret
    refresh_expires_at: str | None
    access_token: Secret | None
    access_expires_at: str | None
    scopes: tuple[str, ...]
    signed_in_at: str
    who: SignedInAs | None = None


@dataclass(frozen=True, slots=True)
class StaticItem:
    """A token you typed, with the day it ends when its service gave one."""

    bound: Mapping[str, str]
    token: Secret
    expires_on: str | None
    signed_in_at: str
    who: SignedInAs | None = None


type Item = OAuthItem | StaticItem


@dataclass(frozen=True, slots=True)
class KnownClient:
    """A client an issuer already knows, so a sign-in there need not ask for one."""

    client_id: str
    secret: Secret | None


def same_typed_client(one: SignIn, other: SignIn) -> bool:
    """Say whether a client you typed for one server is good for the other.

    One client serves every server of its issuer, so Calendar uses the one
    you gave for Gmail. A client registered for one server is its alone.
    """
    return (
        isinstance(one, OAuthSignIn)
        and isinstance(other, OAuthSignIn)
        and one.client == other.client == "typed"
        and (one.issuer, one.token_endpoint, one.client_secret)
        == (other.issuer, other.token_endpoint, other.client_secret)
    )


def item_name(server: str) -> str:
    """Give the name of the server's item in the secret store."""
    return f"connector_{server}"


def bound_values(sign_in: SignIn, transport: ServerTransport) -> dict[str, str]:
    """Give what a sign-in to the server must have been made for, by its file now."""
    if sign_in.kind == "oauth":
        assert transport.kind == "http", "the file's check allows OAuth over HTTP only"
        return {
            "issuer": sign_in.issuer,
            "token_endpoint": sign_in.token_endpoint,
            "resource": sign_in.resource,
            # A revocation sends the refresh token and the client secret, so
            # its address is bound as the token endpoint is. A file with
            # none binds the empty text.
            "revocation_endpoint": sign_in.revocation_endpoint or "",
            "url": transport.url,
        }
    if transport.kind == "http":
        return {"url": transport.url}
    return {"command_sha256": transport.command_sha256}


def typed_client_is_whole(client_id: str, secret: Secret | None) -> bool:
    """Say whether nothing asked for was left blank; no secret means none was."""
    return bool(client_id) and (secret is None or bool(secret.reveal()))


def typed_item(
    server: str,
    record: tuple[StaticSignIn, ServerTransport],
    token: Secret,
    now: datetime,
) -> StaticItem | str:
    """Give the item of a token you typed, with no end, or why it cannot be one.

    `record` is the file's sign-in and transport, which the item is bound
    to. Nothing of the token is in the reason.
    """
    sign_in, transport = record
    if _TYPED_TOKEN.fullmatch(token.reveal()) is None:
        return (
            f"The token for {server} must be 1 to 1,000 printable ASCII characters,"
            " with no space."
        )
    return StaticItem(
        bound=bound_values(sign_in, transport),
        token=token,
        expires_on=None,
        signed_in_at=utc_text(now),
    )


def binding_refusal(server: str, item: Item, bound: Mapping[str, str]) -> str | None:
    """Say why the item may not be used for the server as its file is now, if so."""
    for key in sorted(set(bound) | set(item.bound)):
        if item.bound.get(key) != bound.get(key):
            what = _BOUND_WORDS.get(key, "server")
            return (
                f"The saved sign-in of {server} was made for another {what}."
                f" Sign in again {where_to_sign_in(server)}."
            )
    return None


def encoded(server: str, item: Item) -> Secret | str:
    """Give the item as the value saved in the store, or why it is too long."""
    text = saved_json(cast(Any, _plain(item)))
    value = base64.urlsafe_b64encode(text.encode("utf-8")).rstrip(b"=").decode("ascii")
    if len(value) > MOST_ITEM_CHARACTERS:
        return (
            f"The sign-in of {server} would be {len(value)} characters in the"
            f" Keychain, over the {MOST_ITEM_CHARACTERS} it can hold."
        )
    return Secret(item_name(server), value)


def decoded(server: str, value: Secret) -> Item | str:
    """Give the item a saved value holds, or why it cannot be read.

    No part of the value is ever in the reason.
    """
    refusal = (
        f"The saved sign-in of {server} cannot be read. Sign in again"
        f" {where_to_sign_in(server)}."
    )
    try:
        text = value.reveal()
        padded = text + "=" * (-len(text) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        found = json.loads(raw.decode("utf-8"))
    except (ValueError, binascii.Error, UnicodeError, RecursionError):
        # A damaged item is a value to report, and the exception's text
        # may hold a piece of it, so none of it goes further. JSON nested
        # deeper than Python's stack is damaged too.
        return refusal
    item = _item(server, found)
    return refusal if item is None else item


def fingerprint(secret: Secret) -> str:
    """Give the SHA-256 of a secret's value, so two secrets compare without being shown.

    A fingerprint is never logged.
    """
    return hashlib.sha256(secret.reveal().encode("utf-8")).hexdigest()


def _plain(item: Item) -> dict[str, Any]:
    if isinstance(item, StaticItem):
        plain: dict[str, Any] = {
            "v": _VERSION,
            "kind": "static",
            "bound": dict(item.bound),
            "token": item.token.reveal(),
            "signed_in_at": item.signed_in_at,
        }
        if item.expires_on is not None:
            plain["expires_on"] = item.expires_on
        return plain | _who_plain(item)
    plain = {
        "v": _VERSION,
        "kind": "oauth",
        "bound": dict(item.bound),
        "client_id": item.client_id,
        "refresh_token": item.refresh_token.reveal(),
        "scopes": list(item.scopes),
        "signed_in_at": item.signed_in_at,
    }
    optional = {
        "client_secret": item.client_secret,
        "refresh_expires_at": item.refresh_expires_at,
        "access_token": item.access_token,
        "access_expires_at": item.access_expires_at,
    }
    for key, held in optional.items():
        if held is not None:
            plain[key] = held.reveal() if isinstance(held, Secret) else held
    return plain | _who_plain(item)


def _who_plain(item: Item) -> dict[str, Any]:
    # A sign-in at a service that says nobody's name has no such key.
    return {} if item.who is None else {"who": asdict(item.who)}


def _item(server: str, found: object) -> Item | None:
    if not isinstance(found, dict):
        return None
    table = cast(dict[str, object], found)
    bound = table.get("bound")
    if table.get("v") != _VERSION or not _texts_by_name(bound):
        return None
    if table.get("kind") == "static":
        return _static(server, table, cast(dict[str, str], bound))
    if table.get("kind") == "oauth":
        return _oauth(server, table, cast(dict[str, str], bound))
    return None


def _static(
    server: str, table: dict[str, object], bound: dict[str, str]
) -> StaticItem | None:
    keys = {"v", "kind", "bound", "token", "expires_on", "signed_in_at", "who"}
    token = table.get("token")
    expires_on = table.get("expires_on")
    signed_in_at = table.get("signed_in_at")
    if (
        not set(table) <= keys
        or not _filled(token)
        or not _time(signed_in_at)
        or (expires_on is not None and not _day(expires_on))
        or not _who_reads(table)
    ):
        return None
    return StaticItem(
        bound=bound,
        token=Secret(f"{item_name(server)}_token", cast(str, token)),
        expires_on=cast(str | None, expires_on),
        signed_in_at=cast(str, signed_in_at),
        who=signed_in_as(table.get("who")),
    )


def _oauth(
    server: str, table: dict[str, object], bound: dict[str, str]
) -> OAuthItem | None:
    keys = {
        "v",
        "kind",
        "bound",
        "client_id",
        "client_secret",
        "refresh_token",
        "refresh_expires_at",
        "access_token",
        "access_expires_at",
        "scopes",
        "signed_in_at",
        "who",
    }
    texts = ("client_id", "refresh_token")
    maybe_texts = ("client_secret", "access_token")
    maybe_times = ("refresh_expires_at", "access_expires_at")
    scopes = table.get("scopes")
    if (
        not set(table) <= keys
        or not all(_filled(table.get(key)) for key in texts)
        or not all(
            table.get(key) is None or _filled(table.get(key)) for key in maybe_texts
        )
        or not all(
            table.get(key) is None or _time(table.get(key)) for key in maybe_times
        )
        or not _time(table.get("signed_in_at"))
        or not isinstance(scopes, list)
        or not all(_filled(scope) for scope in cast(list[object], scopes))
        or (table.get("access_token") is None)
        != (table.get("access_expires_at") is None)
        or not _who_reads(table)
    ):
        return None
    name = item_name(server)
    return OAuthItem(
        bound=bound,
        client_id=cast(str, table["client_id"]),
        client_secret=_secret(f"{name}_client_secret", table.get("client_secret")),
        refresh_token=Secret(f"{name}_refresh", cast(str, table["refresh_token"])),
        refresh_expires_at=cast(str | None, table.get("refresh_expires_at")),
        access_token=_secret(f"{name}_access", table.get("access_token")),
        access_expires_at=cast(str | None, table.get("access_expires_at")),
        scopes=tuple(cast(list[str], scopes)),
        signed_in_at=cast(str, table["signed_in_at"]),
        who=signed_in_as(table.get("who")),
    )


def _who_reads(table: dict[str, object]) -> bool:
    return "who" not in table or signed_in_as(table["who"]) is not None


def _secret(name: str, value: object) -> Secret | None:
    return None if value is None else Secret(name, cast(str, value))


def _texts_by_name(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(held, str)
        for key, held in cast(dict[object, object], value).items()
    )


def _filled(value: object) -> bool:
    return isinstance(value, str) and value != ""


def _time(value: object) -> bool:
    # A time with no zone cannot be compared with the clock's, so it is
    # not a time an item holds.
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _day(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return len(value) == 10
