"""Where a connector server held back while the process runs is said."""

import sys
from collections.abc import Callable


def _on_standard_error(text: str) -> None:
    sys.stderr.write(f"{text}\n")


class HeldBackNotices:
    """Says each server held back: on standard error, until a service takes them.

    The links are built before the service that sends notices, so the
    service points this at its notices once it is up. Each server said is
    kept, since it stays held back for the rest of the process.
    """

    def __init__(self) -> None:
        """Say each one on standard error, as a chat does."""
        self._to: Callable[[str], None] = _on_standard_error
        self._servers: set[str] = set()

    def say(self, server: str, text: str) -> None:
        """Say that `server` is held back, and why, as one line."""
        self._servers.add(server)
        self._to(f"{text}.")

    def servers(self) -> frozenset[str]:
        """Give each server held back so far in this process."""
        return frozenset(self._servers)

    def send_to(self, to: Callable[[str], None]) -> None:
        """Say each one from now on through `to`."""
        self._to = to
