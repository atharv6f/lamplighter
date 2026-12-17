"""An event log that scrubs the secrets in use out of every payload it saves."""

import dataclasses
from collections.abc import Sequence

from lamplighter.adapters.redacting.forms import Redaction
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    NewEvent,
    SessionInfo,
    SessionState,
)

_STORE = "event log"


class RedactingEventLog:
    """Scrubs each payload it saves and each it reads back. Satisfies EventLog.

    The read is scrubbed too, as an upcaster changes an event on its way
    out, so an event saved before the scrub reaches no caller with a form
    in it. The context step names a text by its hash and saves it in the
    blob store, which would save other bytes than the ones it named.
    """

    def __init__(self, inner: EventLog, redaction: Redaction) -> None:
        """Save into `inner`, with the forms of `redaction` taken out."""
        self._inner = inner
        self._redaction = redaction

    async def append(
        self, session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        """Save the batch, each payload scrubbed."""
        scrubbed: list[NewEvent] = []
        for event in events:
            payload = self._redaction.json(_STORE, event.payload)
            if isinstance(payload, Failure):
                return payload
            same = payload is event.payload
            scrubbed.append(
                event if same else dataclasses.replace(event, payload=payload)
            )
        return await self._inner.append(session_id, scrubbed, expected_seq)

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Give what `inner` gives, each payload scrubbed."""
        return self._scrubbed(await self._inner.read(session_id, after_seq))

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        """Give what `inner` gives."""
        return await self._inner.sessions(state)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        """Give what `inner` gives, each payload scrubbed."""
        return self._scrubbed(await self._inner.tail(after_pos, limit))

    async def head(self) -> int | Failure:
        """Give what `inner` gives."""
        return await self._inner.head()

    async def session_of_run(self, run_id: str) -> str | None | Failure:
        """Give what `inner` gives: a session id holds no secret."""
        return await self._inner.session_of_run(run_id)

    def _scrubbed(
        self, events: tuple[Event, ...] | Failure
    ) -> tuple[Event, ...] | Failure:
        if isinstance(events, Failure):
            return events
        scrubbed: list[Event] = []
        for event in events:
            payload = self._redaction.json(_STORE, event.payload)
            if isinstance(payload, Failure):
                return payload
            same = payload is event.payload
            scrubbed.append(
                event if same else dataclasses.replace(event, payload=payload)
            )
        return tuple(scrubbed)
