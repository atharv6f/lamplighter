"""The lane each session is carried on in, such as chats or background work."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal

from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.rehearsals import rehearsed_key
from lamplighter.core.run_view import view_of
from lamplighter.core.session_copy import asked_workspace, starts_a_run
from lamplighter.core.whose_run import is_your_run
from lamplighter.ports import (
    COMMENT_CHANNEL,
    HANDED_CHANNEL,
    RUN_STARTED,
    SHADOW_CHANNEL,
    Event,
    EventLog,
    Failure,
    InboxEntry,
)

# The service runs one worker per lane, at once, so neither a coding
# session's long turn nor a job ever keeps a chat waiting.
type Lane = Literal["chat", "handed", "code", "background", "comments"]
CHAT_LANE: Lane = "chat"
# The calls the app hands over. You wait for the card of one, so it waits for no
# chat's turn, and it asks no model.
HANDED_LANE: Lane = "handed"
CODE_LANE: Lane = "code"
BACKGROUND_LANE: Lane = "background"
# The helpers of comments, several of which run at once. No worker has this
# lane: the comments' own loop carries them on.
COMMENT_LANE: Lane = "comments"
# Every lane with a worker, the one you wait at first. Whatever goes through
# the lanes in an order goes in this one.
LANES: tuple[Lane, ...] = (CHAT_LANE, HANDED_LANE, CODE_LANE, BACKGROUND_LANE)


_BY_CHANNEL: dict[str | None, Lane] = {
    COMMENT_CHANNEL: COMMENT_LANE,
    HANDED_CHANNEL: HANDED_LANE,
}


def lane_of(events: Sequence[Event], rows: Sequence[InboxEntry]) -> Lane | None:
    """Give the lane of a root that is no job's, from its log and its own pending rows.

    The rows are oldest first. A session is in the coding lane when its
    first run asked for a copy, or, before its first run, when the message
    that starts it does. A rehearsal is background work. A comment's helper
    is told by its channel, also before its first run, and so is a call the app
    hands over. None when the lane
    cannot be told yet: no run, and no row that starts one.
    """
    by_channel = _BY_CHANNEL.get(_first_channel(events, rows))
    if by_channel is not None:
        return by_channel
    started = any(event.type == RUN_STARTED for event in events)
    if not started and not any(starts_a_run(row) for row in rows):
        return None
    if asked_workspace(events, rows) is not None:
        return CODE_LANE
    if rehearsed_key(events) is not None or _rehearses(rows):
        return BACKGROUND_LANE
    return CHAT_LANE


def job_lane_of(events: Sequence[Event], rows: Sequence[InboxEntry]) -> Lane | Failure:
    """Give the lane of a job's session now, from its log and its own pending rows.

    A coding job's session is the coding lane's. Any other is background
    work while the run it has open, or starts next, is the job's. A run
    your message starts under the job's result is a chat's, as you wait for
    its answer. So is an undo a kill cut off: it is finished before any
    background work begins, as `Worker` says.
    """
    if asked_workspace(events, rows) is not None:
        return CODE_LANE
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    if view.pending_undo is not None:
        return CHAT_LANE
    waiting = [row.inbound for row in rows if not row.taken_back]
    yours = is_your_run(events, waiting)
    if isinstance(yours, Failure):
        return yours
    return CHAT_LANE if yours else BACKGROUND_LANE


def _first_channel(events: Sequence[Event], rows: Sequence[InboxEntry]) -> str | None:
    # The channel the session began on, or begins on with its oldest row.
    if events:
        channel = events[0].payload.get("channel")
        return channel if isinstance(channel, str) else None
    return rows[0].inbound.channel if rows else None


def _rehearses(rows: Sequence[InboxEntry]) -> bool:
    return any(row.inbound.channel == SHADOW_CHANNEL for row in rows)


class SessionLanes:
    """Gives each root's lane, and which roots a lane is carrying on now.

    Callers can rely on this:

    - A told lane is read once from the log and kept, since only the
      message that starts a session's first run can ask for a copy. A job's
      session is the exception: it moves between the background lane and
      the chat lane as its runs are the job's or yours, so it is read each
      time, and a caller gives its rows each time. While a run of it is
      open its lane stays the same.
    - A session whose lane cannot be told yet, as one with only a stop or
      a press waiting, is the chat lane's for now, and is read again next
      time: its rows are used up with no run, which a chat does quickly.
    - A root is carried on by one lane at a time. A session the chat lane
      took before its lane was told can be told as the coding lane's in
      the middle of that turn, when its first message comes. That turn
      leaves the message, as one with no copy cannot run it, and the claim
      keeps the coding lane off the session until the turn is over. A
      child's lane is its root's: callers ask and claim with the root.
    - Work that must not run beside a root's turn claims the root as a lane
      does, in `with_none_on`, so no lane takes the root up until it is done.
    """

    __slots__ = ("_carried", "_jobs", "_known", "_log", "_released")

    def __init__(self, log: EventLog, jobs: JobSessions) -> None:
        """Read the sessions' runs from this log, with nothing carried."""
        self._log = log
        self._jobs = jobs
        self._known: dict[str, Lane] = {}
        self._carried: set[str] = set()
        # Set, then replaced, at each release, for work that waits for one.
        self._released = asyncio.Event()

    async def lane(self, root: str, rows: Sequence[InboxEntry]) -> Lane | Failure:
        """Give the lane of a root, with its own pending rows, oldest first."""
        known = self._known.get(root)
        if known is not None:
            return known
        job = await self._jobs.row_of(root)
        if isinstance(job, Failure):
            return job
        events = await self._log.read(root, 0)
        if isinstance(events, Failure):
            return events
        if job is not None:
            return job_lane_of(events, rows)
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
        self._released.set()
        self._released = asyncio.Event()

    def is_carried(self, root: str) -> bool:
        """Say whether a lane carries the root on now."""
        return root in self._carried

    async def with_none_on[T](self, root: str, work: Callable[[], Awaitable[T]]) -> T:
        """Do `work` once no lane carries the root on, and with none taking it up.

        Every other root is carried on meanwhile. A lane that passed the root
        over looks at it again when it is next woken, which is the caller's part.
        """
        while self.is_carried(root):
            await self._released.wait()
        # Nothing is awaited since the look, so no lane took it in between.
        self.claim(root)
        try:
            return await work()
        finally:
            self.release(root)
