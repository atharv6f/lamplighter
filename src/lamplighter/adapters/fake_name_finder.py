"""People a test names. A NameFinder for tests."""

from collections.abc import Sequence

from lamplighter.ports import Failure


class FakeNameFinder:
    """Finds the names it was given, and no other. Satisfies NameFinder.

    While `failure` is set, every call gives it. `read` lists each passage
    it was given.
    """

    def __init__(self, *people: str) -> None:
        """Hold the names of the people it knows."""
        self._people = people
        self.failure: Failure | None = None
        self.read: list[str] = []

    async def people_in(self, passages: Sequence[str]) -> tuple[str, ...] | Failure:
        """Note the passages, then give the known names in them or the failure."""
        self.read += passages
        if self.failure is not None:
            return self.failure
        return tuple(
            name for passage in passages for name in self._people if name in passage
        )
