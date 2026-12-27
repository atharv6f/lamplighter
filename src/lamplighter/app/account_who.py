"""Whose account each connection is, as its last sign-in said.

The Keychain item of a sign-in holds who signed in, saved in the same write
as the sign-in itself, so the two can never disagree. A copy beside the
approved tools keeps it for after you sign out: signing in again must be the
same account. The item's word wins while there is one.
"""

import json
from dataclasses import asdict
from pathlib import Path

from lamplighter.adapters import replace_flushed
from lamplighter.ports import (
    SignedInAs,
    saved_json,
    signed_in_as,
)

# The lock of every account at once. No account's id has a dash.
ALL_ACCOUNTS = "all-accounts"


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
