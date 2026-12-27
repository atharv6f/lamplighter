"""Whose account each connection is, and the check of it at a sign-in.

The Keychain item of a sign-in holds who signed in, saved in the same write
as the sign-in itself, so the two can never disagree. A copy beside the
approved tools keeps it for after you sign out: signing in again must be the
same account. The item's word wins while there is one.
"""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Protocol

from lamplighter.adapters import replace_flushed
from lamplighter.adapters.broker import SavedSignIn
from lamplighter.app.connector_file import (
    FileLimits,
    MappingFile,
    mapping_bytes,
    read_mapping,
    server_names,
)
from lamplighter.core import escaped
from lamplighter.ports import (
    Failure,
    SignedInAs,
    is_account_id,
    saved_json,
    signed_in_as,
)

# The lock of every account at once. No account's id has a dash.
ALL_ACCOUNTS = "all-accounts"


class SavedSignIns(Protocol):
    """Where the saved sign-ins are read."""

    async def saved_sign_in(self, server: str) -> SavedSignIn | Failure:
        """Give a server's saved sign-in; a missing one is `needs_user`."""
        ...


def accounts_folder(store_dir: str) -> str:
    """Give the store's folder of what is kept of each account, its locks too."""
    return str(Path(store_dir) / "connectors")


def who_path(store_dir: str, server: str) -> Path:
    """Give the place of the copy that says whose account a connection is."""
    return Path(store_dir) / "connectors" / f"{server}.who.json"


def read_who(store_dir: str, server: str) -> SignedInAs | None:
    """Give whose account it was at the last sign-in, or None when none is known."""
    try:
        saved = who_path(store_dir, server).read_bytes()
        return signed_in_as(json.loads(saved.decode("utf-8")))
    except (FileNotFoundError, ValueError, RecursionError):
        return None


def write_who(store_dir: str, server: str, who: SignedInAs) -> None:
    """Keep whose account it is, whole or not at all."""
    path = who_path(store_dir, server)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    replace_flushed(path, saved_json(asdict(who)).encode("utf-8"))


async def not_this_account(
    server: str,
    who: SignedInAs,
    folder: tuple[str, str, FileLimits],
    broker: SavedSignIns,
) -> str | None:
    """Say why this person's sign-in may not be saved for the server, or None.

    `folder` is your own folder, the store's, and what a file is read under.
    The caller holds the lock of all accounts, so nobody signs in to or
    disconnects another one in between.
    """
    own_dir, store_dir, limits = folder
    mapping = _read(own_dir, server, limits)
    if mapping is None:
        return f"{server} was disconnected meanwhile, so nothing was saved."
    saved = await broker.saved_sign_in(server)
    before = _said_by(saved) or read_who(store_dir, server)
    shown = escaped(who.shown)
    if before is None and isinstance(saved, SavedSignIn):
        # To take anyone here would let the wrong account stay for good.
        return (
            "It isn't known whose account this was, so nothing was saved."
            " Disconnect it, then connect it again."
        )
    if before is not None and before.key != who.key:
        return (
            f"That's {shown}. This account is {escaped(before.shown)}."
            " Nothing was saved."
        )
    for other in server_names(own_dir):
        if other == server or not is_account_id(other):
            continue
        theirs = _read(own_dir, other, limits)
        if theirs is None or theirs.service != mapping.service:
            continue
        is_theirs = _said_by(await broker.saved_sign_in(other))
        found = is_theirs or read_who(store_dir, other)
        if found is not None and found.key == who.key:
            return f"{shown} is connected already. Nothing was saved."
    return None


def _said_by(saved: SavedSignIn | Failure) -> SignedInAs | None:
    return None if isinstance(saved, Failure) else saved.who


def _read(own_dir: str, server: str, limits: FileLimits) -> MappingFile | None:
    text = mapping_bytes(own_dir, server)
    if isinstance(text, str):
        return None
    mapping = read_mapping(server, text, limits)
    return None if isinstance(mapping, str) else mapping
