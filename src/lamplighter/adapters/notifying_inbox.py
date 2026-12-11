"""An inbox that tells a listener each time the set of waiting messages changed.

The owner link tells its clients which messages wait for a worker. A
message starts to wait when the inbox takes it, from any channel, and
stops when a run takes it, which routes its row. Both pass through here,
so no channel and no run has to know the link.
"""

from collections.abc import Callable

from lamplighter.ports import Accepted, Failure, Inbound, Inbox, InboxEntry


class NotifyingInbox:
    """Wraps an inbox and calls `changed` after each new row and each routed one.

    Every promise of the inbox it wraps holds unchanged. `changed` is
    called only once the row is on the drive, and never for a second copy
    of a message or a refused call. A routing saved again with the same
    values calls it again, since the inbox does not say it changed
    nothing; the listener then reads the same set. `changed` must not
    wait or raise: it is a flag, not work.
    """

    def __init__(self, inbox: Inbox, changed: Callable[[], None]) -> None:
        """Save through `inbox`, and call `changed` after each change it saved."""
        self._inbox = inbox
        self._changed = changed

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        """Save an arriving message, or find the copy already saved."""
        accepted = await self._inbox.accept(inbound)
        if not isinstance(accepted, Failure) and accepted.is_new:
            self._changed()
        return accepted

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        """Give every message not yet routed, oldest first."""
        return await self._inbox.pending()

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        """Save which session and seq a message was saved to as an event."""
        marked = await self._inbox.mark_routed(inbox_id, session_id, seq)
        if marked is None:
            self._changed()
        return marked

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give the session of the message with this channel and native id."""
        return await self._inbox.session_of(channel, native_id)
