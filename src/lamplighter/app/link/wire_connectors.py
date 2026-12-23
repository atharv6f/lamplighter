"""What the capability `connectors` is given: your folder, the store, the sign-ins."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from lamplighter.adapters.broker import SavedSignIn, SignInWritten
from lamplighter.app.connector_file import FileLimits
from lamplighter.app.connector_review import LinkFor, NotListed
from lamplighter.app.link.connector_shown import (
    ServerFiles,
    copy_definitions,
    same_as_approved,
)
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import CredentialBroker, Failure, JsonObject
from lamplighter.ports.owner_records import ConnectorState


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


@dataclass(frozen=True)
class LiveRead:
    """A server's live tools as last read: its revision, the ones used, and when."""

    revision: str
    definitions: Mapping[str, JsonObject]
    read_at: datetime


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
    what the server says later. `called` holds the state the last call
    found when the server did not list its tools: `down`, or
    `sign_in_needed`. `changed()` builds the service's connectors again
    after an act changed one, for the runs that start from then on.
    """

    own_dir: str
    store_dir: str
    sources: ConnectorSources
    sign_ins: SignInsHeld
    live: dict[str, LiveRead]
    called: dict[str, ConnectorState]
    changed: Callable[[], Awaitable[None]]

    def hold(self, server: str, found: LiveRead | NotListed | None) -> None:
        """Hold what the last call to a server found, in place of what was held.

        None is a server that could not be called, as its file does not
        read, so nothing found before still stands.
        """
        self.live.pop(server, None)
        self.called.pop(server, None)
        if isinstance(found, LiveRead):
            self.live[server] = found
        elif isinstance(found, NotListed):
            asked = found.sign_in_needed
            self.called[server] = "sign_in_needed" if asked else "down"

    def forget(self, server: str) -> None:
        """Drop all that is held of a server, whose file came or went."""
        self.live.pop(server, None)
        self.called.pop(server, None)
        self.sign_ins.forget(server)

    def definitions(self, files: ServerFiles) -> Mapping[str, JsonObject]:
        """Give the definitions the tools are shown with: last read, else approved."""
        kept = self.live.get(files.server)
        return copy_definitions(files) if kept is None else kept.definitions

    def changed_by_server(self, files: ServerFiles) -> datetime | None:
        """Give when a read last found the tools not as you approved them, else None.

        None too where nothing was read since the start, or nothing is
        approved: there is then nothing to compare.
        """
        kept = self.live.get(files.server)
        if kept is None or same_as_approved(files, kept.definitions):
            return None
        return kept.read_at


def wire_connectors(sources: WireSources) -> ConnectorParts | None:
    """Give the parts on the sources `app/main.py` built, or None with none.

    The reader gets them too, with no service to build again: it refuses
    every act.
    """
    built = sources.built.find(ConnectorSources)
    if built is None:
        return None
    config, service = sources.config, sources.service
    return ConnectorParts(
        config.context.own_dir,
        config.store.dir,
        built,
        SignInsHeld(built.brokers),
        {},
        {},
        _nothing_built if service is None else service.connectors_changed,
    )


async def _nothing_built() -> None:
    # The reader has no connectors to build.
    return None
