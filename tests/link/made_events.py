"""Made-up saved events of one session and its side log, for the fold's tests."""

from dataclasses import dataclass, field

from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    CHAT_ANSWERING_SET,
    CHAT_MODEL_SET,
    CHAT_SENT_OUT,
    MODE_CHANGED,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    PRIVACY_CHANGED,
    READ_VERSION,
    SESSION_STARTED,
)
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    Event,
    TextPart,
    ToolCallPart,
    Usage,
    side_log_id,
)
from lamplighter.ports.json_value import JsonObject, JsonValue
from tests.run_history import reply_payload

SESSION = "s" * 64
SIDE = side_log_id(SESSION)


def at(second: int) -> str:
    """Give a saved time, `second` seconds after a made-up start."""
    minute, second = divmod(second, 60)
    return f"2026-12-01T09:{minute:02d}:{second:02d}.000Z"


@dataclass
class Log:
    """Gives events in the order they are saved, each with the next `pos`.

    Each stream counts its own seq, as the log does. `session` is the
    session the events are of.
    """

    pos: int = 0
    seqs: dict[str, int] = field(default_factory=dict[str, int])
    session: str = SESSION

    def own(self, kind: str, payload: JsonObject, **more: str | None) -> Event:
        """Give the session's next event in its own stream."""
        return self._event(self.session, kind, payload, **more)

    def side(self, kind: str, payload: JsonObject) -> Event:
        """Give the session's next event in its side log."""
        return self._event(side_log_id(self.session), kind, payload)

    def started(self, channel: str = "telegram", **more: JsonValue) -> Event:
        """Give the session's `session_started`."""
        payload: JsonObject = {
            "channel": channel,
            "conversation": self.session,
            "mode": None,
        }
        return self.own(SESSION_STARTED, {**payload, **more})

    def mode(self, to: str, was: str | None, by: str = "you") -> Event:
        """Give a `mode_changed` in the side log."""
        payload: JsonObject = {
            "session": self.session,
            "to": to,
            "was": was,
            "by": by,
            "client": "made-up client",
        }
        return self.side(MODE_CHANGED, payload)

    def sent_out(self) -> Event:
        """Give a `chat_sent_out` in the side log."""
        payload: JsonObject = {"session": self.session, "client": "made-up client"}
        return self.side(CHAT_SENT_OUT, payload)

    def kept_here(self, to: bool) -> Event:
        """Give a `privacy_changed` in the side log."""
        payload: JsonObject = {
            "session": self.session,
            "to": to,
            "client": "made-up client",
        }
        return self.side(PRIVACY_CHANGED, payload)

    def model(self, to: str | None) -> Event:
        """Give a `chat_model_set` in the side log."""
        payload: JsonObject = {
            "session": self.session,
            "to": to,
            "client": "made-up client",
        }
        return self.side(CHAT_MODEL_SET, payload)

    def answering(self, thinking: JsonValue, answers: JsonValue) -> Event:
        """Give a `chat_answering_set` in the side log."""
        payload: JsonObject = {
            "session": self.session,
            "thinking": thinking,
            "answers": answers,
            "client": "made-up client",
        }
        return self.side(CHAT_ANSWERING_SET, payload)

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

    def run(self, run_id: str = "run-1", **more: JsonValue) -> Event:
        """Give a `run_started`, as the lane writes it, of a run with no copy."""
        payload: JsonObject = {
            "config_id": "c" * 64,
            "portable_config_id": "p" * 64,
            "code_revision": "made-up-revision",
            "trigger": "message",
            "attempt": 0,
            "check": {"name": "claims", "hash": "h" * 64},
            "wall": {"adapter": "fake"},
            "kept_here": False,
        }
        return self.own(RUN_STARTED, {**payload, **more}, run_id=run_id)

    def in_run(self, kind: str, payload: JsonObject, run_id: str = "run-1") -> Event:
        """Give an event of a run in the session's own stream."""
        return self.own(kind, payload, run_id=run_id)

    def asked_model(self, model: str = "made-up-model") -> Event:
        """Give a `model_request` of the run."""
        return self.in_run(MODEL_REQUEST, {"deadline_ms": 1_000, "model_name": model})

    def replied(
        self, *calls: ToolCallPart, said: str = "", cost: int | None = 30
    ) -> Event:
        """Give a `model_response` with these calls, or a text with none.

        `said` is what the model wrote before the calls.
        """
        words = said or ("" if calls else "Made-up answer.")
        parts = (*((TextPart(text=words),) if words else ()), *calls)
        usage = Usage(input_uncached=10, cache_read=2, cache_write=3, output=5)
        reason = "tool_calls" if calls else "end"
        payload = reply_payload(parts, reason, usage, cost, None)
        return self.in_run(MODEL_RESPONSE, payload)

    def question(self, reply_seq: int, call_index: int = 0, **more: JsonValue) -> Event:
        """Give an `approval_asked` for a call of a reply, as the lane writes it."""
        payload: JsonObject = {
            "reply_seq": reply_seq,
            "call_index": call_index,
            "call_id": "call-1",
            "approval_id": "q1",
            "action_hash": "a" * 64,
            "summary": "put asks for your yes.",
            "expires_at": at(59),
            "rule_id": "ask_put",
            "reason": "The rule ask_put asks for it.",
            "code_reason": None,
            "action_class": "reversible_write",
            "outward": False,
        }
        return self.in_run(APPROVAL_ASKED, {**payload, **more})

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
