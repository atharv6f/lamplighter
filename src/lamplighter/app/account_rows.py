"""What you chose for each account: its name, mark, when it is used, the main one.

One file in the store holds a row for every account there ever was, so an
id is never given twice and a removed account still has its last name. Only
the service writes it, one act at a time, and whole: a kill leaves the old
file or the new one. The rows are in the order the accounts were added.

A file you put into the connectors folder yourself has no row yet. It counts
as an account with nothing chosen, and gets its row as the service starts. One
whose file you deleted yourself counts as removed.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters import replace_flushed
from lamplighter.app.account_who import accounts_folder, read_who
from lamplighter.app.connector_file import FileLimits, server_names, service_of_file
from lamplighter.app.connector_offers import TITLES
from lamplighter.core import Account
from lamplighter.ports import SignedInAs, is_account_id, saved_json
from lamplighter.ports.owner_records import (
    ACCOUNT_COLOUR_VALUES,
    ACCOUNT_SYMBOL_VALUES,
    ACCOUNT_USE_VALUES,
    AccountColour,
    AccountSymbol,
    AccountUse,
)

_FILE = "all-accounts.json"
_UNREAD = "what you chose for your accounts could not be read, so none is used"


@dataclass(frozen=True, slots=True)
class AccountRow:
    """One account there is or was.

    `name` is None until you gave it one. So are `symbol` and `colour`, and
    its mark is then a letter and a colour that go by its name.
    """

    id: str
    service: str
    name: str | None = None
    use: AccountUse = "fits"
    main: bool = False
    removed: bool = False
    symbol: AccountSymbol | None = None
    colour: AccountColour | None = None


def rows_path(store_dir: str) -> Path:
    """Give the place of the rows in the store."""
    return Path(accounts_folder(store_dir)) / _FILE


def account_rows(
    own_dir: str, store_dir: str, limits: FileLimits
) -> tuple[AccountRow, ...] | str:
    """Give the row of each account, or the line that says they do not read.

    Rows that do not read hold every account back: which of them is only
    for private chats is then not known, nor which ids were given.
    """
    try:
        kept = _rows_of(json.loads(rows_path(store_dir).read_bytes().decode("utf-8")))
    except FileNotFoundError:
        # Lost rows are as bad as rows that do not read.
        kept = None if _kept_mark(store_dir).exists() else ()
    except (OSError, ValueError, RecursionError):
        kept = None
    if kept is None:
        return _UNREAD
    files = server_names(own_dir)
    known = {row.id for row in kept}
    there = tuple(
        replace(row, removed=row.removed or row.id not in files) for row in kept
    )
    without = tuple(
        AccountRow(name, service_of_file(own_dir, name, limits))
        for name in files
        if is_account_id(name) and name not in known
    )
    return with_a_main((*there, *without))


def write_rows(store_dir: str, rows: Sequence[AccountRow]) -> None:
    """Save the rows, whole."""
    path = rows_path(store_dir)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    kept = {"v": 1, "accounts": [asdict(row) for row in rows]}
    replace_flushed(path, saved_json(cast(Any, kept)).encode("utf-8"))
    if not _kept_mark(store_dir).exists():
        replace_flushed(_kept_mark(store_dir), b"")


def _kept_mark(store_dir: str) -> Path:
    # An empty file that says there were rows, for when theirs is gone.
    return rows_path(store_dir).with_suffix(".kept")


def row_named(rows: Sequence[AccountRow], server: str) -> AccountRow | None:
    """Give the row of an account you have, or None for one removed or never there."""
    return next((row for row in rows if row.id == server and not row.removed), None)


def with_a_main(rows: Sequence[AccountRow]) -> tuple[AccountRow, ...]:
    """Give the rows with one main account for each app that can have one.

    The main account is one that is used when it fits. Where the app's is not,
    or is gone, the oldest that is takes its place.
    """
    mains: dict[str, str] = {}
    for row in rows:
        fits = row.use == "fits" and not row.removed
        if fits and (row.main or row.service not in mains):
            mains[row.service] = row.id
    return tuple(replace(row, main=mains.get(row.service) == row.id) for row in rows)


def next_id(service: str, taken: Collection[str]) -> str:
    """Give the id of a new account: the app's name, then with 2, 3 and so on."""
    if service not in taken:
        return service
    number = 2
    while f"{service}{number}" in taken:
        number += 1
    return f"{service}{number}"


def shown_names(
    rows: Sequence[AccountRow], whose: Mapping[str, SignedInAs]
) -> Mapping[str, str]:
    """Give what each account you have is called: your name for it, or one to offer.

    A name offered says whether an organization runs the account, and is one
    that no other account of the app has.
    """
    live = [row for row in rows if not row.removed]
    taken = {(row.service, row.name.casefold()) for row in live if row.name}
    names: dict[str, str] = {}
    for row in live:
        if row.name is not None:
            names[row.id] = row.name
            continue
        who = whose.get(row.id)
        offered = (
            TITLES.get(row.service, row.service.capitalize())
            if who is None
            else "Work"
            if who.company
            else "Personal"
        )
        name, number = offered, 2
        while (row.service, name.casefold()) in taken:
            name, number = f"{offered} {number}", number + 1
        taken.add((row.service, name.casefold()))
        names[row.id] = name
    return names


def accounts_by_id(rows: Sequence[AccountRow], store_dir: str) -> Mapping[str, Account]:
    """Give each account you have, with whose it is as its last sign-in said."""
    found = {row.id: read_who(store_dir, row.id) for row in rows if not row.removed}
    whose = {server: who for server, who in found.items() if who is not None}
    names = shown_names(rows, whose)
    accounts: dict[str, Account] = {}
    for row in rows:
        if row.removed:
            continue
        who = whose.get(row.id)
        accounts[row.id] = Account(
            id=row.id,
            service=row.service,
            title=TITLES.get(row.service, row.service.capitalize()),
            name=names[row.id],
            address=None if who is None else who.shown,
            use=row.use,
            main=row.main,
            # Until it is known whose it is, each change asks, as in a company's.
            company=row.service in TITLES if who is None else who.company,
            symbol=row.symbol,
            colour=row.colour,
        )
    return accounts


def _rows_of(plain: object) -> tuple[AccountRow, ...] | None:
    # The rows as saved, or None for anything else.
    if not isinstance(plain, dict):
        return None
    kept = cast(dict[str, object], plain)
    listed = kept.get("accounts")
    if kept.get("v") != 1 or not isinstance(listed, list):
        return None
    rows = [_row_of(each) for each in cast(list[object], listed)]
    whole = [row for row in rows if row is not None]
    unique = {row.id for row in whole}
    return tuple(whole) if len(unique) == len(rows) == len(whole) else None


def _row_of(plain: object) -> AccountRow | None:
    match plain:
        case {
            "id": str(server),
            "service": str(service),
            "name": str() | None as name,
            "use": str(use),
            "main": bool(main),
            "removed": bool(removed),
        }:
            pass
        case _:
            return None
    if not (is_account_id(server) and is_account_id(service)):
        return None
    if use not in ACCOUNT_USE_VALUES:
        return None
    # A mark that is not there or not known is only the letter again: no reason
    # to hold the account back.
    saved = cast(dict[str, object], plain)
    symbol, colour = saved.get("symbol"), saved.get("colour")
    return AccountRow(
        server,
        service,
        name,
        use,
        main,
        removed,
        symbol if symbol in ACCOUNT_SYMBOL_VALUES else None,
        colour if colour in ACCOUNT_COLOUR_VALUES else None,
    )
