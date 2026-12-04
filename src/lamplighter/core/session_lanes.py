"""The lane each session is carried on in: coding sessions apart from the rest."""

from collections.abc import Sequence
from typing import Literal

from lamplighter.core.session_copy import asked_workspace, starts_a_run
from lamplighter.ports import RUN_STARTED, Event, EventLog, Failure, InboxEntry

# The service runs one worker per lane, at once, so a coding session's long
# turn never keeps a chat waiting.
type Lane = Literal["chat", "code"]
CHAT_LANE: Lane = "chat"
CODE_LANE: Lane = "code"


def lane_of(events: Sequence[Event], rows: Sequence[InboxEntry]) -> Lane | None:
    """Give a root's lane from its log and its own pending rows, oldest first.

    A session is in the coding lane when its first run asked for a copy,
    or, before its first run, when the message that starts it does. None
    when that cannot be told yet: no run, and no row that starts one.
    """
    started = any(event.type == RUN_STARTED for event in events)
    if not started and not any(starts_a_run(row) for row in rows):
        return None
    return CHAT_LANE if asked_workspace(events, rows) is None else CODE_LANE


class SessionLanes:
    """Gives each root's lane, and which roots a lane is carrying on now.

    Callers can rely on this:

    - A told lane is read once from the log and kept, since only the
      message that starts a session's first run can ask for a copy.
    - A session whose lane cannot be told yet, as one with only a stop or
      a press waiting, is the chat lane's for now, and is read again next
      time: its rows are used up with no run, which a chat does quickly.
    - A root is carried on by one lane at a time. A session the chat lane
      took before its lane was told can be told as the coding lane's in
      the middle of that turn, when its first message comes. That turn
      leaves the message, as one with no copy cannot run it, and the claim
      keeps the coding lane off the session until the turn is over. A
      child's lane is its root's: callers ask and claim with the root.
    """

    __slots__ = ("_carried", "_known", "_log")

    def __init__(self, log: EventLog) -> None:
        """Read the sessions' first runs from this log, with nothing carried."""
        self._log = log
        self._known: dict[str, Lane] = {}
        self._carried: set[str] = set()

    async def lane(self, root: str, rows: Sequence[InboxEntry]) -> Lane | Failure:
        """Give the lane of a root, with its own pending rows, oldest first."""
        known = self._known.get(root)
        if known is not None:
            return known
        events = await self._log.read(root, 0)
        if isinstance(events, Failure):
            return events
        found = lane_of(events, rows)
        if found is None:
            return CHAT_LANE
        self._known[root] = found
        return found

    def claim(self, root: str) -> None:
        """Note that a lane carries the root on.

        Raises ValueError when a lane already does, since a lane claims
        only a root it has found not carried, which is a bug otherwise.
        """
        if root in self._carried:
            raise ValueError(f"session {root} is already carried on by a lane")
        self._carried.add(root)

    def release(self, root: str) -> None:
        """Note that no lane carries the root on now."""
        self._carried.discard(root)

    def is_carried(self, root: str) -> bool:
        """Say whether a lane carries the root on now."""
        return root in self._carried
