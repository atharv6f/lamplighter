"""The `connectors` commands of sign-ins and state: sign-in, sign-out, list, check.

Sign-in is where you type a token or answer a browser, so it is a
terminal command only. Every line a server, a service or a file gave is
escaped before it is shown, so none can move the cursor.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import timedelta

from lamplighter.adapters.broker import (
    Item,
    OAuthBroker,
    ServerSignIn,
    SignInParts,
    last_day,
    oauth_sign_in,
    typed_item,
)
from lamplighter.adapters.github_account import TokenOwner
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.adapters.sign_in_lock import release_file_lock, take_file_lock
from lamplighter.app.account_who import (
    ALL_ACCOUNTS,
    accounts_folder,
    write_who,
)
from lamplighter.app.connector_approval import copy_path, read_connector
from lamplighter.app.connector_changed import changed_line
from lamplighter.app.connector_file import (
    FileLimits,
    MappingFile,
    mapping_bytes,
    read_mapping,
    server_names,
)
from lamplighter.app.connector_review import LinkFor, listed_tools
from lamplighter.app.right_account import not_there, not_this_account
from lamplighter.core import escaped
from lamplighter.ports import (
    Clock,
    ConnectorServer,
    Failure,
    HttpServer,
    OAuthSignIn,
    Secret,
    ServerTransport,
    StaticSignIn,
    is_account_id,
    same_person,
)

# `connectors check` asks each sign-in to hold this long, the day a job
# set up now could run in.
CHECK_AHEAD = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class ConnectorParts:
    """What the commands need. `app/main.py` builds these.

    `link_for` is as for a review. `read_hidden(prompt)` reads a line with
    nothing shown. `on_new_secret` is told of a token you type before it is
    first sent. `token_owner` gives whose token it is and the day it ends,
    when its server's service says, and None for any other server. `say`
    prints one line. `refusals` gets the fixed reason and the line of each
    failure of a sign-in, for the app's JSON form.
    """

    own_dir: str
    store_dir: str
    limits: FileLimits
    broker: OAuthBroker
    sign_in: SignInParts
    link_for: LinkFor
    read_hidden: Callable[[str], str]
    on_new_secret: Callable[[Secret], None]
    token_owner: Callable[
        [ServerTransport, Secret], Awaitable[TokenOwner | Failure | None]
    ]
    clock: Clock
    say: Callable[[str], None]
    refusals: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])


@dataclass(frozen=True, slots=True)
class FolderServers:
    """The servers of your connectors folder: how each whose file reads is reached.

    `unread` names the servers whose files do not read now.
    """

    signed: dict[str, ServerSignIn]
    unread: tuple[str, ...]


def folder_servers(own_dir: str, limits: FileLimits) -> FolderServers:
    """Read each file of your connectors folder for what the broker needs."""
    signed: dict[str, ServerSignIn] = {}
    unread: list[str] = []
    for server in server_names(own_dir):
        # A file not named as a server is never read, and no sign-in of it
        # can be saved.
        if not is_account_id(server):
            continue
        mapping = _read(own_dir, server, limits)
        if isinstance(mapping, str):
            unread.append(server)
        else:
            signed[server] = ServerSignIn(mapping.transport, mapping.sign_in)
    return FolderServers(signed, tuple(unread))


async def sign_in_command(
    server: str, ask_anew: bool, parts: ConnectorParts, key_of: str | None = None
) -> int:
    """Sign in to a server, save the sign-in, and list its tools with it.

    `ask_anew` takes a new client, in place of one kept from an earlier
    sign-in. `key_of` is another account of yours whose client this one uses,
    and then the same person must sign in. Only the file's first three checks
    are needed, so a server whose tools need a token can be signed in to
    before its first review.
    """
    mapping = _read(parts.own_dir, server, parts.limits)
    if isinstance(mapping, str):
        # A name with no file names nothing; a file that does not read is
        # one to fix.
        known = server in server_names(parts.own_dir)
        return _refused(mapping, "bad_request" if known else "no_such", parts)
    sign_in, transport = mapping.sign_in, mapping.transport
    if isinstance(sign_in, OAuthSignIn):
        # The file's check allows OAuth over HTTP only.
        assert isinstance(transport, HttpServer), "an OAuth server is reached by HTTP"
        return await _oauth_sign_in(
            mapping, (sign_in, transport), ask_anew, key_of, parts
        )
    if isinstance(sign_in, StaticSignIn):
        return await _typed_sign_in(mapping, sign_in, parts)
    return _refused(f"{server} has no sign-in.", "bad_request", parts)


async def sign_out_command(server: str, parts: ConnectorParts) -> int:
    """Remove a server's sign-in, and end its grant where no other server shares it.

    A server whose file is gone or does not read is signed out too, so a
    removed connector's sign-in can still leave the Keychain.
    """
    if not is_account_id(server):
        parts.say(f"{escaped(server)} is not a server's name.")
        return 1
    mapping = _read(parts.own_dir, server, parts.limits)
    if isinstance(mapping, str):
        parts.say(mapping)
        written = await parts.broker.sign_out_unread(server)
    else:
        written = await parts.broker.sign_out(server)
    if isinstance(written, Failure):
        parts.say(escaped(written.message))
        return 1
    if written.note is not None:
        parts.say(escaped(written.note))
    parts.say(f"Signed out of {server}.")
    return 0


async def list_command(parts: ConnectorParts) -> int:
    """Print one line for each server file: its state, its sets and its rows."""
    servers = server_names(parts.own_dir)
    if not servers:
        parts.say("There are no files in your connectors folder.")
        return 0
    for server in servers:
        parts.say(await _listed_line(server, parts))
    return 0


async def check_command(parts: ConnectorParts) -> int:
    """Check each server's file, copy, sign-in and live tools, one line each.

    Nothing is sent but a listing of the tools and a refresh.
    """
    servers = server_names(parts.own_dir)
    if not servers:
        parts.say("There are no files in your connectors folder.")
        return 0
    lines = [await _checked_line(server, parts) for server in servers]
    for _, line in lines:
        parts.say(line)
    return 0 if all(ok for ok, _ in lines) else 1


def _read(own_dir: str, server: str, limits: FileLimits) -> MappingFile | str:
    text = mapping_bytes(own_dir, server)
    if isinstance(text, str):
        return text
    return read_mapping(server, text, limits)


async def _oauth_sign_in(
    mapping: MappingFile,
    record: tuple[OAuthSignIn, HttpServer],
    ask_anew: bool,
    key_of: str | None,
    parts: ConnectorParts,
) -> int:
    server = mapping.server
    sign_in, transport = record
    known = await parts.broker.known_client(server, key_of)
    item = await oauth_sign_in(
        server, transport, sign_in, known, ask_anew, parts.sign_in
    )
    if isinstance(item, Failure):
        return _refused(escaped(item.message), "not_signed_in", parts)
    unsaved = await _saved_as_theirs(server, item, key_of, parts)
    if unsaved is not None:
        return unsaved
    token = await parts.broker.token(server)
    if isinstance(token, Failure):
        return _refused(escaped(token.message), "not_saved", parts)
    refused = await _not_listed_with(mapping, token, parts)
    if refused is not None:
        return _refused(refused, "not_signed_in", parts)
    parts.say(f"Signed in to {server}.")
    return 0


async def _typed_sign_in(
    mapping: MappingFile, sign_in: StaticSignIn, parts: ConnectorParts
) -> int:
    server = mapping.server
    token = Secret(f"connector_{server}_token", parts.read_hidden("Token: ").strip())
    parts.on_new_secret(token)
    item = typed_item(server, (sign_in, mapping.transport), token, parts.clock.now())
    if isinstance(item, str):
        return _refused(item, "bad_request", parts)
    # A typed token is tried before it is saved, so one the server refuses
    # never replaces the one that works.
    refused = await _not_listed_with(mapping, token, parts)
    if refused is not None:
        return _refused(f"{refused} Nothing was saved.", "not_signed_in", parts)
    if not await _refused_without(mapping, parts):
        parts.say(
            f"{server} lists its tools with no token too, so this one could not"
            " be tried. Its first call will show whether it works."
        )
    # Asked only once the token works, so a mistyped one is sent nowhere else.
    owner = await parts.token_owner(mapping.transport, token)
    if isinstance(owner, Failure):
        line = f"{escaped(owner.message)} Nothing was saved."
        return _refused(line, "not_signed_in", parts)
    if owner is not None:
        ends = None if owner.ends is None else owner.ends.isoformat()
        item = replace(item, expires_on=ends, who=owner.who)
    unsaved = await _saved_as_theirs(server, item, None, parts)
    if unsaved is not None:
        return unsaved
    parts.say(f"Signed in to {server}.")
    return 0


async def _saved_as_theirs(
    server: str, item: Item, key_of: str | None, parts: ConnectorParts
) -> int | None:
    """Save a sign-in of the right account; give the command's end when it is not.

    One lock of all accounts is held from the check to the save, so two
    sign-ins cannot both find a person not connected yet.
    """
    held = await take_file_lock(
        accounts_folder(parts.store_dir), ALL_ACCOUNTS, parts.clock, "connectors"
    )
    if isinstance(held, Failure):
        return _refused(escaped(held.message), "not_saved", parts)
    try:
        wrong = await _wrong_account(server, item, key_of, parts)
        if wrong is not None:
            return _refused(wrong, "wrong_account", parts)
        written = await parts.broker.save_sign_in(server, item)
        if isinstance(written, Failure):
            line = f"The sign-in was not saved: {escaped(written.message)}"
            return _refused(line, "not_saved", parts)
        if item.who is not None:
            write_who(parts.store_dir, server, item.who)
    finally:
        release_file_lock(held)
    if written.note is not None:
        parts.say(escaped(written.note))
    return None


async def _wrong_account(
    server: str, item: Item, key_of: str | None, parts: ConnectorParts
) -> str | None:
    folder = (parts.own_dir, parts.store_dir, parts.limits)
    if item.who is None:
        # A server you added yourself says nobody's name.
        there = not_there(server, folder)
        return there if isinstance(there, str) else None
    if key_of is not None:
        theirs = await parts.broker.saved_sign_in(key_of)
        if isinstance(theirs, Failure) or theirs.who is None:
            return f"It isn't known whose account {escaped(key_of)} is."
        if not same_person(theirs.who, item.who):
            return (
                f"That's {escaped(item.who.shown)}, and the key is of"
                f" {escaped(theirs.who.shown)}. Nothing was saved. Sign in with that"
                " one, or make a key for this one."
            )
    return await not_this_account(server, item.who, folder, parts.broker)


def _refused(line: str, reason: str, parts: ConnectorParts) -> int:
    parts.say(line)
    parts.refusals.append((reason, line))
    return 1


async def _not_listed_with(
    mapping: MappingFile, token: Secret, parts: ConnectorParts
) -> str | None:
    """List the server's tools with a new token, and say why not when they are not."""
    server = mapping.server
    link = parts.link_for(
        server, mapping.transport, mapping.sign_in, {}, mapping.confirm
    )
    live = await listed_tools(link, mapping, token)
    if isinstance(live, SessionFailure) and live.kind == "sign_in_needed":
        return f"{server} refused the new sign-in. Sign in again."
    if isinstance(live, SessionFailure):
        return f"{server} could not list its tools: {escaped(live.message)}"
    if isinstance(live, str):
        return live
    return None


async def _refused_without(mapping: MappingFile, parts: ConnectorParts) -> bool:
    """Say whether the server refuses a listing with no token.

    Only then does a listing with a token show the token works. A local
    server is given its token in its environment and never refuses a
    listing, so it is not asked.
    """
    if not isinstance(mapping.transport, HttpServer):
        return False
    link = parts.link_for(
        mapping.server, mapping.transport, mapping.sign_in, {}, mapping.confirm
    )
    live = await listed_tools(link, mapping, None)
    return isinstance(live, SessionFailure) and live.kind == "sign_in_needed"


async def _listed_line(server: str, parts: ConnectorParts) -> str:
    if not is_account_id(server):
        return f"{escaped(server)}: not a server's name, so the file is never read"
    mapping = _read(parts.own_dir, server, parts.limits)
    if isinstance(mapping, str):
        return f"{server}: held back: {mapping}"
    counts = f"{len(mapping.sets)} sets, {len(mapping.rows)} rows"
    record = read_connector(parts.own_dir, parts.store_dir, server, parts.limits)
    if not copy_path(parts.store_dir, server).is_file():
        state = "not reviewed"
    elif isinstance(record, str):
        state = f"held back: {record}"
    else:
        changed = changed_line(parts.store_dir, record)
        state = "ready" if changed is None else f"held back: {changed}"
    if mapping.sign_in.kind == "none":
        return f"{server}: {state}; {counts}"
    saved = await parts.broker.saved_sign_in(server)
    if isinstance(saved, Failure) and saved.kind == "needs_user":
        # Approved tools are of no use until you sign in, so it isn't ready.
        waits = "needs a sign-in" if state == "ready" else f"{state}, no sign-in"
        return f"{server}: {waits}; {counts}"
    if isinstance(saved, Failure):
        said = escaped(saved.message)
        return f"{server}: {state}, sign-in not read: {said}; {counts}"
    if saved.ends is None:
        return f"{server}: {state}, signed in; {counts}"
    return f"{server}: {state}, sign-in ends {last_day(saved.ends)}; {counts}"


async def _checked_line(server: str, parts: ConnectorParts) -> tuple[bool, str]:
    if not is_account_id(server):
        return False, f"{escaped(server)}: not a server's name"
    record = read_connector(parts.own_dir, parts.store_dir, server, parts.limits)
    if isinstance(record, str):
        return False, f"{server}: {record}"
    token: Secret | None = None
    said = "no sign-in"
    if record.sign_in.kind != "none":
        report = await parts.broker.ensure_fresh(
            server, parts.clock.now() + CHECK_AHEAD
        )
        said = escaped(report.message)
        if report.state in ("needs_user", "unavailable"):
            return False, f"{server}: {said}"
        got = await parts.broker.token(server)
        if isinstance(got, Failure):
            return False, f"{server}: {escaped(got.message)}"
        token = got
    live = await _live_matches(record, token, parts)
    if live is not None:
        return False, f"{server}: {live}"
    return True, f"{server}: ready. {said}"


async def _live_matches(
    record: ConnectorServer, token: Secret | None, parts: ConnectorParts
) -> str | None:
    """Say why the server's live tools are not the ones you approved, if so."""
    link = parts.link_for(
        record.name, record.transport, record.sign_in, record.hashes, record.confirm
    )
    try:
        async with asyncio.timeout(record.timeout_seconds):
            ready = await link.ready(token, record.timeout_seconds)
    except TimeoutError:
        return f"it did not list its tools in time ({record.timeout_seconds} s)."
    finally:
        await link.close()
    if isinstance(ready, SessionFailure | Failure):
        return escaped(ready.message)
    return None
