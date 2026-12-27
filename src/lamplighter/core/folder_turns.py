"""Lets one change at a time into the work folder, which chats and jobs share."""

import asyncio
from typing import Literal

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

    - `take` gives `"at_once"` when no change was going on, or when the turn
      was kept for this session. The turn is then the caller's, who gives it
      back with `give_back`, whatever happens.
    - Otherwise it waits for the changes before it, in the order they asked,
      or for a stop, and gives `"after_a_wait"`. A wait can last an hour, so
      what allowed the change may not hold any more: the caller decides
      again, then asks again. The turn is kept for its session meanwhile, so
      no other change goes in between.
    - `let_go` gives up a turn kept for a session, and does nothing when none
      is. Whoever got `"after_a_wait"` sees to it.
    """

    __slots__ = ("_kept_for", "_lock")

    def __init__(self) -> None:
        """Start with no change going on."""
        self._lock = asyncio.Lock()
        self._kept_for: str | None = None

    async def take(
        self, session_id: str, stop: StopSignal, clock: Clock
    ) -> Literal["at_once", "after_a_wait"]:
        """Take the turn if it is free or kept for the session, or wait for it."""
        if self._kept_for == session_id:
            self._kept_for = None
            return "at_once"
        if not self._lock.locked():
            # Free: a stop known already is the change's own to answer.
            await self._lock.acquire()
            return "at_once"
        waited = await interruptible(
            self._lock.acquire(), stop, clock, _LONGEST_WAIT_S, _CANCEL_BOUND_S
        )
        if isinstance(waited, Finished):
            self._kept_for = session_id
        return "after_a_wait"

    def let_go(self, session_id: str) -> None:
        """Give up the turn kept for the session, if one is."""
        if self._kept_for == session_id:
            self._kept_for = None
            self._lock.release()

    def give_back(self) -> None:
        """Let the next change in."""
        self._lock.release()
