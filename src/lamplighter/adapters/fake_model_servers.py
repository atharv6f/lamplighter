"""Model servers a test says are there. A ModelServers for tests."""

from collections.abc import Sequence

from lamplighter.ports import FoundServer


class FakeModelServers:
    """Gives the servers in `there`, which a test may change. Satisfies ModelServers."""

    def __init__(self, there: Sequence[FoundServer]) -> None:
        """Start with the servers in `there`."""
        self.there = tuple(there)

    async def look(self) -> tuple[FoundServer, ...]:
        """Give each server there now."""
        return self.there
