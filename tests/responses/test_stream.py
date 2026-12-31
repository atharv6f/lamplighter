import json
from typing import Any

import httpx
import pytest

from lamplighter.adapters.responses import OPENAI
from lamplighter.core import fold_reply
from lamplighter.ports import (
    ErrorEvent,
    ModelEvent,
    ReasoningEvent,
    ReasoningTextEvent,
    StopEvent,
    TextEvent,
    ToolCallEvent,
    ToolCallPart,
    Usage,
    UsageEvent,
)
from tests.anthropic.fake_server import FakeServer
from tests.contract.model_clients import ask
from tests.model_samples import TOOL_CALL
from tests.responses.fake_server import client_for
from tests.responses.wire_text import (
    MODEL,
    call_item,
    created,
    ended,
    event,
    failed,
    item_done,
    own_reasoning,
    reasoning_item,
    summary_piece,
    text_piece,
)
from tests.streams import collect


def read(body: bytes) -> list[ModelEvent]:
    """Give the events of one call that the server answers with this stream."""
    answer = httpx.Response(200, content=body)
    return collect(client_for(FakeServer(answer), OPENAI), ask())


def the_stop(events: list[ModelEvent]) -> StopEvent:
    end = events[-1]
    assert isinstance(end, StopEvent)
    return end


def the_error(events: list[ModelEvent]) -> ErrorEvent:
    end = events[-1]
    assert isinstance(end, ErrorEvent)
    return end


def test_parts_are_counted_in_the_order_they_come() -> None:
    body = (
        created()
        + item_done(0, reasoning_item())
        + text_piece("Milk", 1)
        + text_piece(" and eggs.", 1)
        + item_done(2, call_item(TOOL_CALL))
        + ended()
    )
    assert read(body)[:-1] == [
        ReasoningEvent(index=0, part=own_reasoning(OPENAI)),
        TextEvent(index=1, text="Milk"),
        TextEvent(index=1, text=" and eggs."),
        ToolCallEvent(index=2, part=TOOL_CALL),
    ]


def test_each_text_of_a_message_is_a_part_of_its_own() -> None:
    body = text_piece("One.", 0, 0) + text_piece("Two.", 0, 1) + ended()
    assert read(body)[:-1] == [
        TextEvent(index=0, text="One."),
        TextEvent(index=1, text="Two."),
    ]


def test_a_text_with_no_words_makes_no_part() -> None:
    body = text_piece("") + item_done(1, call_item(TOOL_CALL)) + ended()
    assert read(body)[0] == ToolCallEvent(index=0, part=TOOL_CALL)


@pytest.mark.parametrize(
    ("body", "reason", "own_word"),
    [
        (text_piece("Milk.") + ended(), "end", "completed"),
        (item_done(0, call_item(TOOL_CALL)) + ended(), "tool_calls", "completed"),
        (ended("max_output_tokens"), "max_output", "max_output_tokens"),
        (ended("content_filter"), "refused", "content_filter"),
        (ended("made_up"), "other", "made_up"),
    ],
)
def test_the_end_becomes_one_of_five_words(
    body: bytes, reason: str, own_word: str
) -> None:
    stop = the_stop(read(created() + body))
    assert (stop.reason, stop.provider_reason) == (reason, own_word)
    assert stop.model_reported == MODEL


def test_a_refusal_is_given_as_text_and_ends_as_refused() -> None:
    piece = event(
        "response.refusal.delta", output_index=0, content_index=0, delta="No."
    )
    events = read(piece + ended())
    assert events[0] == TextEvent(index=0, text="No.")
    assert the_stop(events).reason == "refused"


def test_a_call_cut_off_by_the_output_limit_is_not_given() -> None:
    cut = {**call_item(TOOL_CALL), "status": "incomplete", "arguments": '{"pa'}
    events = read(item_done(0, cut) + ended("max_output_tokens"))
    assert [type(e) for e in events] == [StopEvent]


def test_arguments_that_are_not_json_keep_their_text() -> None:
    broken = {**call_item(TOOL_CALL), "arguments": '{"pa'}
    call = read(item_done(0, broken) + ended())[0]
    assert isinstance(call, ToolCallEvent)
    assert call.part.arguments is None
    assert call.part.raw_arguments == '{"pa'


def test_a_call_id_that_came_twice_is_replaced_by_a_made_one() -> None:
    twice = item_done(0, call_item(TOOL_CALL)) + item_done(1, call_item(TOOL_CALL))
    parts = fold_reply(read(twice + ended())).message.parts
    ids = [part.id for part in parts if isinstance(part, ToolCallPart)]
    assert ids[0] == TOOL_CALL.id
    assert len(set(ids)) == 2


def test_cached_tokens_are_taken_out_of_the_total() -> None:
    usage = Usage(input_uncached=100, cache_read=38_000, cache_write=1_500, output=80)
    assert read(ended(usage=usage))[0] == UsageEvent(usage)


def test_a_count_the_provider_did_not_send_stays_empty() -> None:
    response = {"status": "completed", "usage": {"input_tokens": 7}}
    assert read(event("response.completed", response=response))[0] == UsageEvent(
        Usage(input_uncached=7, cache_read=None, cache_write=None, output=None)
    )


def test_a_count_of_stored_tokens_left_out_is_none_stored() -> None:
    details = {"cached_tokens": 3}
    usage = {"input_tokens": 7, "input_tokens_details": details, "output_tokens": 2}
    body = event("response.completed", response={"status": "completed", "usage": usage})
    assert read(body)[0] == UsageEvent(
        Usage(input_uncached=4, cache_read=3, cache_write=0, output=2)
    )


@pytest.mark.parametrize(
    ("said", "charged"),
    [
        ({"cost": 0.0012344, "is_byok": False}, 1_234),
        ({"cost": 0}, 0),
        ({"cost": None}, None),
        ({"cost": "0.5"}, None),
        ({"cost": -1}, None),
        ({"cost": float("nan")}, None),
        ({"cost": float("inf")}, None),
        # With your own key at the company, its charge is apart from the fee.
        (
            {
                "cost": 0.001,
                "is_byok": True,
                "cost_details": {"upstream_inference_cost": 0.02},
            },
            21_000,
        ),
        ({"cost": 0.001, "is_byok": True}, None),
        ({"cost": 1.0, "cost_details": {"upstream_inference_cost": 2}}, 1_000_000),
    ],
)
def test_what_the_provider_charged_is_read_in_micro_dollars(
    said: dict[str, Any], charged: int | None
) -> None:
    body = event("response.completed", response={"status": "completed", "usage": said})
    assert read(body)[0] == UsageEvent(
        Usage(None, None, None, None, charged_micro_dollars=charged)
    )


def test_an_event_of_no_known_kind_is_passed_over_and_counted() -> None:
    body = (
        event("response.made_up")
        + event("response.in_progress")
        + item_done(0, {"type": "made_up"})
        + ended()
    )
    assert the_stop(read(body)).skipped == 2


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("server_error", "transient"),
        ("rate_limit_exceeded", "throttled"),
        ("insufficient_quota", "out_of_credit"),
        ("context_length_exceeded", "too_large"),
        ("invalid_prompt", "invalid_input"),
        ("made_up", "transient"),
    ],
)
def test_a_failure_part_way_keeps_the_text_and_names_its_kind(
    code: str, kind: str
) -> None:
    events = read(created() + text_piece("Milk") + failed(code))
    assert events[0] == TextEvent(index=0, text="Milk")
    assert the_error(events).failure.kind == kind
    assert the_error(events).model_reported == MODEL


@pytest.mark.parametrize(
    "fields",
    [
        {"code": "rate_limit_exceeded", "message": "Made up."},
        {"error": {"code": 429, "message": "Made up."}},
        {"error": {"code": "429", "message": "Made up."}},
    ],
    ids=["as documented", "under a name of its own", "a status as text"],
)
def test_an_error_event_ends_the_reply(fields: dict[str, Any]) -> None:
    assert the_error(read(event("error", **fields))).failure.kind == "throttled"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        created() + text_piece("Milk"),
        b"data: not json\n\n",
        event("response.output_text.delta", delta=3),
        event("response.output_item.done", item=None),
        item_done(0, {"type": "function_call", "name": "read_file"}),
        event("response.completed", response="whole"),
        f"data: {json.dumps({'delta': 'Milk'})}\n\n".encode(),
    ],
)
def test_a_stream_that_is_not_as_documented_ends_with_a_failure(body: bytes) -> None:
    assert the_error(read(body)).failure.kind == "transient"


def test_a_summary_comes_as_it_is_written_and_as_the_whole_part_has_it() -> None:
    item = reasoning_item()
    item["summary"] = [{"type": "summary_text", "text": t} for t in ("One.", "Two.")]
    events = read(
        created()
        + summary_piece("On")
        + summary_piece("e.")
        + summary_piece("Two.", summary=1)
        + item_done(0, item)
        + text_piece("Milk.", 1)
        + ended()
    )
    *pieces, whole, text, _ = events
    assert pieces == [
        ReasoningTextEvent(0, "On"),
        ReasoningTextEvent(0, "e."),
        ReasoningTextEvent(0, "\n\nTwo."),
    ]
    assert isinstance(whole, ReasoningEvent)
    assert (whole.index, whole.part.text) == (0, "One.\n\nTwo.")
    assert text == TextEvent(1, "Milk.")


def test_thinking_told_in_full_comes_as_it_is_written_too() -> None:
    piece = event(
        "response.reasoning_text.delta", output_index=0, content_index=0, delta="Look."
    )
    assert read(created() + piece)[0] == ReasoningTextEvent(0, "Look.")
