"""The check that a new sign-in is of the account it is meant for."""

from collections.abc import Sequence
from typing import Protocol

from lamplighter.adapters.broker import SavedSignIn
from lamplighter.app.account_rows import AccountRow, account_rows, row_named
from lamplighter.app.account_who import read_who
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import (
    FileLimits,
    MappingFile,
    mapping_bytes,
    read_mapping,
    server_names,
)
from lamplighter.core import escaped
from lamplighter.ports import Failure, SignedInAs, is_missing, same_person


class SavedSignIns(Protocol):
    """Where the saved sign-ins are read."""

    async def saved_sign_in(self, server: str) -> SavedSignIn | Failure:
        """Give a server's saved sign-in; a missing one is `needs_user`."""
        ...


type Folder = tuple[str, str, FileLimits]


def not_there(
    server: str, folder: Folder
) -> tuple[Sequence[AccountRow], MappingFile] | str:
    """Give every row and the account's own file, or say why no sign-in is saved.

    `folder` is your own folder, the store's, and what a file is read under.
    """
    own_dir, store_dir, limits = folder
    rows = account_rows(own_dir, store_dir, limits)
    if isinstance(rows, str):
        return f"{rows}. Nothing was saved."
    mapping = _read(own_dir, server, limits)
    if mapping is None or row_named(rows, server) is None:
        return f"{server} was disconnected meanwhile, so nothing was saved."
    return rows, mapping


async def not_this_account(
    server: str,
    who: SignedInAs,
    folder: Folder,
    broker: SavedSignIns,
) -> str | None:
    """Say why this person's sign-in may not be saved for the server, or None.

    The caller holds the lock of all accounts, so nobody signs in to or
    disconnects another one in between.
    """
    own_dir, store_dir, limits = folder
    there = not_there(server, folder)
    if isinstance(there, str):
        return there
    rows, mapping = there
    saved = await broker.saved_sign_in(server)
    before = _said_by(saved) or read_who(store_dir, server)
    shown = escaped(who.shown)
    used = copy_path(store_dir, server).exists() or not _is_none(saved)
    if before is None and used:
        # To take anyone here would let the wrong account stay for good.
        return (
            "It isn't known whose account this was, so nothing was saved."
            " Disconnect it, then connect it again."
        )
    if before is not None and not same_person(before, who):
        return (
            f"That's {shown}. This account is {escaped(before.shown)}."
            " Nothing was saved."
        )
    for other in server_names(own_dir):
        if other == server or row_named(rows, other) is None:
            continue
        theirs = _read(own_dir, other, limits)
        if theirs is None or theirs.service != mapping.service:
            continue
        held = await broker.saved_sign_in(other)
        found = _said_by(held) or read_who(store_dir, other)
        if found is None and isinstance(held, Failure) and not _is_none(held):
            return (
                f"The sign-in of {other} could not be read, so it isn't known whether"
                " it's the same person's. Nothing was saved."
            )
        if found is not None and same_person(found, who):
            return f"{shown} is connected already. Nothing was saved."
    return None


def _is_none(saved: SavedSignIn | Failure) -> bool:
    # One that can't be read, or was made for another address, is still one.
    return isinstance(saved, Failure) and is_missing(saved)


def _said_by(saved: SavedSignIn | Failure) -> SignedInAs | None:
    return None if isinstance(saved, Failure) else saved.who


def _read(own_dir: str, server: str, limits: FileLimits) -> MappingFile | None:
    text = mapping_bytes(own_dir, server)
    if isinstance(text, str):
        return None
    mapping = read_mapping(server, text, limits)
    return None if isinstance(mapping, str) else mapping
