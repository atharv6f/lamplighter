"""How the lines of one of Ollama's streams become model events."""

import dataclasses

import httpx
import pytest

from lamplighter.ports import (
    ErrorEvent,
    ModelEvent,
    ModelRequest,
    ReasoningEvent,
    ReasoningTextEvent,
    StopEvent,
    TextEvent,
    ToolCallEvent,
    Usage,
    UsageEvent,
)
from tests.anthropic.fake_server import FakeServer
from tests.contract.model_clients import ask
from tests.ollama.fake_server import client_for
from tests.ollama.wire_text import MODEL, any_line, call, last, line
from tests.streams import collect

WITH_TOOLS = ask()
COUNTS = {
    "prompt_eval_count": 90,
    "prompt_eval_cached_count": 70,
    "eval_count": 8,
}


def play(body: bytes, request: ModelRequest = WITH_TOOLS) -> list[ModelEvent]:
    return collect(client_for(FakeServer(httpx.Response(200, content=body))), request)


def no_tools() -> ModelRequest:
    return dataclasses.replace(WITH_TOOLS, tools=())


def failed(events: list[ModelEvent]) -> ErrorEvent:
    end = events[-1]
    assert isinstance(end, ErrorEvent)
    return end


def test_a_reply_that_thinks_speaks_and_calls_comes_in_that_order() -> None:
    body = (
        line({"thinking": "It is in "})
        + line({"thinking": "the file."})
        + line({"content": "I will "})
        + line({"content": "look."})
        + line({"tool_calls": [call("read_file", {"path": "list.txt"}, "one")]})
        + line({"tool_calls": [call("read_file", {"path": "b.txt"}, "two")]})
        + last(counts=COUNTS)
    )
    *pieces, thought, first, second, one, two, usage, stop = play(body)
    assert pieces == [
        ReasoningTextEvent(0, "It is in "),
        ReasoningTextEvent(0, "the file."),
    ]
    assert isinstance(thought, ReasoningEvent)
    assert (thought.index, thought.part.text) == (0, "It is in the file.")
    assert thought.part.made_by == "ollama"
    assert (first, second) == (TextEvent(1, "I will "), TextEvent(1, "look."))
    assert isinstance(one, ToolCallEvent)
    assert (one.index, one.part.id, one.part.name) == (2, "one", "read_file")
    assert one.part.arguments == {"path": "list.txt"}
    assert isinstance(two, ToolCallEvent)
    assert (two.index, two.part.id) == (3, "two")
    assert usage == UsageEvent(Usage(20, 70, 0, 8))
    # Ollama says "stop" for a reply that made calls.
    assert stop == StopEvent("tool_calls", "stop", MODEL, 0)


def test_the_thinking_before_a_call_comes_before_it() -> None:
    body = (
        line({"thinking": "I need the file."})
        + line({"tool_calls": [call("read_file", {"path": "list.txt"}, "one")]})
        + last(counts=COUNTS)
    )
    _, thought, one, *_ = play(body)
    assert isinstance(thought, ReasoningEvent)
    assert isinstance(one, ToolCallEvent)
    assert (thought.index, one.index) == (0, 1)


def test_one_line_may_hold_the_end_of_the_thinking_and_the_first_text() -> None:
    events = play(
        line({"thinking": "Easy."})
        + line({"thinking": " Yes.", "content": "Y"})
        + last()
    )
    _, _, thought, text, *_ = events
    assert isinstance(thought, ReasoningEvent)
    assert thought.part.text == "Easy. Yes."
    assert text == TextEvent(1, "Y")


def test_text_on_the_last_line_is_kept() -> None:
    body = line({"content": "Milk."}, done=True, done_reason="stop")
    assert play(body)[0] == TextEvent(0, "Milk.")


@pytest.mark.parametrize(
    ("said", "reason"),
    [("stop", "end"), ("length", "max_output"), ("unload", "other")],
)
def test_each_reason_to_stop_maps_to_one(said: str, reason: str) -> None:
    stop = play(line({"content": "Milk"}) + last(said))[-1]
    assert isinstance(stop, StopEvent)
    assert (stop.reason, stop.provider_reason) == (reason, said)


def test_a_reply_cut_after_a_call_was_cut() -> None:
    body = line({"tool_calls": [call("read_file", {})]}) + last("length")
    stop = play(body)[-1]
    assert isinstance(stop, StopEvent)
    assert stop.reason == "max_output"


@pytest.mark.parametrize(
    "counts", [{}, {"eval_count": 8}, {"prompt_eval_count": 90, "eval_count": 8}]
)
def test_counts_that_do_not_say_what_was_cached_are_unknown_never_zero(
    counts: dict[str, int],
) -> None:
    usage = play(line({"content": "Milk"}) + last(counts=counts))[-2]
    assert usage == UsageEvent(Usage(None, None, None, counts.get("eval_count")))


def test_calls_with_no_id_get_made_ones_that_the_same_reply_gives_again() -> None:
    calls = [call("read_file", {}, None), call("read_file", {}, None)]
    body = line({"tool_calls": calls}) + last()
    ids = [e.part.id for e in play(body) if isinstance(e, ToolCallEvent)]
    assert len(set(ids)) == 2
    assert ids == [e.part.id for e in play(body) if isinstance(e, ToolCallEvent)]


def test_an_error_line_ends_the_reply_and_what_follows_is_not_read() -> None:
    body = line({"content": "Milk"}) + any_line({"error": "made up"}) + last()
    text, end = play(body)
    assert text == TextEvent(0, "Milk")
    assert isinstance(end, ErrorEvent)
    assert end.failure.kind == "transient"
    assert end.failure.detail["provider_message"] == "made up"


def test_a_stream_that_stops_before_its_last_line_failed() -> None:
    end = failed(play(line({"content": "Milk"})))
    assert end.failure.kind == "transient"
    assert "unreadable" in end.failure.detail


@pytest.mark.parametrize(
    "body",
    [
        b"not json\n",
        b"[1]\n",
        line({"tool_calls": ["read_file"]}),
        line({"tool_calls": [{"id": "a"}]}),
        line({"tool_calls": [{"function": {"arguments": {}}}]}),
    ],
)
def test_a_line_that_cannot_be_read_ends_the_reply(body: bytes) -> None:
    end = failed(play(body + last()))
    assert end.failure.kind == "transient"
    assert "unreadable" in end.failure.detail


def test_arguments_that_are_not_an_object_are_kept_as_text() -> None:
    [made, *_] = play(line({"tool_calls": [call("read_file", ["é"])]}) + last())
    assert isinstance(made, ToolCallEvent)
    assert made.part.arguments is None
    assert made.part.raw_arguments == '["é"]'


def test_a_call_the_server_left_in_the_text_failed_and_is_not_tried_again() -> None:
    body = line({"content": "So <tool_"}) + line({"content": "call>read"}) + last()
    server = FakeServer(httpx.Response(200, content=body))
    events = collect(client_for(server), dataclasses.replace(WITH_TOOLS, retries=2))
    assert failed(events).failure.detail == {"model_output": "call_markup"}
    assert len(server.requests) == 1


def test_markup_inside_a_line_with_no_tools_offered_is_a_whole_reply() -> None:
    body = line({"content": "It writes <tool_call> first."}) + last()
    assert isinstance(play(body, no_tools())[-1], StopEvent)
