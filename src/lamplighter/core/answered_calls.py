"""The calls of a session that were answered, each with its answer. Pure."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.ports import Event, JsonObject, JsonValue, ToolCallPart, from_stored


@dataclass(frozen=True, slots=True)
class AnsweredCall:
    """One call with a result: its tool, what it held, and what came back.

    `seq` is the result's. `is_error` is True for anything but a call that
    worked. `harness` is the word of an answer the harness gave itself.
    `model_s` is the call before you changed it, None when you didn't.
    """

    seq: int
    name: str
    arguments: JsonObject
    text: str
    is_error: bool
    harness: str | None = None
    model_s: ToolCallPart | None = None

    @property
    def as_made(self) -> ToolCallPart:
        """Give the call as it was made, so that it can be found again."""
        made = self.model_s
        return ToolCallPart("", self.name, self.arguments) if made is None else made


def answered_calls(events: Sequence[Event]) -> Iterator[AnsweredCall]:
    """Give each answered call of the events, oldest first.

    A result belongs to the first call of the newest whole reply that has
    its id and no result yet, as the run's view has it, since two calls of
    one reply may share an id. A call you changed before your yes is given as
    it ran.
    """
    waiting: list[ToolCallPart] = []
    intents: dict[str, JsonObject] = {}
    for event in events:
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            # A reply that is not whole is never answered: its results
            # are the earlier whole reply's.
            if is_whole(reply):
                waiting = list(tool_calls(reply))
                intents.clear()
        elif event.type == TOOL_INTENT:
            intents[str(event.payload.get("call_id"))] = event.payload
        elif event.type == TOOL_RESULT:
            call_id = str(event.payload.get("call_id"))
            call = _taken(waiting, call_id)
            harness = event.payload.get("harness")
            if call is not None:
                made, call = call, as_it_ran(call, intents.pop(call_id, {}))
                yield AnsweredCall(
                    event.seq,
                    call.name,
                    call.arguments or {},
                    str(event.payload.get("text", "")),
                    event.payload.get("is_error") is not False,
                    harness if isinstance(harness, str) else None,
                    None if call is made else made,
                )


def as_it_ran(call: ToolCallPart, intent: JsonObject) -> ToolCallPart:
    """Give a call as its saved intent says it ran: with what you changed in it."""
    ran: JsonValue = intent.get("ran")
    if not isinstance(ran, dict):
        return call
    name, arguments = ran.get("name"), ran.get("arguments")
    if not isinstance(name, str) or not isinstance(arguments, dict):
        raise ValueError("tool_intent has a call you changed that is not whole")
    return replace(call, name=name, arguments=arguments)


def _taken(waiting: list[ToolCallPart], call_id: str) -> ToolCallPart | None:
    for place, call in enumerate(waiting):
        if call.id == call_id:
            return waiting.pop(place)
    return None
