"""Made-up chats as the log holds them, for the tests of offers."""

import dataclasses
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from lamplighter.adapters import ScriptedReply
from lamplighter.core import CHOOSE_OFFER
from lamplighter.core.event_types import READ_VERSION
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    JOBS_CHANNEL,
    Event,
    Inbound,
    JsonObject,
    Sender,
    ToolCallPart,
    inbound_event_id,
    utc_text,
)
from tests.check_draft_kit import USAGE

# A Friday, at noon in UTC.
FRIDAY = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def before(days: int) -> datetime:
    """Give the time that many days before the Friday."""
    return FRIDAY - timedelta(days=days)


class OfferLog:
    """The events of made-up runs, each with its next seq and pos."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.runs = 0

    def chat(
        self,
        session: str,
        text: str,
        at: datetime = FRIDAY,
        calls: Sequence[tuple[str, str | None]] = (),
        kept_here: bool = False,
        ready: JsonObject | None = None,
        **message: Any,
    ) -> str:
        """Add a run that answers one typed message, and give its id.

        `calls` are its tool calls, by name and target. `ready` changes what
        its `reply_ready` says, and `message` any field of the message.
        """
        self.runs += 1
        run, sent = f"r-{self.runs}", utc_text(at)
        typed = Inbound(
            channel="mac",
            native_id=run,
            conversation=session,
            sender=Sender(id="local", verified=True),
            kind="message",
            text=text,
            sent_at=sent,
            received_at=sent,
        )
        inbound = dataclasses.replace(typed, **message)
        self._add(session, run, at, "run_started", {"kept_here": kept_here})
        said = user_message_payload(inbound)
        event_id = inbound_event_id(inbound.channel, inbound.native_id)
        self._add(session, run, at, "user_message", said, event_id)
        for name, target in calls:
            intent: JsonObject = {"name": name, "target": target}
            self._add(session, run, at, "tool_intent", intent)
        reply: JsonObject = {"text": "Done.", "held": False, "run_reason": "done"}
        self._add(session, run, at, "reply_ready", {**reply, **(ready or {})})
        self._add(session, run, at, "run_end", {})
        return run

    def job(self, session: str, name: str, at: datetime = FRIDAY) -> str:
        """Add a run of a job, which starts with its brief."""
        key = f"{name}@{utc_text(at)}"
        return self.chat(session, "Its brief.", at, channel=JOBS_CHANNEL, native_id=key)

    def insert_before_reply(self, *events: tuple[str, Any]) -> None:
        """Put these events, by type and payload, into the last run before its reply."""
        ready, end = self.events[-2:]
        del self.events[-2:]
        at = datetime.fromisoformat(end.at)
        for kind, payload in events:
            self._add(end.session_id, end.run_id or "", at, kind, payload)
        self.events += [ready, end]

    def _add(
        self,
        session: str,
        run: str,
        at: datetime,
        kind: str,
        payload: JsonObject,
        event_id: str | None = None,
    ) -> None:
        seq = 1 + sum(event.session_id == session for event in self.events)
        self.events.append(
            Event(
                session_id=session,
                seq=seq,
                pos=len(self.events) + 1,
                event_id=event_id or f"{session}-{seq}",
                type=kind,
                v=READ_VERSION[kind],
                payload=payload,
                at=utc_text(at),
                run_id=run,
                step=None,
                duration_ms=None,
                cause=None,
            )
        )


def choosing(offer: str, line: int = 1) -> ScriptedReply:
    """Give the reply of a model that chooses this offer, by its letter."""
    chosen: JsonObject = {"why": "Made up.", "offer": offer, "line": line}
    call = ToolCallPart(id="call-1", name=CHOOSE_OFFER, arguments=chosen)
    return ScriptedReply((call,), "tool_calls", USAGE)
