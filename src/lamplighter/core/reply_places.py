"""Where a session's messages go: where its first message came from, or its newest move.

A job's session sends where its job says: to Telegram, or to the terminal
attached to that session. A sub-run's child sends where its parent does.
A session the owner moved sends to the place of its newest move: the
phone's channel, or the Mac.
"""

from dataclasses import dataclass

from lamplighter.core.event_types import SESSION_MOVED
from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.session_roots import parent_of
from lamplighter.ports import JOBS_CHANNEL, EventLog, Failure, side_log_id
from lamplighter.ports.owner_records import Place

# The phone's channel, and the channel of a message from the Mac's app.
PHONE_CHANNEL = "telegram"
MAC_CHANNEL = "mac"
# The channels whose messages are read at the Mac.
_ON_THE_MAC = (MAC_CHANNEL, "terminal")
# The places a move names.
_PLACES = ("mac", "phone")


@dataclass(frozen=True, slots=True)
class _First:
    # What a session's first event says of where it sends: a channel, or,
    # for a sub-run's child, the parent whose channel it takes.
    channel: str = ""
    parent: str | None = None


class ReplyPlaces:
    """The channel of each session now, from its first event and its newest move.

    A session's first event is its `session_started`, which names the
    channel of the message that started it. That never changes, so each
    session's is read once. A session with no events yet has no channel,
    but a job's, whose notice that it was not run goes where its job says.

    A move is saved in the session's side log, and only the owner makes
    one, through the link. The newest is read at every call, so a move
    counts from the next call on, with nothing to forget. A caller that
    asked once for a whole turn, as a lane does for the turn's progress
    and for a stop typed during it, sees the move from the next turn.
    """

    __slots__ = ("_jobs", "_known", "_log")

    def __init__(self, log: EventLog, jobs: JobSessions) -> None:
        """Read from this log, and a job's channel from its row."""
        self._log = log
        self._jobs = jobs
        # Each session's first channel, or for a child, its parent.
        self._known: dict[str, _First] = {}

    async def channel_of(self, session_id: str) -> str | None | Failure:
        """Give the name of the session's channel now, or None before it starts."""
        first = await self._first(session_id)
        if first is None or isinstance(first, Failure):
            return first
        if first.parent is not None:
            return await self.channel_of(first.parent)
        moved = await self._moved_to(session_id)
        if isinstance(moved, Failure):
            return moved
        return _after_move(first.channel, moved)

    async def own_channel_of(self, session_id: str) -> str | None | Failure:
        """Give the channel now of a session that is no sub-run's child.

        Gives None for a child, which sends where its parent does, so only
        the parent's place is ever moved, and for a session not begun.
        """
        first = await self._first(session_id)
        if first is None or isinstance(first, Failure):
            return first
        if first.parent is not None:
            return None
        return await self.channel_of(session_id)

    async def on_the_link(self, session_id: str, own: Place | None) -> bool | Failure:
        """Say whether the owner link's clients on the Mac show a message.

        `own` is the place the message names itself, which comes first. A
        message that names none goes where its session's messages go now:
        the link shows those of a session on the Mac's app. A terminal's
        are pushed to it, though it is read at the Mac too.
        """
        if own is not None:
            return own == "mac"
        channel = await self.channel_of(session_id)
        if isinstance(channel, Failure):
            return channel
        return channel == MAC_CHANNEL

    async def of_first(self, session_id: str, channel: str) -> str | None | Failure:
        """Give the session's channel from the channel of its first message.

        For a job's brief that is where the job's messages go, and None for
        a brief whose row the ledger does not hold. A session's first
        message comes before any move of it.
        """
        if channel == JOBS_CHANNEL:
            row = await self._jobs.row_of(session_id)
            if row is None or isinstance(row, Failure):
                return row
            channel = row.deliver_to
        self._known[session_id] = _First(channel=channel)
        return channel

    async def _first(self, session_id: str) -> _First | None | Failure:
        known = self._known.get(session_id)
        if known is not None:
            return known
        events = await self._log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        if not events:
            found = await self.of_first(session_id, JOBS_CHANNEL)
        else:
            parent = parent_of(events[0].payload)
            if parent is not None:
                self._known[session_id] = _First(parent=parent)
                return self._known[session_id]
            channel = events[0].payload.get("channel")
            if not isinstance(channel, str):
                return None
            found = await self.of_first(session_id, channel)
        if found is None or isinstance(found, Failure):
            return found
        return self._known[session_id]

    async def _moved_to(self, session_id: str) -> str | None | Failure:
        # The place the newest move of the session names, if it was moved.
        # A side log holds the few things the owner did to the session, so
        # it is read whole each time. A move naming no place it knows,
        # which newer code could save, is passed over.
        events = await self._log.read(side_log_id(session_id), 0)
        if isinstance(events, Failure):
            return events
        places = [
            event.payload.get("to")
            for event in events
            if event.type == SESSION_MOVED and event.payload.get("to") in _PLACES
        ]
        to = places[-1] if places else None
        return to if isinstance(to, str) else None


def place_of(channel: str) -> Place:
    """Give the place a channel's messages are read in: the phone or the Mac."""
    return "phone" if channel == PHONE_CHANNEL else "mac"


def _after_move(first: str, moved: str | None) -> str:
    # A move to the phone sends through the phone's channel. A move to the
    # Mac keeps a channel read at the Mac, such as the terminal it began
    # in, and otherwise sends to the Mac's app.
    if moved is None:
        return first
    if moved == "phone":
        return PHONE_CHANNEL
    return first if first in _ON_THE_MAC else MAC_CHANNEL
