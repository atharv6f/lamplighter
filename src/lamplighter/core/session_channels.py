"""Which channel a session's messages go to: the one its first message came from."""

from lamplighter.ports import EventLog, Failure


class SessionChannels:
    """The channel of each session, read from its first event and kept.

    A session's first event is its `session_started`, which names the
    channel of the message that started it. That never changes, so each
    session's is read once. A session with no events yet has no channel.
    """

    __slots__ = ("_known", "_log")

    def __init__(self, log: EventLog) -> None:
        """Read from this log."""
        self._log = log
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
            return None
        channel = events[0].payload.get("channel")
        if not isinstance(channel, str):
            return None
        self._known[session_id] = channel
        return channel
