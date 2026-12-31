"""What the capability `connectors` is given: your folder, the store, the sign-ins."""

import functools
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from lamplighter.adapters.broker import SavedSignIn, SignInWritten
from lamplighter.app.chat import Connectors
from lamplighter.app.connector_changed import LiveRead, keep_changed, read_changed
from lamplighter.app.connector_file import FileLimits, MappingFile, server_names
from lamplighter.app.connector_review import LinkFor, NotListed
from lamplighter.app.link.account_files import ServerFiles, folder_files, named_files
from lamplighter.app.link.connector_shown import (
    copy_definitions,
    same_as_approved,
    tool_records,
)
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.policy_settings import read_policy
from lamplighter.core import GrantedSet, Rule, escaped
from lamplighter.ports import (
    CredentialBroker,
    Failure,
    JsonObject,
    is_account_id,
    rollout_state,
)
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import ConnectorState, ConnectorTool


class FolderBroker(CredentialBroker, Protocol):
    """The sign-ins of every server of your folder, as its files are now."""

    async def sign_out(self, server: str) -> SignInWritten | Failure:
        """Remove the sign-in of a server whose file reads, and end its grant."""
        ...

    async def sign_out_unread(self, server: str) -> SignInWritten | Failure:
        """Remove the sign-in of a server whose file does not read."""
        ...

    async def saved_sign_in(self, server: str) -> SavedSignIn | Failure:
        """Give when the server's saved sign-in was made and ends, or why not.

        It reads the Keychain only. A server with no sign-in saved is
        `needs_user`.
        """
        ...


@dataclass(frozen=True)
class ConnectorSources:
    """What `app/main.py` builds for the connectors' calls.

    `brokers()` gives a broker of your folder as its files are now, with
    its web client closed when the block ends: a file added since the
    start has a sign-in too. `link_for` gives a link that only lists a
    server's live tools. `limits` are what each file is read under.
    """

    brokers: Callable[[], AbstractAsyncContextManager[FolderBroker]]
    link_for: LinkFor
    limits: FileLimits


# A server's sign-in: when it was made and ends, why that is not known, or
# None for a server that needs none.
type SignInFound = SavedSignIn | Failure | None


class SignInsHeld:
    """Each server's sign-in, read once from the Keychain and then held.

    Each read starts the Keychain's program, so a server's is read the
    first time it is asked for and again only after a call changes or
    checks it. A sign-in made at the Mac with `connectors sign-in` shows
    once `connector.check` is called, or the service starts again. A read
    that fails for a reason other than no sign-in is given but not held,
    so the next ask reads again.
    """

    def __init__(
        self, brokers: Callable[[], AbstractAsyncContextManager[FolderBroker]]
    ) -> None:
        """Read through a broker of `brokers`, holding nothing yet."""
        self._brokers = brokers
        self._held: dict[str, SignInFound] = {}

    async def of(self, servers: Sequence[str]) -> Mapping[str, SignInFound]:
        """Give each server's sign-in, by its name."""
        held = self._held
        found: dict[str, SignInFound] = {
            server: held[server] for server in servers if server in held
        }
        missing = [server for server in servers if server not in held]
        if not missing:
            return found
        async with self._brokers() as broker:
            for server in missing:
                sign_in = await broker.saved_sign_in(server)
                found[server] = sign_in
                self.hold(server, sign_in)
        return found

    def hold(self, server: str, sign_in: SignInFound) -> None:
        """Hold a sign-in read from the Keychain, unless the read itself failed.

        That there is none saved is held too, as it is known.
        """
        if isinstance(sign_in, Failure) and sign_in.kind != "needs_user":
            self.forget(server)
        else:
            self._held[server] = sign_in

    def forget(self, server: str) -> None:
        """Drop the sign-in held, so the next ask reads it again."""
        self._held.pop(server, None)


@dataclass(frozen=True)
class ConnectorParts:
    """Your connectors folder, the store, and what the service holds of them.

    `live` holds each server's live tools as the last call to it read
    them, until its next call: an approval writes what was shown, never
    what the server says later. `keep` saves the ones not as approved, or
    None when they are, so the next start holds them too. `called` holds
    the state the last call found when the server did not list its tools:
    `down`, or `sign_in_needed`. `changed()` builds the service's
    connectors again after an act changed one, for the runs that start
    from then on. `sign_in_seen()` has the runs that wait for a sign-in look
    for it at once. `rules()` gives your rules as the config in use has them,
    since they and your answers together say what asks. `given()` are the tools a
    run that starts now may be given, by account, with none of an account that is
    held back.
    """

    own_dir: str
    store_dir: str
    sources: ConnectorSources
    sign_ins: SignInsHeld
    live: dict[str, LiveRead]
    called: dict[str, ConnectorState]
    keep: Callable[[str, LiveRead | None], None]
    changed: Callable[[], Awaitable[None]]
    sign_in_seen: Callable[[], None]
    rules: Callable[[], Awaitable[tuple[Rule, ...] | Failure]]
    given: Callable[[], tuple[GrantedSet, ...]]

    def accounts(self) -> tuple[ServerFiles, ...]:
        """Read the files of each account you have."""
        return folder_files(self.own_dir, self.store_dir, self.sources.limits)

    def files_of(self, server: str) -> ServerFiles | Refusal:
        """Read the files of the account a call names, or refuse one you don't have."""
        return named_files(self.own_dir, self.store_dir, server, self.sources.limits)

    async def tools(
        self, files: ServerFiles, live: Mapping[str, JsonObject] | None
    ) -> tuple[ConnectorTool, ...] | Failure:
        """Give an account's tools as shown, told against its live list, if any."""
        rules = await self.rules()
        if isinstance(rules, Failure):
            return rules
        return tool_records(files, live, self.sources.limits, rules)

    def hold(self, files: ServerFiles, found: LiveRead | NotListed | None) -> None:
        """Hold what the last call to a server found, in place of what was held.

        None is a server that could not be called, as its file does not
        read, so nothing found before still stands. What is kept for the
        next start goes only when the tools are read again: a server that
        does not answer has not put a changed tool back.
        """
        server = files.server
        self.live.pop(server, None)
        self.called.pop(server, None)
        if isinstance(found, LiveRead):
            self.live[server] = found
            same = same_as_approved(files, found.definitions)
            self.keep(server, None if same else found)
        elif isinstance(found, NotListed):
            asked = found.sign_in_needed
            self.called[server] = "sign_in_needed" if asked else "down"

    def forget(self, server: str) -> None:
        """Drop all that is held of a server, whose file came or went."""
        self.live.pop(server, None)
        self.called.pop(server, None)
        self.sign_ins.forget(server)

    async def sign_out(self, files: ServerFiles) -> Refusal | None:
        """Remove an account's sign-in from the Keychain, or say why it is still there.

        One whose file does not read is signed out too.
        """
        async with self.sources.brokers() as broker:
            if isinstance(files.mapping, MappingFile):
                written = await broker.sign_out(files.server)
            else:
                written = await broker.sign_out_unread(files.server)
        # Read again whatever the removal gave, so the list shows what is
        # kept. A server found down before is now first of all signed out.
        self.sign_ins.forget(files.server)
        self.called.pop(files.server, None)
        if isinstance(written, Failure):
            return refusal("bad_request", escaped(written.message))
        return None

    def definitions(self, files: ServerFiles) -> Mapping[str, JsonObject]:
        """Give the definitions the tools are shown with: last read, else approved."""
        kept = self.live.get(files.server)
        return copy_definitions(files) if kept is None else kept.definitions

    def changed_by_server(self, files: ServerFiles) -> datetime | None:
        """Give when a read last found the tools not as you approved them, else None.

        None too where no read is held, or nothing is approved: there is
        then nothing to compare.
        """
        kept = self.live.get(files.server)
        if kept is None or same_as_approved(files, kept.definitions):
            return None
        return kept.read_at


def wire_connectors(sources: WireSources) -> ConnectorParts | None:
    """Give the parts on the sources `app/main.py` built, or None with none.

    The reader gets them too, with no service to build again: it refuses
    every act, and writes nothing to the store.
    """
    built = sources.built.find(ConnectorSources)
    if built is None:
        return None
    config, service = sources.config, sources.service
    own_dir, store_dir = config.context.own_dir, config.store.dir
    return ConnectorParts(
        own_dir,
        store_dir,
        built,
        SignInsHeld(built.brokers),
        changed_before(own_dir, store_dir),
        {},
        _nothing_kept
        if service is None
        else functools.partial(keep_changed, store_dir),
        _nothing_built if service is None else service.connectors_changed,
        _nothing_waits if service is None else service.sign_in_seen,
        functools.partial(_rules_in_use, sources),
        _none_given
        if service is None
        else functools.partial(_given_now, service.connectors),
    )


async def _rules_in_use(sources: WireSources) -> tuple[Rule, ...] | Failure:
    # Before any config was put in use, a chat runs on the settings read at start.
    rows = await sources.rollout.rows()
    if isinstance(rows, Failure):
        return rows
    active = rollout_state(rows).active
    if active is None:
        return tuple(sources.config.policy.rules)
    record = await sources.configs.get(active)
    if isinstance(record, Failure):
        return record
    settings = record["settings"]
    assert isinstance(settings, dict), "a stored config was read when it was saved"
    return tuple(read_policy(settings["policy"]).rules)


def _given_now(connectors: Callable[[], Connectors]) -> tuple[GrantedSet, ...]:
    now = connectors()
    held = now.held_back.servers()
    return tuple(each for each in now.sets if each.server not in held)


def _none_given() -> tuple[GrantedSet, ...]:
    # The reader starts no run.
    return ()


def changed_before(own_dir: str, store_dir: str) -> dict[str, LiveRead]:
    """Give each server's tools found changed before this start, by its name."""
    names = [name for name in server_names(own_dir) if is_account_id(name)]
    kept = {name: read_changed(store_dir, name) for name in names}
    return {name: read for name, read in kept.items() if read is not None}


def _nothing_kept(server: str, read: LiveRead | None) -> None:
    del server, read


def _nothing_waits() -> None:
    # The reader carries no run on.
    return None


async def _nothing_built() -> None:
    # The reader has no connectors to build.
    return None
