"""The deleted things of the tests' link: there are none, and nothing deletes any."""

from collections.abc import Set

from lamplighter.app.kept_things import KeptThings
from lamplighter.ports import DeletedThing, Failure, ThingName
from tests.loop_kit import Loop


class NothingDeleted:
    """A store with nothing deleted in it. Satisfies DeletedStore."""

    async def get(self, name: ThingName) -> DeletedThing | None | Failure:
        """Give None: this was never deleted."""
        return None

    async def kept(self) -> tuple[DeletedThing, ...] | Failure:
        """Give no deleted thing."""
        return ()

    async def blobs_of(self, name: ThingName) -> frozenset[str] | Failure:
        """Give no hash."""
        return frozenset()


def _no_files(hashes: Set[str]) -> None:
    raise AssertionError(f"the tests' link emptied files: {hashes}")


def _no_packets(session_id: str) -> bool:
    raise AssertionError(f"the tests' link emptied {session_id}")


def kept_things(loop: Loop) -> KeptThings:
    """Give the parts of a link with nothing deleted, over the loop's memory."""
    return KeptThings(
        NothingDeleted(), loop.memory, _no_files, _no_packets, lambda: True
    )
