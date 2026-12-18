"""The enrolled keys, kept in memory for tests. A KeyFile."""

from lamplighter.ports import EnrolledKey, Failure


class InMemoryKeyFile:
    """Holds the enrolled keys of one test. Satisfies KeyFile.

    `fail` makes every read and write give the failure, as a broken drive
    would.
    """

    def __init__(self, keys: tuple[EnrolledKey, ...] = ()) -> None:
        """Start with `keys`."""
        self.keys = keys
        self.fail: Failure | None = None

    async def read(self) -> tuple[EnrolledKey, ...] | Failure:
        """Give every enrolled key."""
        return self.keys if self.fail is None else self.fail

    async def write(self, keys: tuple[EnrolledKey, ...]) -> Failure | None:
        """Keep exactly `keys`."""
        if self.fail is not None:
            return self.fail
        self.keys = keys
        return None
