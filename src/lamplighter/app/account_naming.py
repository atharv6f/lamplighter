"""Finds out whose each account is, for those connected before that was kept.

The app itself is asked, with the sign-in it already has. What it says goes
into the copy that is kept beside the approved tools, never into the Keychain:
the sign-in there is left as you made it.
"""

import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from lamplighter.adapters.broker import SavedSignIn
from lamplighter.adapters.sign_in_lock import release_file_lock, take_file_lock
from lamplighter.app.account_rows import account_rows
from lamplighter.app.account_who import (
    ALL_ACCOUNTS,
    accounts_folder,
    read_who,
    write_who,
)
from lamplighter.app.connector_file import FileLimits, MappingFile
from lamplighter.app.right_account import not_there
from lamplighter.ports import Clock, CredentialBroker, Failure, Secret, SignedInAs

_log = logging.getLogger(__name__)

# Asks the app of a file whose sign-in this is. None is an app that can't say.
type AskWhose = Callable[[MappingFile, Secret], Awaitable[SignedInAs | Failure | None]]


class NamingBroker(CredentialBroker, Protocol):
    """Gives each account's token, and what is saved of its sign-in."""

    async def saved_sign_in(self, server: str) -> SavedSignIn | Failure:
        """Give a server's saved sign-in; a missing one is `needs_user`."""
        ...


@dataclass(frozen=True)
class NamingParts:
    """Your folder, the store, the sign-ins, and how an app is asked."""

    own_dir: str
    store_dir: str
    limits: FileLimits
    brokers: Callable[[], AbstractAsyncContextManager[NamingBroker]]
    ask: AskWhose
    clock: Clock


async def name_accounts(parts: NamingParts) -> tuple[str, ...]:
    """Ask for each account nobody is known for, and give those now known.

    An app that doesn't answer is asked again at the next call. An account
    that is signed out is left alone.
    """
    rows = account_rows(parts.own_dir, parts.store_dir, parts.limits)
    if isinstance(rows, str):
        return ()
    unnamed = [
        row.id
        for row in rows
        if not row.removed and read_who(parts.store_dir, row.id) is None
    ]
    if not unnamed:
        return ()
    async with parts.brokers() as broker:
        return tuple([each for each in unnamed if await _named(each, parts, broker)])


async def _named(server: str, parts: NamingParts, broker: NamingBroker) -> bool:
    there = not_there(server, (parts.own_dir, parts.store_dir, parts.limits))
    saved = await broker.saved_sign_in(server)
    if isinstance(there, str) or isinstance(saved, Failure):
        return False
    _, mapping = there
    who = saved.who or await _asked(mapping, parts, broker)
    if who is None:
        return False
    return await _kept(server, who, saved.since, parts, broker)


async def _asked(
    mapping: MappingFile, parts: NamingParts, broker: NamingBroker
) -> SignedInAs | None:
    token = await broker.token(mapping.server)
    found = token if isinstance(token, Failure) else await parts.ask(mapping, token)
    if isinstance(found, Failure):
        _log.info("Whose %s is isn't known yet: %s", mapping.server, found.message)
        return None
    return found


async def _kept(
    server: str,
    who: SignedInAs,
    since: datetime,
    parts: NamingParts,
    broker: NamingBroker,
) -> bool:
    """Keep who it is, unless you disconnected it or signed in anew meanwhile."""
    held = await take_file_lock(
        accounts_folder(parts.store_dir), ALL_ACCOUNTS, parts.clock, "connectors"
    )
    if isinstance(held, Failure):
        return False
    try:
        there = not_there(server, (parts.own_dir, parts.store_dir, parts.limits))
        now = await broker.saved_sign_in(server)
        if isinstance(there, str) or isinstance(now, Failure) or now.since != since:
            return False
        write_who(parts.store_dir, server, who)
        return True
    finally:
        release_file_lock(held)
