"""What the Ollama client sends for a request."""

import dataclasses
import json
from typing import Any

from lamplighter.adapters.ollama.parts import render_request
from lamplighter.ports import (
    CacheHint,
    Message,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)
from tests.model_samples import BROKEN_TOOL_CALL, TOOL, TOOL_CALL
from tests.ollama.wire_text import MODEL, own_reasoning

SMALL = ModelRequest(
    system=("Be brief.", "Today is a made-up day."),
    messages=(Message(role="user", parts=(TextPart(text="Is the café open?"),)),),
    tools=(),
    max_output=64,
    cache_hints=(),
    deadline_ms=5_000,
    retries=0,
)


def sent(request: ModelRequest) -> dict[str, Any]:
    return json.loads(render_request(MODEL, 32_768, request, {}))


def with_parts(*parts: Any) -> ModelRequest:
    message = Message(role="assistant", parts=parts)
    return dataclasses.replace(SMALL, messages=(*SMALL.messages, message))


def test_a_small_request_becomes_exactly_these_bytes() -> None:
    expected = (
        '{"messages":[{"content":"Be brief.\\n\\nToday is a made-up day.",'
        '"role":"system"},'
        '{"content":"Is the café open?","role":"user"}],'
        '"model":"made-up:30b",'
        '"options":{"num_ctx":32768,"num_predict":64},'
        '"shift":false,"stream":true,"truncate":false}'
    )
    assert render_request(MODEL, 32_768, SMALL, {}) == expected.encode("utf-8")


def test_a_request_with_no_system_text_sends_no_system_message() -> None:
    messages = sent(dataclasses.replace(SMALL, system=()))["messages"]
    assert [message["role"] for message in messages] == ["user"]


def test_an_effort_of_none_turns_thinking_off_and_another_goes_as_its_word() -> None:
    assert sent(dataclasses.replace(SMALL, effort="none"))["think"] is False
    assert sent(dataclasses.replace(SMALL, effort="low"))["think"] == "low"


def test_a_request_that_leaves_it_to_the_model_never_asks_it_to_think() -> None:
    # Ollama refuses "think" for a model that cannot.
    assert "think" not in sent(SMALL)


def test_tools_go_as_functions() -> None:
    [tool] = sent(dataclasses.replace(SMALL, tools=(TOOL,)))["tools"]
    assert tool == {
        "type": "function",
        "function": {
            "name": TOOL.name,
            "description": TOOL.description,
            "parameters": TOOL.arguments_schema,
        },
    }


def test_a_reply_goes_back_with_its_text_its_thinking_and_its_calls() -> None:
    parts = (own_reasoning(), TextPart("The kettle "), TextPart("is on."), TOOL_CALL)
    assert sent(with_parts(*parts))["messages"][-1] == {
        "role": "assistant",
        "content": "The kettle is on.",
        "thinking": own_reasoning().text,
        "tool_calls": [
            {
                "id": "call_1",
                "function": {
                    "name": "read_file",
                    # An object, never the text other formats use.
                    "arguments": {"path": "notes.txt", "lines": 3},
                },
            }
        ],
    }


def test_reasoning_of_another_adapter_is_dropped() -> None:
    other = dataclasses.replace(own_reasoning(), made_by="another")
    reply = sent(with_parts(other, TextPart("Yes.")))["messages"][-1]
    assert reply == {"role": "assistant", "content": "Yes."}


def test_arguments_that_did_not_parse_go_back_as_an_empty_object() -> None:
    [call] = sent(with_parts(BROKEN_TOOL_CALL))["messages"][-1]["tool_calls"]
    assert call["function"]["arguments"] == {}


def test_a_result_names_its_call_and_its_tool_and_comes_before_the_users_text() -> None:
    called = Message(
        role="assistant",
        parts=(
            ToolCallPart(id="a", name="read_file", arguments={}),
            ToolCallPart(id="b", name="list_folder", arguments={}),
        ),
    )
    answered = Message(
        role="user",
        parts=(
            TextPart("Go on."),
            ToolResultPart(call_id="a", text="milk", is_error=False),
            ToolResultPart(call_id="b", text="notes", is_error=False),
        ),
    )
    request = dataclasses.replace(SMALL, messages=(called, answered))
    assert sent(request)["messages"][-3:] == [
        {
            "role": "tool",
            "tool_call_id": "a",
            "tool_name": "read_file",
            "content": "milk",
        },
        {
            "role": "tool",
            "tool_call_id": "b",
            "tool_name": "list_folder",
            "content": "notes",
        },
        {"role": "user", "content": "Go on."},
    ]


def test_a_result_whose_call_is_not_in_the_request_goes_without_a_name() -> None:
    result = ToolResultPart(call_id="gone", text="milk", is_error=False)
    request = dataclasses.replace(
        SMALL, messages=(Message(role="user", parts=(result,)),)
    )
    assert "tool_name" not in sent(request)["messages"][-1]


def test_cache_hints_are_not_sent() -> None:
    hinted = dataclasses.replace(SMALL, cache_hints=(CacheHint("system", 1),))
    assert sent(hinted) == sent(SMALL)
