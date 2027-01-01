"""The acts on which accounts there are: add one, change what you chose, disconnect it.

Each act changes what the next run is given, so after its write the
service builds its connectors again; a run under way keeps its tools.

What a handler expects to fail, and what each becomes:
- No app on offer, or no account you have, is the one named: `no_such`.
- Another account of the app has the name: `name_taken`.
- What you chose for your accounts does not read, a name is no name, or an
  account that is not used when it fits is to be the main one: `bad_request`.
- The Keychain refuses the sign-out of a disconnect: `bad_request`, with its
  words, and nothing is changed.
"""

import unicodedata
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace

from lamplighter.adapters.sign_in_lock import release_file_lock, take_file_lock
from lamplighter.app.account_rows import (
    AccountRow,
    account_rows,
    next_id,
    row_named,
    with_a_main,
    write_rows,
)
from lamplighter.app.account_who import ALL_ACCOUNTS, accounts_folder, who_path
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_file import (
    add_mapping,
    ids_with_a_file,
    server_names,
)
from lamplighter.app.connector_offers import Offer, offer_named, offered_bytes
from lamplighter.app.connector_save import drop_approval
from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged, Written
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.app.settle_accounts import clear_account
from lamplighter.core import escaped
from lamplighter.core.link import Difference, marked
from lamplighter.core.link.names import name_given
from lamplighter.ports import (
    ActChange,
    ByYou,
    Failure,
    ThingChange,
    ThingName,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AccountUse,
    ConnectorAddParams,
    ConnectorAddReturns,
    ConnectorChangeParams,
    ConnectorChangeReturns,
    ConnectorRemoveParams,
    ConnectorRemoveReturns,
)

# A name stands on a small label beside the app's icon.
_MOST_NAME_CHARS = 40
_WHEN: Mapping[AccountUse, str] = {
    "fits": "when it fits what you ask for",
    "named": "only when you name it",
    "private": "only with a model on this Mac",
}

type Rows = tuple[AccountRow, ...]


async def connector_add(
    context: LinkContext, params: ConnectorAddParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan a new account of an app: its id, and the shipped file under that id.

    It asks for no yes, since no run is given anything of an account before
    you approve its tools. One added before and never signed in to or approved
    is given again, so a repeat, or a sign-in you gave up, leaves no spare one.
    """
    del client
    parts = context.own.get(ConnectorParts)
    offer = offer_named(params.service)
    if offer is None:
        return refusal(
            "no_such", f"Lamplighter offers no app named {escaped(params.service)}."
        )
    rows = rows_read(parts)
    if isinstance(rows, Refusal):
        return rows
    unused = _never_used(parts, rows, offer.service)
    if unused is not None:
        return Unchanged(ConnectorAddReturns(server=unused, at_pos=0))
    taken = {row.id for row in rows} | ids_with_a_file(parts.own_dir)
    server = next_id(offer.service, taken)
    return Plan(way=Written(_added(parts, rows, offer, server)), state=server)


async def connector_change(
    context: LinkContext, params: ConnectorChangeParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a new name or mark for an account, its use, or making it the main one."""
    parts = context.own.get(ConnectorParts)
    files = parts.files_of(params.server)
    if isinstance(files, Refusal):
        return files
    rows = rows_read(parts)
    if isinstance(rows, Refusal):
        return rows
    if params.name is not None:
        rows = with_name(rows, parts, params.server, params.name)
        if isinstance(rows, Refusal):
            return rows
    before, use = files.account, params.use or files.account.use
    if params.main and use != "fits":
        return refusal(
            "bad_request", "The main account is one that's used when it fits."
        )
    chosen = with_a_main(
        tuple(
            replace(
                _with_mark(row, params),
                use=use if row.id == before.id else row.use,
                main=row.id == before.id
                if params.main and row.service == before.service
                else row.main,
            )
            for row in rows
        )
    )
    after = row_named(chosen, before.id)
    assert after is not None, "an account with files has a row"
    was = {
        "name": before.name,
        "use": before.use,
        "main": before.main,
        "symbol": before.symbol,
        "colour": before.colour,
    }
    now = {
        "name": after.name or before.name,
        "use": after.use,
        "main": after.main,
        "symbol": after.symbol,
        "colour": after.colour,
    }
    changed = [field for field in was if was[field] != now[field]]

    async def write() -> object:
        write_rows(parts.store_dir, chosen)
        # No run is told an account's mark, and building the connectors again
        # would cut a call that one is making.
        if not {"symbol", "colour"}.issuperset(changed):
            await parts.changed()
        change = ThingChange(
            thing=ThingName("account", before.id),
            what="changed",
            at=utc_text(context.clock.now()),
            by=ByYou(client),
            before={field: was[field] for field in changed},
            after={field: now[field] for field in changed},
        )
        return Saved(
            ActChange(changes=(change,) if changed else ()),
            ConnectorChangeReturns(at_pos=0),
        )

    return Plan(
        way=Written(write),
        state=repr(before),
        differences=tuple(
            Difference(field, was[field], now[field]) for field in changed
        ),
        statement=(
            marked(f"Let Lamplighter use {before.called} {_WHEN[use]}?", "harness"),
        ),
    )


def _with_mark(row: AccountRow, params: ConnectorChangeParams) -> AccountRow:
    # The row with the mark you picked, when it is the account you named.
    if row.id != params.server:
        return row
    # The letter is what an account has with no picture picked.
    picked = None if params.symbol == "letter" else params.symbol
    return replace(
        row,
        symbol=row.symbol if params.symbol is None else picked,
        colour=params.colour or row.colour,
    )


async def connector_remove(
    context: LinkContext, params: ConnectorRemoveParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan signing an account out, dropping its approval and setting its file aside.

    It is signed out first, so one the Keychain refuses is still whole. Then it
    is marked as gone: whatever a kill leaves after that is of no account.
    """
    parts = context.own.get(ConnectorParts)
    files = parts.files_of(params.server)
    if isinstance(files, Refusal):
        rows = rows_read(parts)
        gone = isinstance(rows, tuple) and any(
            row.id == params.server and row.removed for row in rows
        )
        # A repeat after a kill, whose rest was done as the service started.
        return Unchanged(ConnectorRemoveReturns(at_pos=0)) if gone else files
    account = files.account

    async def write() -> object:
        # No sign-in to it may be saved between the sign-out and its going.
        held = await take_file_lock(
            accounts_folder(parts.store_dir), ALL_ACCOUNTS, context.clock, "connectors"
        )
        if isinstance(held, Failure):
            return refusal("bad_request", escaped(held.message))
        try:
            refused = await _gone(parts, account.id)
        finally:
            release_file_lock(held)
        if refused is not None:
            return refused
        parts.forget(account.id)
        await parts.changed()
        change = ThingChange(
            thing=ThingName("account", account.id),
            # A disconnected account never comes back, so its names go at once.
            what="emptied",
            at=utc_text(context.clock.now()),
            by=ByYou(client),
            before={"name": account.name},
            after=None,
        )
        return Saved(ActChange(changes=(change,)), ConnectorRemoveReturns(at_pos=0))

    return Plan(way=Written(write), state=account.id)


def rows_read(parts: ConnectorParts) -> Rows | Refusal:
    """Give the row of each account, or the refusal of an act that would lose them."""
    rows = account_rows(parts.own_dir, parts.store_dir, parts.sources.limits)
    return refusal("bad_request", rows) if isinstance(rows, str) else rows


def with_name(
    rows: Rows, parts: ConnectorParts, server: str, typed: str
) -> Rows | Refusal:
    """Give the rows with an account's new name, or refuse one it may not have.

    No two accounts of an app are called the same, however it is written, since
    a chat tells them apart by it.
    """
    name = name_given(typed)
    if name is None or len(name) > _MOST_NAME_CHARS or _has_unseen(name):
        return refusal(
            "bad_request",
            f"An account's name has 1 to {_MOST_NAME_CHARS} characters, on one line.",
        )
    shown = {files.server: files.account for files in parts.accounts()}
    own = shown.get(server)
    for other in shown.values():
        same_app = own is not None and other.service == own.service
        if other.id != server and same_app and _as_read(other.name) == _as_read(name):
            return refusal(
                "name_taken", f"Another {other.title} account is called {name}."
            )
    return tuple(replace(row, name=name) if row.id == server else row for row in rows)


def _has_unseen(name: str) -> bool:
    # Such as a zero-width space, or a mark that turns the text around.
    return any(unicodedata.category(each) == "Cf" for each in name)


def _as_read(name: str) -> str:
    return unicodedata.normalize("NFKC", name).casefold()


def _never_used(parts: ConnectorParts, rows: Rows, service: str) -> str | None:
    # An account of the app you added and got no further with.
    files = server_names(parts.own_dir)
    return next(
        (
            row.id
            for row in rows
            if row.service == service
            and not row.removed
            and row.id in files
            and not copy_path(parts.store_dir, row.id).exists()
            and not who_path(parts.store_dir, row.id).exists()
        ),
        None,
    )


def _added(
    parts: ConnectorParts, rows: Rows, offer: Offer, server: str
) -> Callable[[], Awaitable[object]]:
    async def write() -> object:
        # The row goes first, so an id is never given twice. One left without
        # its file by a kill is an account that is not there.
        new = AccountRow(server, offer.service)
        write_rows(parts.store_dir, with_a_main((*rows, new)))
        # What is kept under this id is of a file you deleted by hand.
        drop_approval(parts.store_dir, server)
        who_path(parts.store_dir, server).unlink(missing_ok=True)
        add_mapping(parts.own_dir, server, offered_bytes(offer))
        parts.forget(server)
        return ConnectorAddReturns(server=server, at_pos=0)

    return write


async def _gone(parts: ConnectorParts, server: str) -> Refusal | None:
    files = parts.files_of(server)
    rows = rows_read(parts)
    if isinstance(files, Refusal):
        return files
    if isinstance(rows, Refusal):
        return rows
    refused = await parts.sign_out(files)
    if refused is not None:
        return refused
    left = tuple(
        # Its last name stays, for what you look up of it later.
        replace(row, removed=True, main=False, name=files.account.name)
        if row.id == server
        else row
        for row in rows
    )
    write_rows(parts.store_dir, with_a_main(left))
    clear_account(parts.own_dir, parts.store_dir, server)
    return None


ACTS: Mapping[str, ActRow] = {
    "connector.add": ActRow(handler=connector_add),
    "connector.change": ActRow(handler=connector_change),
    "connector.remove": ActRow(handler=connector_remove),
}
