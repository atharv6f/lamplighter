"""Keeps the Mac from sleeping on power while your setting asks for it."""

from collections.abc import Callable


class StayAwake:
    """Holds the Mac awake while `wanted()` is True, and lets go once it is not.

    `start` begins holding it and gives how to stop. `look` is called when
    what `wanted` reads may have changed. Nothing here ends the hold with
    the service: `start`'s own hold ends with the process.
    """

    def __init__(
        self, start: Callable[[], Callable[[], None]], wanted: Callable[[], bool]
    ) -> None:
        """Hold nothing until the first `look`."""
        self._start = start
        self._wanted = wanted
        self._stop: Callable[[], None] | None = None

    def look(self) -> None:
        """Begin or end holding the Mac awake, as is wanted now."""
        if self._wanted():
            if self._stop is None:
                self._stop = self._start()
        elif self._stop is not None:
            self._stop()
            self._stop = None
