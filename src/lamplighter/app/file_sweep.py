"""The service's removal of saved files, such as images, that no chat uses any more."""

import logging
from collections.abc import Awaitable, Callable, Set
from datetime import date

from lamplighter.ports import Clock, Failure

_log = logging.getLogger(__name__)


class FileSweep:
    """Removes unused files once a UTC day, and soon after a chat is deleted.

    It is called at each tick of the service. `sweep` removes the files that
    nothing uses. It is given the files of the chats deleted since the last
    one, which it need not keep for a message not sent yet. It gives False,
    with nothing removed, while a command is at work, and is tried again at
    the next tick. A sweep that fails is logged and left to the next day's,
    which takes the files of the deleted chats too.
    """

    def __init__(
        self, sweep: Callable[[Set[str]], Awaitable[bool | Failure]], clock: Clock
    ) -> None:
        """Remove files with `sweep`, by the days of `clock`."""
        self._sweep = sweep
        self._clock = clock
        self._swept_on: date | None = None
        self._deleted: frozenset[str] = frozenset()

    def chat_deleted(self, hashes: Set[str]) -> None:
        """Have the next tick remove a deleted chat's files that nothing else uses."""
        self._deleted |= hashes

    async def __call__(self, at: float) -> None:
        """Sweep, unless today's sweep ran and no chat with files was deleted since."""
        del at
        today = self._clock.now().date()
        if self._swept_on == today and not self._deleted:
            return
        # Taken before the wait, so a chat deleted during it is not forgotten.
        deleted, self._deleted = self._deleted, frozenset()
        swept = await self._sweep(deleted)
        if swept is False:
            self._deleted |= deleted
            return
        self._swept_on = today
        if isinstance(swept, Failure):
            _log.warning("Unused files could not be removed: %s", swept.message)
