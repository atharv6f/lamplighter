"""Made-up saved events of one session and its side log, for the fold's tests."""

from dataclasses import dataclass, field

from lamplighter.core.event_types import (
    MODE_CHANGED,
    READ_VERSION,
    SESSION_STARTED,
)
from lamplighter.ports import USER_MESSAGE, Event, side_log_id
from lamplighter.ports.json_value import JsonObject, JsonValue

SESSION = "s" * 64
SIDE = side_log_id(SESSION)


def at(second: int) -> str:
    """Give a saved time, `second` seconds after a made-up start."""
    return f"2026-12-01T09:00:{second:02d}.000Z"


@dataclass
class Log:
    """Gives events in the order they are saved, each with the next `pos`.

    Each stream counts its own seq, as the log does.
    """

    pos: int = 0
    seqs: dict[str, int] = field(default_factory=dict[str, int])

    def own(self, kind: str, payload: JsonObject, **more: str | None) -> Event:
        """Give the session's next event in its own stream."""
        return self._event(SESSION, kind, payload, **more)

    def side(self, kind: str, payload: JsonObject) -> Event:
        """Give the session's next event in its side log."""
        return self._event(SIDE, kind, payload)

    def started(self, channel: str = "telegram", **more: JsonValue) -> Event:
        """Give the session's `session_started`."""
        payload: JsonObject = {
            "channel": channel,
            "conversation": SESSION,
            "mode": None,
        }
        return self.own(SESSION_STARTED, {**payload, **more})

    def mode(self, to: str, was: str | None, by: str = "you") -> Event:
        """Give a `mode_changed` in the side log."""
        payload: JsonObject = {
            "session": SESSION,
            "to": to,
            "was": was,
            "by": by,
            "client": "made-up client",
        }
        return self.side(MODE_CHANGED, payload)

    def message(self, text: str, outside: bool = False) -> Event:
        """Give a `user_message` of a run, in the session's own stream."""
        payload: JsonObject = {
            "text": text,
            "outside": outside,
            "sent_at": at(self.pos),
            "received_at": at(self.pos),
            "job_id": None,
            "repair": None,
            "channel": None,
            "skill": None,
        }
        return self.own(USER_MESSAGE, payload, run_id="run-1")

    def _event(
        self,
        stream: str,
        kind: str,
        payload: JsonObject,
        run_id: str | None = None,
        event_id: str | None = None,
    ) -> Event:
        self.pos += 1
        seq = self.seqs.get(stream, 0) + 1
        self.seqs[stream] = seq
        return Event(
            session_id=stream,
            seq=seq,
            pos=self.pos,
            event_id=event_id or f"e{self.pos}",
            type=kind,
            v=READ_VERSION.get(kind, 1),
            payload=payload,
            at=at(self.pos),
            run_id=run_id,
            step=None,
            duration_ms=None,
            cause=None,
        )
