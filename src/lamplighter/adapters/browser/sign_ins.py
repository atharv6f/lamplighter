"""A site's sign-in, kept in the Keychain in pieces and read back for a reader.

A sign-in is Playwright's storage state cut to the site: its cookies and
its origins' local storage. It is kept as compact JSON, compressed,
written as base64url and cut into pieces, so each piece fits the
Keychain adapter's one line of at most 4,096 printable characters. A head
item names how many pieces there are and the hash of their text, so a
sign-in written half is read as broken, never as another sign-in.

Values are written through the standard input of `security -i`, so none
is ever in a program's arguments, where `ps` shows them. The value of a
`Secret` is revealed in this file only. Whether an item is gone is asked
of `security` itself, since through the SecretStore port a locked
Keychain and a missing item give the same answer.
"""

import base64
import hashlib
import json
import os
import re
import subprocess
import zlib
from collections.abc import Callable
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
_SERVICE = "lamplighter"
_SECURITY_SECONDS = 30
_FIND_SECONDS = 10
# `security` exits with 44, the low byte of errSecItemNotFound (-25300),
# when there is no such item, as the Keychain adapter reads it too.
_NOT_FOUND = 44
_HEAD = re.compile(r"v1:([1-9][0-9]?):([0-9a-f]{64})")
_BASE64URL = re.compile(r"[A-Za-z0-9_-]+")
# A piece starts with this, so a short last piece of hex digits is never
# read as bytes by the Keychain adapter's rule.
_PIECE_MARK = "c:"

# Runs `security -i` with these commands on its standard input, and gives
# its exit code, or None when it did not end in time.
type RunSecurity = Callable[[str], int | None]
# Looks for one item of the service by its account, and gives the exit
# code of `security find-generic-password`, or None when it did not end.
type FindItem = Callable[[str], int | None]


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


def not_loaded(site: Site) -> Failure:
    """Give the failure of a sign-in that read but that the browser did not take."""
    return _unreadable(site, "the browser did not take it")


def head_saved(site: Site, find_item: FindItem) -> bool | None:
    """Say whether a site's head item is in the Keychain, or None if it cannot tell."""
    code = find_item(head_name(site))
    if code == 0:
        return True
    return False if code == _NOT_FOUND else None


def save_sign_in(
    secrets: SecretStore, site: Site, written: bytes, run_security: RunSecurity
) -> Saved | Failure:
    """Keep the site's part of what Playwright wrote, in place of the old sign-in.

    The pieces are written, then the head, then the old pieces past the
    new count are deleted, all through one `security -i`. Its exit code
    does not say whether each command worked, so the sign-in is read back
    and must be the one that was meant. The new pieces take the old ones'
    names, so a write that fails part way leaves no sign-in that reads,
    and the failure says so.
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
    old = _count(secrets.get(head_name(site)))
    commands = save_commands(site, text, old)
    code = run_security(commands)
    back = read_sign_in(secrets, site)
    if code is None or isinstance(back, Failure) or json.loads(back.state) != state:
        return _failed(
            "unavailable",
            f"The Keychain did not take the sign-in (exit {code}), so no sign-in"
            f" to {site.name} can be read now. Run lamplighter browser sign-in"
            f" {site.name} again.",
        )
    return Saved(len(cookies), len(origins))


def delete_sign_in(
    site: Site, run_security: RunSecurity, find_item: FindItem
) -> Failure | None:
    """Delete a site's head item, then every piece that may exist.

    The head goes first, so a sign-in whose pieces could not all be
    deleted no longer reads. Every piece from 0 to the most is deleted,
    so pieces left by a lost head go too. Then each item is looked for,
    and only "no such item" counts as gone: a locked Keychain, a refusal
    or no answer leaves the sign-in perhaps still there, so it fails.
    """
    code = run_security(delete_commands(site))
    names = (head_name(site), *(piece_name(site, k) for k in range(MOST_PIECES)))
    if code is None or any(find_item(name) != _NOT_FOUND for name in names):
        return _failed(
            "unavailable",
            f"The Keychain may still hold part of the sign-in to {site.name}"
            f" (exit {code}). Unlock it and run lamplighter browser sign-out"
            f" {site.name} again.",
        )
    return None


def run_security(commands: str) -> int | None:
    """Run `/usr/bin/security -i` with `commands` on its input, its output dropped.

    Its longest line is 4,094 characters: a piece of 4,000 and the words
    around it for a site name of 32 characters. That `security -i` takes a
    line that long is measured on a Mac before a sign-in is kept.
    """
    try:
        # The program is written here, not passed in, so no other program
        # can be put in its place. Its output may echo a value, so it is
        # never read.
        done = subprocess.run(
            ["/usr/bin/security", "-i"],
            input=commands.encode("ascii"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_SECURITY_SECONDS,
            env=_environment(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    return done.returncode


def find_item(account: str) -> int | None:
    """Look for one item by its account, printing no value, and give the exit code."""
    try:
        # With no -w, `security` prints the item's attributes and not its
        # value; the output is dropped all the same.
        done = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                _SERVICE,
                "-a",
                account,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_FIND_SECONDS,
            env=_environment(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    return done.returncode


def _environment() -> dict[str, str]:
    return {
        "HOME": os.environ.get("HOME", ""),
        "USER": os.environ.get("USER", ""),
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
    }


def save_commands(site: Site, text: str, old_count: int | None) -> str:
    """Give the `security -i` lines that write a sign-in's text over the old one.

    With no old head that reads, every piece past the new count is
    deleted, since its count is not known.
    """
    starts = range(0, len(text), PIECE_CHARS)
    pieces = [_PIECE_MARK + text[at : at + PIECE_CHARS] for at in starts]
    head = f"v1:{len(pieces)}:{hashlib.sha256(text.encode()).hexdigest()}"
    end = MOST_PIECES if old_count is None else old_count
    lines = [
        *(_add(piece_name(site, k), piece) for k, piece in enumerate(pieces)),
        _add(head_name(site), head),
        *(_delete(piece_name(site, k)) for k in range(len(pieces), end)),
    ]
    return "".join(line + "\n" for line in lines)


def delete_commands(site: Site) -> str:
    """Give the `security -i` lines that delete the head, then every piece."""
    names = (head_name(site), *(piece_name(site, k) for k in range(MOST_PIECES)))
    return "".join(_delete(name) + "\n" for name in names)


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


def _add(account: str, value: str) -> str:
    # Every value is base64url, a head of digits and hex, or `c:`, so none
    # holds a space or a quote that `security -i` would split on.
    return f"add-generic-password -U -s {_SERVICE} -a {account} -w {value}"


def _delete(account: str) -> str:
    return f"delete-generic-password -s {_SERVICE} -a {account}"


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


def _not_saved(why: str) -> Failure:
    return _failed("needs_user", f"Nothing was saved: {why}. Sign in again.")


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=SOURCE)
