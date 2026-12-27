"""The links the laws run against, each with a world a test can move.

Every law takes the `link_under_test` fixture and runs once for each entry of
`LINKS`. A law moves the world only through `World`, which each link
implements its own way: the fake sets a value, the service's link moves
the service's own parts. The fake also runs behind the socket's server and
client, so every law that goes through the port's methods also checks that
the two adapters carry the link unchanged. A law that calls `answer` reads
its request before any adapter, so the socket's own tests cover that wire.
"""

from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.ports.owner_link import NewConnection
from tests.owner_link.fake import FakeService
from tests.owner_link.served import served
from tests.owner_link.service_link import ServiceWorld, service_link


class World(Protocol):
    """The ways a law can make the service's world change."""

    def phone_stopped(self, problem: str) -> None:
        """The phone's channel takes nothing any more, for the reason given."""
        ...

    def safe_mode_began(self) -> None:
        """The service started in safe mode."""
        ...


@dataclass(frozen=True, slots=True)
class LinkUnderTest:
    """A way to open connections to one link, and the world behind it."""

    connect: NewConnection
    world: World


# Given a folder with a short path, for a socket, a link is up for the block.
type LinkMaker = Callable[[Path], AbstractContextManager[LinkUnderTest]]


@contextmanager
def fake_link(folder: Path) -> Generator[LinkUnderTest]:
    """Give the in-memory fake, called directly."""
    service = FakeService()
    yield LinkUnderTest(connect=service.connect, world=service.world)


@contextmanager
def fake_through_the_socket(folder: Path) -> Generator[LinkUnderTest]:
    """Give the fake behind the socket's server, reached by the socket's client."""
    service = FakeService()
    with served(folder, service.connect) as path:
        yield LinkUnderTest(
            connect=lambda: OwnerSocketClient(path), world=service.world
        )


@contextmanager
def the_service_s_link(folder: Path) -> Generator[LinkUnderTest]:
    """Give the link service the running service builds, called directly."""
    world = ServiceWorld()
    service = service_link(world)
    yield LinkUnderTest(connect=service.connect, world=world)


@contextmanager
def the_service_s_link_through_the_socket(folder: Path) -> Generator[LinkUnderTest]:
    """Give the link service behind the socket's server, reached by its client."""
    world = ServiceWorld()
    service = service_link(world)
    with served(folder, service.connect) as path:
        yield LinkUnderTest(connect=lambda: OwnerSocketClient(path), world=world)


LINKS: dict[str, LinkMaker] = {
    "fake": fake_link,
    "fake through the socket": fake_through_the_socket,
    "the service's link": the_service_s_link,
    "the service's link through the socket": the_service_s_link_through_the_socket,
}
