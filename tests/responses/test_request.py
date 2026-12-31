import dataclasses
import json
from typing import Any

import pytest

from lamplighter.adapters.responses import CHATGPT, OPENAI, OPENROUTER, Provider
from lamplighter.adapters.responses.parts import render_request
from lamplighter.ports import (
    Message,
    ModelRequest,
    Part,
    ReasoningPart,
    TextPart,
    ToolResultPart,
)
from tests.contract.model_clients import ask
from tests.model_samples import BROKEN_TOOL_CALL, REASONING, TOOL, TOOL_CALL
from tests.responses.wire_text import MODEL, own_reasoning

QUESTION = Message(role="user", parts=(TextPart(text="What is on my list?"),))
TEXT = TextPart(text="I will look.")


def body(request: ModelRequest, provider: Provider = OPENAI) -> dict[str, Any]:
    return json.loads(render_request(provider, MODEL, request, {}))


def items_after(*parts: Part, provider: Provider = OPENAI) -> list[Any]:
    """Give the items of an assistant message with these parts."""
    asked = dataclasses.replace(
        ask(), system=(), messages=(QUESTION, Message(role="assistant", parts=parts))
    )
    return body(asked, provider)["input"][1:]


def test_an_effort_is_sent_with_the_reasoning_settings() -> None:
    assert "reasoning" not in body(ask())
    asked = dataclasses.replace(ask(), effort="xhigh")
    assert body(asked) == {**body(ask()), "reasoning": {"effort": "xhigh"}}


def test_a_small_request_becomes_exactly_this_body() -> None:
    assert body(ask()) == {
        "model": MODEL,
        "input": [
            {
                "type": "message",
                "role": "system",
                "content": "You are a careful helper.",
            },
            {"type": "message", "role": "user", "content": "What is on my list?"},
        ],
        "tools": [
            {
                "type": "function",
                "name": TOOL.name,
                "description": TOOL.description,
                "parameters": TOOL.arguments_schema,
                "strict": False,
            }
        ],
        "max_output_tokens": 500,
        "stream": True,
        "store": False,
        "include": ["reasoning.encrypted_content"],
    }


def test_a_request_with_no_tools_names_none() -> None:
    assert "tools" not in body(dataclasses.replace(ask(), tools=()))


def test_openrouter_is_told_to_use_no_company_that_keeps_what_it_is_sent() -> None:
    assert body(ask(), OPENROUTER)["provider"] == {"data_collection": "deny"}


def test_the_same_request_gives_the_same_bytes() -> None:
    assert render_request(OPENAI, MODEL, ask(), {}) == render_request(
        OPENAI, MODEL, ask(), {}
    )


def test_words_before_a_tool_call_go_back_as_commentary() -> None:
    message, call = items_after(TEXT, TOOL_CALL)
    assert message == {
        "type": "message",
        "role": "assistant",
        "content": "I will look.",
        "phase": "commentary",
    }
    assert call["type"] == "function_call"
    assert call["call_id"] == TOOL_CALL.id
    assert call["name"] == TOOL_CALL.name
    assert json.loads(call["arguments"]) == TOOL_CALL.arguments


def test_words_that_end_a_turn_go_back_as_the_answer() -> None:
    assert [item["phase"] for item in items_after(TEXT)] == ["final_answer"]


def test_arguments_that_did_not_parse_go_back_as_json() -> None:
    [call] = items_after(BROKEN_TOOL_CALL)
    assert isinstance(json.loads(call["arguments"]), dict)


def test_a_plan_is_asked_in_the_form_openai_takes_from_one() -> None:
    asked = body(ask(), CHATGPT)
    assert "max_output_tokens" not in asked
    assert asked["input"][0]["role"] == "developer"
    plain = body(ask())
    [group] = asked["tools"]
    assert (group["type"], group["name"]) == ("namespace", "lamplighter")
    assert group["tools"] == plain["tools"]
    assert "tools" not in body(dataclasses.replace(ask(), tools=()), CHATGPT)


def test_a_call_of_a_grouped_tool_goes_back_with_its_groups_name() -> None:
    [call] = items_after(TOOL_CALL, provider=CHATGPT)
    assert call["namespace"] == "lamplighter"
    [plain] = items_after(TOOL_CALL)
    assert {**plain, "namespace": "lamplighter"} == call


@pytest.mark.parametrize("provider", [OPENAI, OPENROUTER], ids=lambda p: p.name)
def test_reasoning_goes_back_as_it_came_in_its_place(provider: Provider) -> None:
    own = own_reasoning(provider)
    first, _ = items_after(own, TOOL_CALL, provider=provider)
    assert first == own.opaque["item"]


@pytest.mark.parametrize(
    "other",
    [
        REASONING,
        own_reasoning(OPENROUTER),
        dataclasses.replace(
            own_reasoning(OPENAI),
            opaque={**own_reasoning(OPENAI).opaque, "model": "made-up-other"},
        ),
    ],
    ids=["another adapter", "another provider", "another model"],
)
def test_reasoning_only_its_own_model_can_open_is_left_out(
    other: ReasoningPart,
) -> None:
    assert [item["type"] for item in items_after(other, TOOL_CALL)] == ["function_call"]


def test_reasoning_that_nothing_follows_is_left_out() -> None:
    own = own_reasoning(OPENAI)
    assert [item["type"] for item in items_after(own, TEXT, own)] == [
        "reasoning",
        "message",
    ]
    assert items_after(own) == []


def test_tool_results_come_before_the_users_text() -> None:
    parts = (
        TextPart(text="Go on."),
        ToolResultPart(call_id="call_1", text="milk", is_error=False),
    )
    asked = dataclasses.replace(
        ask(), system=(), messages=(Message(role="user", parts=parts),)
    )
    assert body(asked)["input"] == [
        {"type": "function_call_output", "call_id": "call_1", "output": "milk"},
        {"type": "message", "role": "user", "content": "Go on."},
    ]
