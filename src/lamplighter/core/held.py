"""A value that a change of a setting replaces while the service runs.

A part that reads a setting keeps the holder, not the value, and reads it
at each use. So a change you make is taken up at once, with no restart,
and a part never keeps a copy that goes stale.
"""


class Held[T]:
    """Holds one value: `get` gives it now, and `put` replaces it.

    The service runs on one event loop, so a `get` never sees half a `put`.
    """

    def __init__(self, value: T) -> None:
        """Hold `value` until the first `put`."""
        self._value = value

    def get(self) -> T:
        """Give the value now."""
        return self._value

    def put(self, value: T) -> None:
        """Replace the value, for every later `get`."""
        self._value = value
