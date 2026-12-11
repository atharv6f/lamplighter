"""The links the laws run against, each with a world a test can move.

Every law takes the `link_under_test` fixture and runs once for each entry of
`LINKS`. A law moves the world only through `World`, which each link
implements its own way: the fake sets a value, the real link drives the
service's own parts.
"""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.owner_link import NewConnection
from tests.owner_link.fake import FakeService


class World(Protocol):
    """The ways a law can make the service's world change."""

    def jobs_file_broke(self, problem: str) -> None:
        """The jobs file failed to load, for the reason given."""
        ...


@dataclass(frozen=True, slots=True)
class LinkUnderTest:
    """A way to open connections to one link, and the world behind it."""

    connect: NewConnection
    world: World


def fake_link() -> LinkUnderTest:
    """Give the in-memory fake."""
    service = FakeService()
    return LinkUnderTest(connect=service.connect, world=service.world)


LINKS = {"fake": fake_link}
