"""The port the projector hands finished spans to, and the span record."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.model import Message, ToolSpec

# The attribute that names the session a span belongs to. It is the
# OpenTelemetry GenAI conventions' name for a conversation.
SESSION_ATTRIBUTE = "gen_ai.conversation.id"
# The attribute with the name a person knows a model on this Mac by. Only a
# call of such a model has it, and its tokens cost nothing.
MODEL_LABEL_ATTRIBUTE = "lamp.model_label"

# Which box of a run's tree a span is.
type SpanKind = Literal["run", "step", "model", "tool", "check", "screen"]


@dataclass(frozen=True, slots=True)
class SpanEvent:
    """One moment inside a span: its name, its time, and what it holds.

    The time is whole milliseconds since 1970 in UTC. The attributes follow
    the span's own rules.
    """

    name: str
    time_ms: int
    attributes: JsonObject


@dataclass(frozen=True, slots=True)
class TextContent:
    """What a span was given and what came out of it, each as one text.

    None says there was none, or that it was not saved.
    """

    given: str | None
    gave: str | None
    kind: Literal["text"] = "text"


@dataclass(frozen=True, slots=True)
class ModelContent:
    """What a model was sent, part by part, and what it replied.

    `not_shown` is None when `system`, `messages` and `tools` are exactly
    what was sent. Otherwise it says why the request is not here, in words
    for a reader, and those three are empty. `reply` is None when there was
    none or it cannot be read.
    """

    system: tuple[str, ...]
    messages: tuple[Message, ...]
    tools: tuple[ToolSpec, ...]
    reply: Message | None
    not_shown: str | None
    kind: Literal["model"] = "model"


@dataclass(frozen=True, slots=True)
class Span:
    """One timed box of a trace: a run, a step, a model call or a tool call.

    `trace_id` is 32 lowercase hex characters, the same for every span of
    one run, and `span_id` is 16. `parent_id` is None for the run's span.
    Times are whole milliseconds since 1970 in UTC, and `duration_ms` is
    never negative. `error` is None, or one word from a fixed list of this
    repo. `went_well` is true only when the log says that it did, so a run
    you stopped has neither an error nor this. A step has no result of its
    own, so it never has it either. An attribute value is a string, a whole
    number, true or false, or a list of strings. A fact that is not known is
    left out, never sent as null, zero or an empty string. `events` are the
    moments inside it, in the order they happened.

    `content` is the text of the chat itself: what the box was given and what
    came out of it. No other field holds any of it. `at_a_glance` says the
    facts a person looks for first, under names a person can read.
    """

    trace_id: str
    span_id: str
    parent_id: str | None
    name: str
    kind: SpanKind
    start_ms: int
    duration_ms: int
    error: str | None
    attributes: JsonObject
    events: tuple[SpanEvent, ...] = ()
    content: TextContent | ModelContent | None = None
    at_a_glance: JsonObject = field(default_factory=dict[str, JsonValue])
    went_well: bool = False


@dataclass(frozen=True, slots=True)
class TracePlace:
    """Where a chat's spans are filed: under which title, in which folder.

    `chat_id` is the session you talk to. The sessions of its helpers are
    filed with it, so a chat is one whole in the trace store. `title` and
    `folder` are words for a person, and both change when you rename or move
    the chat.
    """

    chat_id: str
    title: str
    folder: str


class TraceSink(Protocol):
    """Where finished spans go to be kept and shown.

    Callers can rely on this:

    1. `export` returns None only when the trace store holds every span of
       the batch, in a form that outlives a kill of the store's process. The
       batch is of one chat, and a trace the store has nothing of yet is
       filed at `place`. A trace it holds some of stays where it is.
    2. A span whose `span_id` the store already holds changes nothing, so a
       batch may be sent again, in whole or in part, any number of times.
    3. Spans may be sent in any order. A child may arrive before its
       parent, and a parent may never arrive.
    4. An empty batch returns None and reaches nobody.
    5. A failure is a value. `timeout`, `unavailable`, `throttled` and
       `transient` mean the same batch may be tried again later. Any other
       kind means this batch will fail again, so stop. `effect` is
       `unknown` whenever the store may have taken some of the batch.
    6. `export` tries once. It does not retry, and does not wait beyond its
       own time limits. Waiting and trying again are the caller's.
    7. A cancel may land at any moment. The store then holds all of the
       batch, some of it or none.
    8. `leaves_this_mac` is set when the sink is built and never changes. It
       is false only when everything the sink sends goes to a loopback
       address, one that reaches only this Mac. A sink for which it is true
       sends nothing: spans hold the text of your chats.
    9. `clear_other_places` returns None only when none of the traces it is
       given is held at any other place than `place`. It takes out the whole
       chat that such a trace is held in, never a part of it. So the caller
       sends all of the chat again after it. A chat held at `place` already
       is left as it is, so the call may be made again any number of times.
    10. `forget` returns None only when the store holds no span filed for
       that chat, at any place. A store that held none also gives None, so
       it may be asked again any number of times. Spans of the chat exported
       later are kept as any other. Spans of an export that failed or was
       cancelled may still arrive, as 7 says.
    11. A failure of 9 or 10 means what a failure of `export` means, and a
       sink that leaves this Mac asks nobody.
    12. A folder that 9 or 10 took the last trace out of may be taken out
       too. It is made again by the next export to it.

    A sink calls nothing else in this repo: it never reads the log and
    never moves the cursor.
    """

    @property
    def leaves_this_mac(self) -> bool:
        """Whether anything this sink sends can reach another machine."""
        ...

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        """Hand the store spans of one chat, and say whether it holds them all."""
        ...

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        """Have the store delete a chat's spans held at any place but this one."""
        ...

    async def forget(self, chat_id: str) -> Failure | None:
        """Have the store delete every span filed for a chat, with all it holds."""
        ...
