"""Which channel a session's messages go to: the one its first message came from.

A job's session sends where its job says: to Telegram, or to the terminal
attached to that session. A sub-run's child sends where its parent does.
"""

from lamplighter.core.job_sessions import JobSessions
from lamplighter.core.session_roots import parent_of
from lamplighter.ports import JOBS_CHANNEL, EventLog, Failure


class SessionChannels:
    """The channel of each session, read from its first event and kept.

    A session's first event is its `session_started`, which names the
    channel of the message that started it. That never changes, so each
    session's is read once. A session with no events yet has no channel,
    but a job's, whose notice that it was not run goes where its job says.
    """

    __slots__ = ("_jobs", "_known", "_log")

    def __init__(self, log: EventLog, jobs: JobSessions) -> None:
        """Read from this log, and a job's channel from its row."""
        self._log = log
        self._jobs = jobs
        self._known: dict[str, str] = {}

    async def channel_of(self, session_id: str) -> str | None | Failure:
        """Give the name of the session's channel, or None before it starts."""
        known = self._known.get(session_id)
        if known is not None:
            return known
        events = await self._log.read(session_id, 0)
        if isinstance(events, Failure):
            return events
        if not events:
            return await self.of_first(session_id, JOBS_CHANNEL)
        parent = parent_of(events[0].payload)
        if parent is not None:
            channel = await self.channel_of(parent)
            if isinstance(channel, str):
                self._known[session_id] = channel
            return channel
        channel = events[0].payload.get("channel")
        if not isinstance(channel, str):
            return None
        return await self.of_first(session_id, channel)

    async def of_first(self, session_id: str, channel: str) -> str | None | Failure:
        """Give the session's channel from the channel of its first message.

        For a job's brief that is where the job's messages go, and None for
        a brief whose row the ledger does not hold.
        """
        if channel == JOBS_CHANNEL:
            row = await self._jobs.row_of(session_id)
            if row is None or isinstance(row, Failure):
                return row
            channel = row.deliver_to
        self._known[session_id] = channel
        return channel
