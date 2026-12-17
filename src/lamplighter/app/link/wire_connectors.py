"""What the capability `connectors` is given: your folder, the store, the sign-ins."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from lamplighter.adapters.broker import SignInWritten
from lamplighter.app.connector_file import FileLimits
from lamplighter.app.connector_review import LinkFor
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import CredentialBroker, Failure, JsonObject


class FolderBroker(CredentialBroker, Protocol):
    """The sign-ins of every server of your folder, as its files are now."""

    async def sign_out(self, server: str) -> SignInWritten | Failure:
        """Remove the sign-in of a server whose file reads, and end its grant."""
        ...

    async def sign_out_unread(self, server: str) -> SignInWritten | Failure:
        """Remove the sign-in of a server whose file does not read."""
        ...

    async def saved_end(self, server: str) -> datetime | None | Failure:
        """Give when the server's saved sign-in ends, None for no end, or why not.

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


# When a sign-in ends: a time, None for no end, or why it is not known.
type SignInEnd = datetime | None | Failure


@dataclass(frozen=True)
class LiveRead:
    """A server's live tools as last read: its revision, and each definition used."""

    revision: str
    definitions: Mapping[str, JsonObject]


class SignInEnds:
    """When each server's sign-in ends, read once from the Keychain and then held.

    Each read starts the Keychain's program, so a server's end is read the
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
        self._held: dict[str, SignInEnd] = {}

    async def of(self, servers: Sequence[str]) -> Mapping[str, SignInEnd]:
        """Give the end of each server's sign-in, by its name."""
        held = self._held
        found = {server: held[server] for server in servers if server in held}
        missing = [server for server in servers if server not in held]
        if not missing:
            return found
        async with self._brokers() as broker:
            for server in missing:
                end = await broker.saved_end(server)
                found[server] = end
                if not isinstance(end, Failure) or end.kind == "needs_user":
                    self._held[server] = end
        return found

    def forget(self, server: str) -> None:
        """Drop the end held, so the next ask reads it again."""
        self._held.pop(server, None)


@dataclass(frozen=True)
class ConnectorParts:
    """Your connectors folder, the store, and what the service holds of them.

    `live` holds each server's live tools as `connector.get` last read
    them, until its next read: an approval writes what was shown, never
    what the server says later. `changed()` builds the service's
    connectors again after an act changed one, for the runs that start
    from then on.
    """

    own_dir: str
    store_dir: str
    sources: ConnectorSources
    ends: SignInEnds
    live: dict[str, LiveRead]
    changed: Callable[[], Awaitable[None]]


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
        SignInEnds(built.brokers),
        {},
        _nothing_built if service is None else service.connectors_changed,
    )


async def _nothing_built() -> None:
    # The reader has no connectors to build.
    return None
