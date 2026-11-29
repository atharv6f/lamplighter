"""A site's sign-in, kept in the Keychain in pieces and read back for a reader.

A sign-in is Playwright's storage state cut to the site: its cookies and
its origins' local storage. It is kept as compact JSON, compressed,
written as base64url and cut into pieces, so each piece fits the
Keychain adapter's one line of at most 4,096 printable characters. A head
item names how many pieces there are and the hash of their text, so a
sign-in written half is read as broken, never as another sign-in.

Each item is written and deleted through the SecretStore port, whose
Keychain adapter gives a value to `security` on its standard input and
reads each one back. The value of a `Secret` is revealed in this file
only, to join the pieces.
"""

import base64
import hashlib
import json
import re
import zlib
from dataclasses import dataclass, field
from typing import cast

from lamplighter.adapters.browser.settings import Site
from lamplighter.ports import Failure, FailureKind, JsonObject, Secret, SecretStore

SOURCE = "ToolProvider/browser"
MOST_PIECES = 64
PIECE_CHARS = 3_998
MOST_TEXT_CHARS = MOST_PIECES * PIECE_CHARS
MOST_STATE_BYTES = 8 * 1024 * 1024
# A value shorter than this is too common in page text to hide.
SHORTEST_HIDDEN = 8
_HEAD = re.compile(r"v1:([1-9][0-9]?):([0-9a-f]{64})")
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+")
# A piece starts with this, so a short last piece of hex digits is never
# read as bytes by the Keychain adapter's rule.
_PIECE_MARK = "c:"


@dataclass(frozen=True, slots=True)
class SignIn:
    """A sign-in as read for a reader.

    `state` is the storage state as compact JSON, made by `json.dumps`, so
    it is a literal in code. `values` are its cookie and stored values of
    at least `SHORTEST_HIDDEN` characters, to hide in every result. Both
    are left out of the record's repr.
    """

    state: str = field(repr=False)
    values: frozenset[str] = field(repr=False)


@dataclass(frozen=True, slots=True)
class Saved:
    """What a sign-in kept: how many cookies and how many stored origins."""

    cookies: int
    origins: int


def head_name(site: Site) -> str:
    """Give the Keychain account of a site's head item."""
    return f"browser_{site.name}"


def piece_name(site: Site, number: int) -> str:
    """Give the Keychain account of one piece of a site's sign-in.

    Its prefix is not the head's, and the number comes before the site's
    name, so no site's piece has the name of another site's head or piece,
    even when a site's name ends in `_` and digits.
    """
    return f"browserpiece_{number}_{site.name}"


def read_sign_in(secrets: SecretStore, site: Site) -> SignIn | Failure:
    """Read a site's sign-in from the Keychain, checked whole.

    Anything but a sign-in that reads, decodes and has Playwright's shape
    gives `needs_user` with the one text that says to sign in again. It
    blocks on the Keychain's program, so a reader calls it in a thread.
    """
    head = secrets.get(head_name(site))
    count = _count(head)
    if not isinstance(head, Secret) or count is None:
        return _unreadable(site, "the head item is missing or broken")
    pieces: list[str] = []
    for number in range(count):
        piece = secrets.get(piece_name(site, number))
        if not isinstance(piece, Secret):
            return _unreadable(site, f"piece {number} is missing")
        pieces.append(piece.reveal())
    decoded = decode(head.reveal(), pieces)
    if isinstance(decoded, str):
        return _unreadable(site, decoded)
    # Cut to the site again, so a site whose origins were narrowed since
    # the sign-in was kept loads nothing of the hosts it lost.
    state = keep_for_site(decoded, site)
    return SignIn(json.dumps(state, separators=(",", ":")), _values(state))


def sign_in_kept(secrets: SecretStore, site: Site) -> bool:
    """Say whether a site's head item reads, so a sign-in is kept for it.

    It reads only the head: whether every piece reads too is found when a
    reader loads it. A locked Keychain gives False, as the port does not
    tell it from a missing item.
    """
    head = secrets.get(head_name(site))
    return isinstance(head, Secret) and _count(head) is not None


def not_loaded(site: Site) -> Failure:
    """Give the failure of a sign-in that read but that the browser did not take."""
    return _unreadable(site, "the browser did not take it")


def save_sign_in(secrets: SecretStore, site: Site, written: bytes) -> Saved | Failure:
    """Keep the site's part of what Playwright wrote, in place of the old sign-in.

    Old pieces past the new count are deleted first, then the pieces are
    written, then the head, each through the port, which reads each item
    back. The new pieces take the old ones' names, so a save that fails
    part way leaves no sign-in that reads, and the failure says so. A save
    whose first change fails changed nothing, and says that instead.
    """
    found = _state_of(written)
    if found is None:
        return _not_saved("Playwright did not write a sign-in this harness can read")
    state = keep_for_site(found, site)
    cookies, origins = _parts(state)
    if not cookies and not origins:
        return _not_saved(f"no cookie or storage of {site.name} was found")
    text = encode(state)
    if len(text) > MOST_TEXT_CHARS:
        return _failed(
            "invalid_input",
            f"The sign-in to {site.name} is too large to keep: {len(text):,}"
            f" characters, and at most {MOST_TEXT_CHARS:,} fit.",
        )
    items = sign_in_items(site, text)
    # With no old head that reads, the old count is not known, so every
    # piece past the new count goes.
    old = _count(secrets.get(head_name(site)))
    changed = False
    for number in range(len(items) - 1, MOST_PIECES if old is None else old):
        removed = secrets.remove(piece_name(site, number))
        if removed is not None:
            return _not_kept(site, removed) if changed else _unchanged(site, removed)
        changed = True
    for name, value in items:
        put = secrets.put(name, Secret(name, value))
        if put is not None:
            return _not_kept(site, put) if changed else _unchanged(site, put)
        changed = True
    return Saved(len(cookies), len(origins))


def sign_in_items(site: Site, text: str) -> tuple[tuple[str, str], ...]:
    """Give each item that keeps a sign-in's text: its pieces, then its head.

    The head is last, so a sign-in reads only once all its pieces are in.
    """
    starts = range(0, len(text), PIECE_CHARS)
    pieces = [_PIECE_MARK + text[at : at + PIECE_CHARS] for at in starts]
    head = f"v1:{len(pieces)}:{hashlib.sha256(text.encode()).hexdigest()}"
    return (
        *((piece_name(site, k), piece) for k, piece in enumerate(pieces)),
        (head_name(site), head),
    )


def delete_sign_in(secrets: SecretStore, site: Site) -> Failure | None:
    """Delete a site's head item, then every piece that may exist.

    The head goes first, so a sign-in whose pieces could not all be
    deleted no longer reads. Every piece from 0 to the most is deleted,
    so pieces left by a lost head go too. The port's remove gives `None`
    only when the value is gone, a locked Keychain failing, so a sign-out
    is never said to have worked when it may not have.
    """
    names = (head_name(site), *(piece_name(site, k) for k in range(MOST_PIECES)))
    for name in names:
        removed = secrets.remove(name)
        if removed is not None:
            return Failure(
                kind=removed.kind,
                effect="unknown",
                message=(
                    f"The Keychain may still hold part of the sign-in to"
                    f" {site.name}. {removed.message} Run lamplighter browser"
                    f" sign-out {site.name} again."
                ),
                source=SOURCE,
            )
    return None


def keep_for_site(state: JsonObject, site: Site) -> JsonObject:
    """Keep the cookies the site's hosts are sent, and its origins' storage.

    A domain with a leading dot is sent to that host and every host under
    it, so it is kept for a site host it equals or is a parent of. A
    domain with no dot is sent to that one host only, so it is kept only
    when it is a site host. Each origin keeps only its local storage, so
    every value a reader loads is one whose value it hides.
    """
    hosts = {origin.partition("://")[2] for origin in site.origins}
    cookies, origins = _parts(state)
    return {
        "cookies": [
            cookie for cookie in cookies if _sent_to(str(cookie["domain"]), hosts)
        ],
        "origins": [
            {"origin": entry["origin"], "localStorage": entry["localStorage"]}
            for entry in origins
            if entry["origin"] in site.origins
        ],
    }


def encode(state: JsonObject) -> str:
    """Give the state as compact JSON, compressed, in base64url with no padding."""
    packed = zlib.compress(json.dumps(state, separators=(",", ":")).encode(), 9)
    return base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")


def decode(head: str, pieces: list[str]) -> JsonObject | str:
    """Give the state the head and its pieces hold, or why they do not hold one."""
    matched = _HEAD.fullmatch(head)
    if matched is None or int(matched[1]) != len(pieces):
        return "the head does not name these pieces"
    if not all(piece.startswith(_PIECE_MARK) for piece in pieces):
        return f"a piece does not start with {_PIECE_MARK}"
    text = "".join(piece.removeprefix(_PIECE_MARK) for piece in pieces)
    if hashlib.sha256(text.encode()).hexdigest() != matched[2]:
        return "the pieces do not match the head's hash"
    if not _BASE64URL.fullmatch(text) or len(text) % 4 == 1:
        return "the text is not base64url"
    packed = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    unpacking = zlib.decompressobj()
    try:
        data = unpacking.decompress(packed, MOST_STATE_BYTES + 1)
    except zlib.error:
        return "the text does not decompress"
    if len(data) > MOST_STATE_BYTES or not unpacking.eof or unpacking.unused_data:
        return "the text does not decompress to one state within the limit"
    state = _state_of(data)
    if state is None:
        return "the text is not a storage state"
    return state


def _count(head: Secret | Failure) -> int | None:
    if not isinstance(head, Secret):
        return None
    matched = _HEAD.fullmatch(head.reveal())
    if matched is None or int(matched[1]) > MOST_PIECES:
        return None
    return int(matched[1])


def _state_of(data: bytes) -> JsonObject | None:
    # Playwright's storage state: cookies with a name, a value and a
    # domain, and origins with their local storage, each a name and a value.
    try:
        found: object = json.loads(data)
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    state = cast(dict[str, object], found)
    cookies = state.get("cookies")
    origins = state.get("origins")
    if not _all_records(cookies, ("name", "value", "domain")):
        return None
    if not _all_records(origins, ("origin",)):
        return None
    for entry in cast(list[dict[str, object]], origins):
        if not _all_records(entry.get("localStorage"), ("name", "value")):
            return None
    return cast(JsonObject, state)


def _all_records(listed: object, texts: tuple[str, ...]) -> bool:
    # A list of objects, each with a text under every key of `texts`.
    if not isinstance(listed, list):
        return False
    for item in cast(list[object], listed):
        if not isinstance(item, dict):
            return False
        record = cast(dict[str, object], item)
        if not all(isinstance(record.get(key), str) for key in texts):
            return False
    return True


def _parts(state: JsonObject) -> tuple[list[JsonObject], list[JsonObject]]:
    return (
        cast(list[JsonObject], state["cookies"]),
        cast(list[JsonObject], state["origins"]),
    )


def _values(state: JsonObject) -> frozenset[str]:
    cookies, origins = _parts(state)
    stored = [
        cast(JsonObject, item)["value"]
        for entry in origins
        for item in cast(list[object], entry["localStorage"])
    ]
    every = [cookie["value"] for cookie in cookies] + stored
    return frozenset(
        value
        for value in every
        if isinstance(value, str) and len(value) >= SHORTEST_HIDDEN
    )


def _sent_to(domain: str, hosts: set[str]) -> bool:
    lowered = domain.lower()
    if not lowered.startswith("."):
        return lowered in hosts
    parent = lowered.removeprefix(".")
    return any(host == parent or host.endswith("." + parent) for host in hosts)


def _unreadable(site: Site, why: str) -> Failure:
    return Failure(
        kind="needs_user",
        effect="none",
        message=(
            f"The sign-in to {site.name} could not be read. Run lamplighter browser"
            f" sign-in {site.name} again."
        ),
        source=SOURCE,
        detail={"why": why},
    )


def _not_kept(site: Site, failed: Failure) -> Failure:
    return Failure(
        kind=failed.kind,
        effect="unknown",
        message=(
            f"The Keychain did not keep the sign-in to {site.name}, so no sign-in to"
            f" it can be read now. {failed.message} Run lamplighter browser"
            f" sign-in {site.name} again."
        ),
        source=SOURCE,
    )


def _unchanged(site: Site, failed: Failure) -> Failure:
    return Failure(
        kind=failed.kind,
        effect="none",
        message=(
            f"The Keychain did not take the sign-in to {site.name}, and nothing"
            f" was changed. {failed.message} Run lamplighter browser sign-in"
            f" {site.name} again."
        ),
        source=SOURCE,
    )


def _not_saved(why: str) -> Failure:
    return _failed("needs_user", f"Nothing was saved: {why}. Sign in again.")


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=SOURCE)
