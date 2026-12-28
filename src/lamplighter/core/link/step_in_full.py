"""One step in full, from its session's saved events: the call, its result, its words.

A step's id names the reply it came in, by that reply's seq in its
session, and the call's place among the reply's calls. Everything here is
read from what the lane saved: the call's arguments as the model wrote
them, the result the lane saved for the model, and the model's own words
in the same reply, which nothing checks.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.answered_calls import as_it_ran
from lamplighter.core.event_types import (
    APPROVAL_ASKED,
    MODEL_RESPONSE,
    TOOL_INTENT,
    TOOL_RESULT,
)
from lamplighter.core.harness_texts import without_repeat_warning
from lamplighter.core.link.marked_text import marked_up_to_limit
from lamplighter.core.link.project_message import image_records
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.core.session_images import own_images
from lamplighter.ports import (
    BlobHandle,
    Event,
    ReasoningPart,
    TextPart,
    ToolCallPart,
    from_stored,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue

_READ_FILE = "read_file"
# The start of a line read_file gave: its number, right-aligned, then a tab.
_NUMBERED_LINE = re.compile(r"^ *[0-9]+\t", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class StepPlace:
    """Where a step's call is saved: its session, its reply's seq, its place."""

    session_id: str
    reply_seq: int
    call_index: int


def step_place(step_id: str) -> StepPlace | None:
    """Give the place a step id names, or None when it names none."""
    parts = step_id.rsplit("/", 2)
    if len(parts) != 3 or not all(part.isdigit() for part in parts[1:]):
        return None
    session_id, reply_seq, call_index = parts
    return StepPlace(session_id, int(reply_seq), int(call_index))


def step_in_full(
    step: records.StepItem,
    events: Sequence[Event],
    summarized_by: frozenset[str],
    head: int,
) -> records.RunStepReturns:
    """Give the step with its call, result and the model's words.

    `events` are the step's session's events up to `head`, which the step
    was folded from: the fold makes a step only from a saved reply it
    read, so that reply is among them. `summarized_by` names the model
    adapters whose saved reasoning is a summary the provider wrote, not the
    model's thinking itself.
    """
    place = step_place(step.id)
    reply = None if place is None else _reply_at(events, place)
    if place is None or reply is None:
        raise ValueError(f"the step {step.id} names no saved reply")
    # The fold made the step from this reply's calls, so its place is one.
    call = tool_calls(reply)[place.call_index]
    result = _event_of_call(events, TOOL_RESULT, step.run, call.id)
    intent = _event_of_call(events, TOOL_INTENT, step.run, call.id)
    ran = call if intent is None else as_it_ran(call, intent.payload)
    words, summary = _model_words(reply, summarized_by)
    return records.RunStepReturns(
        step=step,
        arguments=_as_they_ran(call, ran),
        asked_arguments=None if ran is call else _arguments(call),
        result=None if result is None else _result_text(result, step),
        result_failed=result is not None and result.payload.get("is_error") is True,
        images=None if result is None else image_records(own_images(result.payload)),
        model_words=words,
        words_are_summary=summary,
        question=_question_of(events, step.run, place),
        effect=None if intent is None else _whole_number(intent, "effect_id"),
        at_pos=head,
    )


def _reply_at(events: Sequence[Event], place: StepPlace) -> Reply | None:
    for event in events:
        # A side log never holds a reply, so a seq of the session's own
        # stream names it.
        if event.seq == place.reply_seq and event.type == MODEL_RESPONSE:
            return from_stored(Reply, event.payload)
    return None


def _event_of_call(
    events: Sequence[Event], kind: str, run_id: str, call_id: str
) -> Event | None:
    for event in events:
        if (
            event.type == kind
            and event.run_id == run_id
            and event.payload.get("call_id") == call_id
        ):
            return event
    return None


def _arguments(call: ToolCallPart) -> tuple[records.Argument, ...]:
    # A call whose arguments did not parse never ran, and has none to name.
    found = call.arguments or {}
    return tuple(
        records.Argument(
            name=name, value=marked_up_to_limit(_as_text(value), "model", None)
        )
        for name, value in found.items()
    )


def _as_they_ran(call: ToolCallPart, ran: ToolCallPart) -> tuple[records.Argument, ...]:
    # Those you wrote are yours, and the rest the model's.
    before = {each.name: each.value.text for each in _arguments(call)}
    return tuple(
        each
        if before.get(each.name) == each.value.text
        else replace(each, value=replace(each.value, source="you"))
        for each in _arguments(ran)
    )


def _as_text(value: JsonValue) -> str:
    # A string is shown as it is, and any other value as its JSON.
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _result_text(result: Event, step: records.StepItem) -> records.MarkedText:
    # The text is what the tool gave. A cut result names the blob its whole
    # output was kept in. A result read from outside is marked so; any other
    # came from the tool, which the harness ran.
    saved = result.payload.get("text")
    text = saved if isinstance(saved, str) else ""
    if result.payload.get("outside") is True:
        text = _outside_words(text)
    source: records.TextSource = "outside" if step.read_outside else "harness"
    shown = marked_up_to_limit(text, source, _whole_of(result))
    if step.tool != _READ_FILE:
        return shown
    return replace(shown, unseen=_without_number_tabs(shown))


def _outside_words(saved: str) -> str:
    # Text from outside is saved wrapped for the model, as one JSON object
    # that names its writer. The owner is told that in the text's source, so
    # they read the words alone: a line break as one, and a hidden character
    # as itself, so that it is marked, where the wrapper spells it as `\u0007`.
    try:
        wrapper: JsonValue = json.loads(without_repeat_warning(saved))
    except ValueError:
        return saved
    words = wrapper.get("outside_text") if isinstance(wrapper, dict) else None
    return words if isinstance(words, str) else saved


def _without_number_tabs(shown: records.MarkedText) -> tuple[records.Unseen, ...]:
    # read_file sets each line's number off from the line with a tab of
    # its own. That tab is the tool's layout, not the file's, so it is not
    # named as a character of the file a reader cannot see.
    layout = {match.end() - 1 for match in _NUMBERED_LINE.finditer(shown.text)}
    return tuple(unseen for unseen in shown.unseen if unseen.start not in layout)


def _whole_of(result: Event) -> records.BlobRef | None:
    # A read never fails on what was saved: a field it cannot read names
    # no blob.
    saved = result.payload.get("full_output")
    if not isinstance(saved, dict):
        return None
    try:
        handle = from_stored(BlobHandle, saved)
    except ValueError:
        return None
    return records.BlobRef(id=handle.sha256, bytes=handle.size)


def _model_words(
    reply: Reply, summarized_by: frozenset[str]
) -> tuple[records.MarkedText | None, bool]:
    # The model's text and reasoning in the reply that made the call, in
    # the order it wrote them.
    texts: list[str] = []
    summary = False
    for part in reply.message.parts:
        if isinstance(part, TextPart) and part.text:
            texts.append(part.text)
        elif isinstance(part, ReasoningPart) and part.text:
            texts.append(part.text)
            summary = summary or part.made_by in summarized_by
    if not texts:
        return None, False
    return marked_up_to_limit("\n\n".join(texts), "model", None), summary


def _question_of(events: Sequence[Event], run_id: str, place: StepPlace) -> str | None:
    for event in events:
        payload = event.payload
        if (
            event.type == APPROVAL_ASKED
            and event.run_id == run_id
            and payload.get("reply_seq") == place.reply_seq
            and place.call_index in _places_asked(payload)
        ):
            approval = payload.get("approval_id")
            return approval if isinstance(approval, str) else None
    return None


def _places_asked(payload: JsonObject) -> list[JsonValue]:
    # A question for several changes keeps the first one's place, and the
    # others' in `also`.
    also = payload.get("also")
    others = also if isinstance(also, list) else []
    asked = (each for each in (payload, *others) if isinstance(each, dict))
    return [each.get("call_index") for each in asked]


def _whole_number(event: Event, key: str) -> int | None:
    value = event.payload.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None
