"""An inbox that scrubs the secrets in use out of every message it saves."""

import dataclasses

from lamplighter.adapters.redacting.changed_calls import secret_in_changes
from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import Accepted, Failure, Inbound, Inbox, InboxEntry

_STORE = "inbox"


class RedactingInbox:
    """Scrubs each message's text, then saves it in `inner`. Satisfies Inbox."""

    def __init__(self, inner: Inbox, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        """Save the message, its text and what it shows of an artifact scrubbed."""
        held = secret_in_changes(self._redaction, _STORE, inbound)
        if held is not None:
            return held
        text = self._redaction.text(_STORE, inbound.text)
        if text is not inbound.text:
            inbound = dataclasses.replace(inbound, text=text)
        commented = inbound.commented
        if commented is not None:
            shown = self._redaction.text(_STORE, commented.shown)
            commented = dataclasses.replace(commented, shown=shown)
            inbound = dataclasses.replace(inbound, commented=commented)
        return await self._inner.accept(inbound)

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.pending()

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        """Save the route in `inner`."""
        return await self._inner.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give what `inner` gives."""
        return await self._inner.session_of(channel, native_id)
