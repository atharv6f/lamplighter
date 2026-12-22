"""`rerun.ask_again`: send one saved request to its model again, and show the answer.

The request is built again from the log exactly as `record.sent` shows
it, and is sent only when it is the one that was sent. It goes to the
model the step named, from the settings the service runs on, once, with
no retry. No tool the answer asks for is run, and nothing of it is saved:
only what a paid call spent, so the day's caps count it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.app.chosen_routes import on_this_mac
from lamplighter.app.link.act_runner import Plan, Started
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.record_sent import StepSent, step_sent
from lamplighter.app.link.wire_reruns import Asker, RerunParts
from lamplighter.app.model_settings import ModelEntry
from lamplighter.app.spend_note import spend_noted
from lamplighter.core import (
    cost_micro_dollars,
    service_session_started,
    session_is_private,
)
from lamplighter.core.ask_once import Stopped, ask_once
from lamplighter.core.event_types import COMPACTION, MODEL_REQUEST, MODEL_RESPONSE
from lamplighter.core.link import Difference, marked, marked_up_to_limit
from lamplighter.core.link.levels_reruns import MODEL, PAID
from lamplighter.core.reply import Reply
from lamplighter.core.run_compare import call_key
from lamplighter.core.vetted_name import reply_tool_calls
from lamplighter.ports import (
    RUN_STARTED,
    ActChange,
    CacheHint,
    ErrorEvent,
    Event,
    Failure,
    JsonObject,
    JsonValue,
    ModelRequest,
    ServiceEvents,
    TextPart,
    ToolCallPart,
    Usage,
    from_stored,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_wire import to_wire

# Who a `spend_noted` of this call says spent it.
BY = "rerun.ask_again"
GONE = "This step's model, {name}, is not in the settings the service runs on."
STAYS = (
    "This run was private, or you keep all work on this Mac, and this step's"
    " model is paid: it is asked again only on a model on this Mac."
)
DOWN = "The model on this Mac, {name}, has not answered for a while."
CAP = "Today's cap is reached, so no paid model is asked."
MOVED = (
    "This step's settings entry, {name}, now names another model, so the"
    " step cannot be sent again to the model it was sent to."
)
NOT_WHOLE = (
    "This step was saved before requests kept their output allowance and"
    " cache marks, so it cannot be sent again exactly as it was."
)
NO_CLIENT = "No key for {name} is held: add it in Settings and start the service again."
NOT_HERE = "This service does not ask models again."
_NO_COUNTS = Usage(input_uncached=None, cache_read=None, cache_write=None, output=None)


async def rerun_ask_again(
    context: LinkContext, params: records.RerunAskAgainParams, client: str
) -> Plan | Refusal | Failure:
    """Plan to send the run's `step`th model call again: at once here, else a press.

    A paid model's press challenge says what the call cost when it was
    first sent.
    """
    del client
    asker = context.own.get(RerunParts).asker
    if asker is None:
        return refusal("not_offered", NOT_HERE)
    found = await step_sent(context, params.run, params.step)
    if isinstance(found, Refusal | Failure):
        return found
    entry = _entry(asker, found.asked.payload)
    if isinstance(entry, Refusal):
        return entry
    request = _request(found)
    if request is None:
        return refusal("no_such", NOT_WHOLE)
    here = on_this_mac(entry)
    held = await _held(asker, entry, here, _private(found.events, params.run))
    if held is not None:
        return held
    if not await _has_client(asker, entry):
        return refusal("not_offered", NO_CLIENT.format(name=entry.name))
    saved = _reply_of(found.events, found.asked)
    asking = _Asking(asker, entry, request, saved, here)
    return Plan(
        way=Started(asking.work),
        state="",
        differences=(Difference(MODEL, None, entry.name),),
        facts={PAID: not here},
        statement=() if here else (marked(_first_cost(saved), "harness"),),
    )


def _entry(asker: Asker, asked: JsonObject) -> ModelEntry | Refusal:
    # The settings entry the step named, which must still name the model
    # the step was sent to: else the call would go to another model.
    name = asked.get("model_name")
    entry = next((e for e in asker.entries if e.name == name), None)
    if entry is None:
        return refusal("no_such", GONE.format(name=name))
    called = (asked.get("provider"), asked.get("model"))
    if called != (entry.profile.adapter, entry.profile.model):
        return refusal("no_such", MOVED.format(name=name))
    return entry


async def _has_client(asker: Asker, entry: ModelEntry) -> bool:
    # A paid model whose key is not held has no client: refused before
    # the challenge, rather than after you confirm.
    models = asker.models()
    try:
        return entry.name in models.clients
    finally:
        await models.close()


async def _held(
    asker: Asker, entry: ModelEntry, here: bool, private: bool
) -> Refusal | Failure | None:
    # What keeps the call from being made now: a private run's step goes
    # only to this Mac, a model on this Mac must be up, a paid one must
    # be within today's caps.
    if here:
        if entry.name in asker.models_down():
            return refusal("local_model_down", DOWN.format(name=entry.name))
        return None
    if private or asker.keep_here():
        return refusal("private_stays", STAYS)
    reached = await asker.caps()
    if isinstance(reached, Failure):
        return reached
    if reached.micro_dollars is not None or reached.runs is not None:
        return refusal("cap_reached", CAP)
    return None


def _private(events: Sequence[Event], run_id: str) -> bool:
    # As the run loop reads it: a private session, a run that was private,
    # or one asked to use only the model on this Mac. Read strictly: a run
    # whose start does not say it was not private is.
    if session_is_private(events):
        return True
    for event in events:
        if event.type == RUN_STARTED and event.run_id == run_id:
            started = event.payload
            return started.get("private") is not False or bool(
                started.get("on_this_mac")
            )
    return True


def _reply_of(events: Sequence[Event], asked: Event) -> Event | None:
    # The reply saved for the call, which names its request as its cause.
    for event in events:
        if event.cause == asked.event_id and event.type in (MODEL_RESPONSE, COMPACTION):
            return event
    return None


def _request(found: StepSent) -> ModelRequest | None:
    # The request whole, as the step sent it: what the request event saved
    # with the front and history built again. None for a step saved before
    # the output and the hints were.
    asked = found.asked.payload
    output, hints, deadline = (
        asked.get("max_output"),
        asked.get("cache_hints"),
        asked.get("deadline_ms"),
    )
    if not isinstance(output, int) or not isinstance(hints, list):
        return None
    try:
        marks = tuple(from_stored(CacheHint, hint) for hint in hints)
    except ValueError:
        return None
    return ModelRequest(
        system=found.sent.front.system,
        messages=found.sent.messages,
        tools=found.sent.front.tools,
        max_output=output,
        cache_hints=marks,
        deadline_ms=deadline if isinstance(deadline, int) else 120_000,
        # One call: what the model answers to this request, once.
        retries=0,
        # A summary's request asks for no reasoning, as the run asked.
        reasoning_allowed=found.asked.type == MODEL_REQUEST,
    )


def _first_cost(saved: Event | None) -> str:
    cost = None if saved is None else saved.payload.get("cost_micro_dollars")
    if not isinstance(cost, int):
        return (
            "This asks a paid model. What this call cost when it was first sent"
            " is not known."
        )
    # Sent again soon, the request's front is often still in the
    # provider's cache, which bills it at a fraction of the first price.
    return (
        "This asks a paid model. When it was first sent this call cost"
        f" ${cost / 1_000_000:.4f}. Asking again costs about that, or less"
        " while the provider still holds the prompt in its cache."
    )


@dataclass(frozen=True)
class _Asking:
    """One call sent again, as long work."""

    asker: Asker
    entry: ModelEntry
    request: ModelRequest
    saved: Event | None
    here: bool

    async def work(self, progress: Progress) -> JsonValue | Refusal | Failure:
        await progress.step(None, None, "Asking the model again.")
        models = self.asker.models()
        try:
            client = models.clients.get(self.entry.name)
            if client is None:
                return refusal("not_offered", NO_CLIENT.format(name=self.entry.name))
            reply = await ask_once(client, self.request, lambda: progress.cancel_asked)
        finally:
            await models.close()
        if isinstance(reply, Stopped):
            return await self._stopped(reply)
        cost = self._cost(reply.usage)
        if not self.here:
            noted = await self._noted(cost)
            if noted is not None:
                return noted
        if isinstance(reply.end, ErrorEvent):
            return self._unanswered(reply.end)
        return to_wire(self._asked_again(reply, cost))

    async def _stopped(self, stopped: Stopped) -> Failure | None:
        # A paid request that went out may have been billed, so it is
        # counted, as a call with no price when no counts came.
        if self.here or not stopped.sent:
            return None
        return await self._noted(self._cost(stopped.usage))

    def _cost(self, usage: Usage | None) -> int | None:
        # A model on this Mac is priced at 0; a paid one with no prices
        # has no cost.
        prices = self.entry.named().prices
        if prices is None:
            return None
        return cost_micro_dollars(usage or _NO_COUNTS, prices)

    async def _noted(self, cost: int | None) -> Failure | None:
        # Saved before the answer is shown, so the caps count what was spent.
        at = utc_text(self.asker.clock.now())
        service = ServiceEvents(
            service_session_started(at), (spend_noted(cost, 0, BY, at),)
        )
        saved = await self.asker.acts.save(None, ActChange(service=service))
        return saved if isinstance(saved, Failure) else None

    def _unanswered(self, end: ErrorEvent) -> Refusal:
        why = f"The model did not answer: {end.failure.message}"
        if self.here and end.failure.kind == "unavailable":
            return refusal("local_model_down", why)
        return refusal("service_fault", why)

    def _asked_again(self, reply: Reply, cost: int | None) -> records.AskedAgain:
        parts = reply.message.parts
        text = "".join(part.text for part in parts if isinstance(part, TextPart))
        calls = [part for part in parts if isinstance(part, ToolCallPart)]
        # With no saved reply, as for a call stopped part way, there is
        # nothing it could be the same as.
        before = None if self.saved is None else reply_tool_calls(self.saved)
        now = [
            call_key(
                {
                    "name": call.name,
                    "arguments": call.arguments,
                    "raw_arguments": call.raw_arguments,
                }
            )
            for call in calls
        ]
        return records.AskedAgain(
            reply=marked_up_to_limit(text, "model", None),
            calls=tuple(call.name for call in calls),
            same=before is not None and now == [call_key(c) for c in before],
            cost=cost,
            first_reply=None
            if self.saved is None
            else marked_up_to_limit(_saved_words(self.saved), "model", None),
            first_calls=None
            if before is None
            else tuple(
                name for call in before if isinstance(name := call.get("name"), str)
            ),
        )


def _saved_words(saved: Event) -> str:
    # What the saved reply wrote, its text parts in order, as the answer
    # this time is joined.
    message = saved.payload.get("message")
    if not isinstance(message, Mapping):
        return ""
    parts = cast(JsonObject, message).get("parts")
    if not isinstance(parts, list):
        return ""
    return "".join(
        text
        for part in parts
        if isinstance(part, dict)
        and part.get("kind") == "text"
        and isinstance(text := part.get("text"), str)
    )
