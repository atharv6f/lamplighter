"""The request the builder gives, from a session's events and the front."""

import dataclasses

from lamplighter.core.context_build import build_request
from lamplighter.core.prompt_front import Front
from lamplighter.core.token_estimate import front_bytes, messages_bytes
from lamplighter.core.transcript import rebuild_messages
from lamplighter.ports import CacheHint, Failure, TextPart, ToolSpec, Usage
from tests.run_history import CONTEXT, SPEC, History, call

MODEL = SPEC.models[0]
FRONT = Front(
    (ToolSpec("wait", "Wait a while.", {"type": "object"}),),
    ("You are a made-up helper.", "Made-up order."),
)


def three_steps() -> History:
    history = History().start("What time is it?")
    for made in (call("call_a"), call("call_b")):
        history.request()
        history.reply(made, reason="tool_calls")
        history.ran(made)
    return history


def test_with_no_reduction_the_messages_are_the_rebuilt_history() -> None:
    events = three_steps().events
    built = build_request(events, FRONT, CONTEXT, MODEL)
    assert not isinstance(built, Failure), built
    assert built.front == FRONT
    assert built.messages == rebuild_messages(events)


def test_the_size_is_the_front_and_the_messages_and_with_no_count_is_at_two_bytes() -> (
    None
):
    events = three_steps().events
    built = build_request(events, FRONT, CONTEXT, MODEL)
    assert not isinstance(built, Failure), built
    messages = rebuild_messages(events)
    assert not isinstance(messages, Failure)
    size = front_bytes(FRONT.tools, FRONT.system) + messages_bytes(messages)
    assert built.size_bytes == size
    assert built.estimate == -(-size // 2)


def test_the_estimate_is_anchored_on_the_models_last_counted_request() -> None:
    history = History().start("What time is it?")
    history.step = 1
    asked = history.add(
        "model_request", {"deadline_ms": 1, "model_name": MODEL.name, "size_bytes": 1}
    )
    made = call("call_a")
    reply = history.reply(made, reason="tool_calls", usage=Usage(900, 0, 100, 5))
    history.events[-1] = dataclasses.replace(reply, cause=asked.event_id)
    history.ran(made)
    built = build_request(history.events, FRONT, CONTEXT, MODEL)
    assert not isinstance(built, Failure), built
    # 1,000 tokens for one byte, and every new byte at the larger rate.
    assert built.estimate == 1_000 + 1_000 * (built.size_bytes - 1)


def test_the_hints_are_as_many_as_the_models_profile_allows() -> None:
    events = three_steps().events
    none = build_request(events, FRONT, CONTEXT, MODEL)
    assert not isinstance(none, Failure) and none.cache_hints == ()
    profile = dataclasses.replace(MODEL.profile, cache_hints=4)
    hinted = build_request(
        events, FRONT, CONTEXT, dataclasses.replace(MODEL, profile=profile)
    )
    assert not isinstance(hinted, Failure)
    assert len(hinted.messages) == 5
    assert hinted.cache_hints == (
        CacheHint("system", 1),
        CacheHint("message", 2),
        CacheHint("message", 4),
    )


def test_the_request_carries_the_front_the_messages_and_the_steps_settings() -> None:
    built = build_request(three_steps().events, FRONT, CONTEXT, MODEL)
    assert not isinstance(built, Failure)
    request = built.request(1_000, 2_000, 3)
    assert (request.system, request.tools) == (FRONT.system, FRONT.tools)
    assert request.messages == built.messages
    assert request.cache_hints == built.cache_hints
    assert (request.max_output, request.deadline_ms, request.retries) == (
        1_000,
        2_000,
        3,
    )


def test_a_history_the_transcript_refuses_is_refused_the_same_way() -> None:
    history = History().start("What time is it?")
    # A user message whose text is not text does not fit its type.
    history.add("user_message", {"text": 3})
    refused = rebuild_messages(history.events)
    assert isinstance(refused, Failure) and refused.kind == "fatal"
    assert build_request(history.events, FRONT, CONTEXT, MODEL) == refused


def test_a_text_part_alone_is_counted_by_its_utf8() -> None:
    history = History().start("é")
    built = build_request(history.events, Front((), ()), CONTEXT, MODEL)
    assert not isinstance(built, Failure)
    assert built.messages[0].parts == (TextPart("é"),)
    assert (built.size_bytes, built.estimate) == (2, 1)
