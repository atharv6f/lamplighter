"""Lets one change at a time into the work folder, which chats and jobs share."""

import asyncio

from lamplighter.core.interruptible import Finished, StopSignal, interruptible
from lamplighter.ports import Clock

# The longest a change waits for the ones before it. Each command and each
# file change ends by itself well before this, so it is only a backstop.
_LONGEST_WAIT_S = 7_200.0
# A wait that is cut short has nothing to clean up, so it ends at once.
_CANCEL_BOUND_S = 1.0


class FolderTurns:
    """The turns that changes in one work folder take.

    A command's undo is made from a copy of the whole folder before it and
    one after it, so a file another run wrote meanwhile would be put back
    with the command's own. With one change at a time, each copy holds the
    work of one run. Callers can rely on this:

    - `take` gives True once the turn is the caller's, and the caller then
      gives it back with `give_back`, whatever happens.
    - Changes take their turns in the order they asked.
    - `take` gives False when you ask for a stop while it waits. The turn
      is then not the caller's.
    """

    __slots__ = ("_lock",)

    def __init__(self) -> None:
        """Start with no change going on."""
        self._lock = asyncio.Lock()

    async def take(self, stop: StopSignal, clock: Clock) -> bool:
        """Wait for the turn, unless a stop comes first."""
        if not self._lock.locked():
            # Free: a stop known already is the change's own to answer.
            return await self._lock.acquire()
        waited = await interruptible(
            self._lock.acquire(), stop, clock, _LONGEST_WAIT_S, _CANCEL_BOUND_S
        )
        return isinstance(waited, Finished)

    def give_back(self) -> None:
        """Let the next change in."""
        self._lock.release()
