import dataclasses
import json
from typing import Any

import pytest

from lamplighter.adapters.anthropic.request import (
    front_of,
    render_count_request,
    render_request,
)
from lamplighter.ports import (
    CacheHint,
    Effort,
    Message,
    ModelRequest,
    ReasoningPart,
    TextPart,
    ToolResultPart,
)
from tests.model_samples import BROKEN_TOOL_CALL, REQUEST, TOOL, TOOL_CALL

SEALED = {"type": "thinking", "thinking": "", "signature": "bWFkZS11cA=="}
FOREIGN_REASONING = ReasoningPart(text="", made_by="scripted", opaque={"sealed": "x"})

SMALL = ModelRequest(
    system=("Be brief.",),
    messages=(Message(role="user", parts=(TextPart(text="Is the café open?"),)),),
    tools=(),
    max_output=64,
    cache_hints=(),
    deadline_ms=1_000,
    retries=0,
)


def own_reasoning(front: str, block: Any = SEALED) -> ReasoningPart:
    return ReasoningPart(
        text="", made_by="anthropic", opaque={"block": block, "front": front}
    )


# Reasoning made by a call with SMALL's model, system text and tools.
OWN_REASONING = own_reasoning(front_of("made-up-1", SMALL))


def body(request: ModelRequest) -> Any:
    return json.loads(render_request("made-up-1", request, {}))


def with_parts(*parts: Any) -> ModelRequest:
    message = Message(role="assistant", parts=parts)
    return dataclasses.replace(SMALL, messages=(*SMALL.messages, message))


def test_a_small_request_becomes_exactly_these_bytes() -> None:
    expected = (
        '{"model":"made-up-1",'
        '"messages":[{"role":"user",'
        '"content":[{"type":"text","text":"Is the café open?"}]}],'
        '"system":[{"type":"text","text":"Be brief."}],'
        '"max_tokens":64,'
        '"stream":true,'
        '"thinking":{"type":"adaptive","display":"titles"}}'
    )
    assert render_request("made-up-1", SMALL, {}) == expected.encode("utf-8")


def test_tools_stay_in_the_order_the_request_gives_them() -> None:
    zebra = dataclasses.replace(TOOL, name="zebra")
    apple = dataclasses.replace(TOOL, name="apple")
    tools = body(dataclasses.replace(REQUEST, tools=(zebra, apple)))["tools"]
    assert [tool["name"] for tool in tools] == ["zebra", "apple"]
    assert tools[0] == {
        "name": "zebra",
        "description": TOOL.description,
        "input_schema": TOOL.arguments_schema,
    }


def test_an_empty_system_and_no_tools_are_left_out() -> None:
    bare = body(dataclasses.replace(SMALL, system=()))
    assert "system" not in bare
    assert "tools" not in bare


def test_an_effort_is_sent_with_the_output_settings() -> None:
    assert body(dataclasses.replace(REQUEST, effort="xhigh")) == {
        **body(REQUEST),
        "output_config": {"effort": "xhigh"},
    }


@pytest.mark.parametrize(
    ("model", "effort", "thinks"),
    [
        ("claude-opus-4-8", "xhigh", True),
        ("claude-opus-4-7", "max", True),
        ("claude-opus-4-6", "max", True),
        ("claude-sonnet-4-6", "max", True),
        # Less than usual is never more thinking than usual, which is none.
        ("claude-opus-4-8", "low", False),
        ("claude-opus-4-8", "high", False),
        ("claude-opus-4-8", None, False),
        # This one refuses to be told so.
        ("claude-opus-4-5", "high", False),
    ],
)
def test_a_model_that_thinks_only_when_told_is_told_for_more_effort(
    model: str, effort: Effort | None, thinks: bool
) -> None:
    request = dataclasses.replace(REQUEST, effort=effort)
    sent = json.loads(render_request(model, request, {}))
    told = {"type": "adaptive", "display": "summarized"}
    assert sent.get("thinking") == (told if thinks else None)


def test_the_output_limit_and_the_model_are_sent_and_the_reply_is_streamed() -> None:
    sent = body(REQUEST)
    assert sent["max_tokens"] == REQUEST.max_output
    assert sent["model"] == "made-up-1"
    assert sent["stream"] is True


def test_no_sampling_setting_is_sent() -> None:
    assert set(body(REQUEST)) == {
        "max_tokens",
        "messages",
        "model",
        "stream",
        "system",
        "thinking",
        "tools",
    }


@pytest.mark.parametrize(
    ("model", "display"),
    [
        ("claude-sonnet-5-6", "titles"),
        ("claude-opus-5-6", "titles"),
        ("claude-made-up-6", "titles"),
        ("claude-sonnet-5-5", "summarized"),
        ("claude-opus-5", "summarized"),
        ("claude-fable-5-2", "summarized"),
        ("claude-haiku-5-5", "summarized"),
        ("claude-mythos-5-2", "summarized"),
    ],
)
def test_a_model_that_thinks_by_itself_is_asked_to_say_what(
    model: str, display: str
) -> None:
    sent = json.loads(render_request(model, REQUEST, {}))
    assert sent["thinking"] == {"type": "adaptive", "display": display}


@pytest.mark.parametrize(
    "model", ["claude-opus-4-8", "claude-sonnet-4-6", "claude-haiku-4-5"]
)
def test_a_model_that_thinks_only_when_told_is_not_told(model: str) -> None:
    # Naming the field would start its thinking, and you would pay for it.
    assert "thinking" not in json.loads(render_request(model, REQUEST, {}))


def test_a_tool_call_and_its_result_take_the_api_shapes() -> None:
    result = ToolResultPart(call_id=TOOL_CALL.id, text="milk", is_error=True)
    request = dataclasses.replace(
        with_parts(TOOL_CALL),
        messages=(
            *with_parts(TOOL_CALL).messages,
            Message(role="user", parts=(result,)),
        ),
    )
    messages = body(request)["messages"]
    assert messages[1] == {
        "role": "assistant",
        "content": [
            {
                "type": "tool_use",
                "id": TOOL_CALL.id,
                "name": TOOL_CALL.name,
                "input": TOOL_CALL.arguments,
            }
        ],
    }
    assert messages[2]["content"] == [
        {
            "type": "tool_result",
            "tool_use_id": TOOL_CALL.id,
            "content": "milk",
            "is_error": True,
        }
    ]


def test_a_tool_call_whose_arguments_did_not_parse_is_sent_with_no_arguments() -> None:
    block = body(with_parts(BROKEN_TOOL_CALL))["messages"][1]["content"][0]
    assert block["input"] == {}
    assert block["id"] == BROKEN_TOOL_CALL.id


def test_its_own_reasoning_goes_back_exactly_as_it_came() -> None:
    blocks = body(with_parts(OWN_REASONING, TextPart(text="Yes.")))["messages"][1]
    assert blocks["content"][0] == SEALED


def test_reasoning_made_by_another_adapter_is_left_out() -> None:
    blocks = body(with_parts(FOREIGN_REASONING, TextPart(text="Yes.")))["messages"][1]
    assert blocks["content"] == [{"type": "text", "text": "Yes."}]


def test_nothing_is_marked_for_the_cache_without_a_hint() -> None:
    plain = dataclasses.replace(REQUEST, cache_hints=())
    assert b"cache_control" not in render_request("made-up-1", plain, {})


def test_a_system_hint_marks_that_system_text_only() -> None:
    hinted = dataclasses.replace(REQUEST, cache_hints=(CacheHint("system", 1),))
    system = body(hinted)["system"]
    assert "cache_control" not in system[0]
    assert system[1]["cache_control"] == {"type": "ephemeral"}
    assert b'"cache_control"' not in json.dumps(body(hinted)["messages"]).encode()


def test_a_hint_kept_an_hour_is_marked_with_its_lifetime() -> None:
    hints = (CacheHint("system", 1, "an_hour"), CacheHint("message", 1))
    sent = body(dataclasses.replace(REQUEST, cache_hints=hints))
    assert sent["system"][1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert sent["messages"][1]["content"][-1]["cache_control"] == {"type": "ephemeral"}


def test_a_message_hint_marks_the_last_block_of_that_message_only() -> None:
    hinted = dataclasses.replace(REQUEST, cache_hints=(CacheHint("message", 1),))
    sent = body(hinted)
    marked = [
        (m, b)
        for m, message in enumerate(sent["messages"])
        for b, block in enumerate(message["content"])
        if "cache_control" in block
    ]
    last_block = len(sent["messages"][1]["content"]) - 1
    assert marked == [(1, last_block)]
    assert "cache_control" not in json.dumps(sent["system"])


def test_a_mark_moves_back_past_reasoning_which_cannot_carry_one() -> None:
    request = with_parts(TextPart(text="Yes."), OWN_REASONING)
    hinted = dataclasses.replace(request, cache_hints=(CacheHint("message", 1),))
    content = body(hinted)["messages"][1]["content"]
    assert content[0]["cache_control"] == {"type": "ephemeral"}
    assert content[1] == SEALED


def test_a_counting_body_is_the_prompt_and_nothing_about_the_reply() -> None:
    whole = body(REQUEST)
    counting = json.loads(render_count_request("made-up-1", REQUEST, {}))
    assert set(whole) - set(counting) == {"max_tokens", "stream", "thinking"}
    assert counting == {key: whole[key] for key in counting}


def test_a_small_counting_request_becomes_exactly_these_bytes() -> None:
    expected = (
        '{"model":"made-up-1",'
        '"messages":[{"role":"user",'
        '"content":[{"type":"text","text":"Is the café open?"}]}],'
        '"system":[{"type":"text","text":"Be brief."}]}'
    )
    assert render_count_request("made-up-1", SMALL, {}) == expected.encode("utf-8")


def test_a_message_left_with_no_content_is_not_sent() -> None:
    only_foreign = Message(role="assistant", parts=(FOREIGN_REASONING,))
    follow_up = Message(role="user", parts=(TextPart(text="And now?"),))
    request = dataclasses.replace(
        SMALL,
        messages=(*SMALL.messages, only_foreign, follow_up),
        cache_hints=(CacheHint(after="message", index=1),),
    )
    messages = body(request)["messages"]
    assert [message["role"] for message in messages] == ["user", "user"]
    assert [message["content"][0]["text"] for message in messages] == [
        "Is the café open?",
        "And now?",
    ]
    assert "cache_control" not in json.dumps(messages)


def test_the_front_changes_with_the_model_the_system_texts_or_the_tools() -> None:
    front = front_of("made-up-1", SMALL)
    assert front_of("made-up-1", SMALL) == front
    assert front_of("made-up-2", SMALL) != front
    assert front_of("made-up-1", dataclasses.replace(SMALL, system=("Hi.",))) != front
    assert front_of("made-up-1", dataclasses.replace(SMALL, tools=(TOOL,))) != front


def test_the_front_changes_with_a_tool_s_description_schema_or_place() -> None:
    other = dataclasses.replace(TOOL, name="other_tool")
    both = dataclasses.replace(SMALL, tools=(TOOL, other))
    front = front_of("made-up-1", both)
    reworded = dataclasses.replace(TOOL, description="Something else.")
    reshaped = dataclasses.replace(TOOL, arguments_schema={"type": "object"})
    for changed in ((reworded, other), (reshaped, other), (other, TOOL)):
        assert front_of("made-up-1", dataclasses.replace(SMALL, tools=changed)) != front


def test_the_front_does_not_change_with_the_messages_or_the_settings() -> None:
    front = front_of("made-up-1", SMALL)
    assert front_of("made-up-1", with_parts(TextPart(text="Yes."))) == front
    hinted = dataclasses.replace(SMALL, cache_hints=(CacheHint("system", 0),))
    assert front_of("made-up-1", hinted) == front
    longer = dataclasses.replace(SMALL, max_output=10, deadline_ms=9, retries=3)
    assert front_of("made-up-1", longer) == front


def test_reasoning_made_under_other_tools_is_left_out() -> None:
    request = dataclasses.replace(
        with_parts(OWN_REASONING, TextPart(text="Yes.")), tools=(TOOL,)
    )
    blocks = body(request)["messages"][1]["content"]
    assert blocks == [{"type": "text", "text": "Yes."}]


def test_reasoning_made_for_another_model_is_left_out() -> None:
    request = with_parts(OWN_REASONING, TextPart(text="Yes."))
    sent = json.loads(render_request("made-up-2", request, {}))
    assert sent["messages"][1]["content"] == [{"type": "text", "text": "Yes."}]


def test_reasoning_saved_without_a_front_is_left_out() -> None:
    unmarked = ReasoningPart(text="", made_by="anthropic", opaque=SEALED)
    blocks = body(with_parts(unmarked, TextPart(text="Yes.")))["messages"][1]
    assert blocks["content"] == [{"type": "text", "text": "Yes."}]


def answer(reasoning: ReasoningPart, text: str) -> tuple[Message, Message]:
    return (
        Message(role="assistant", parts=(reasoning, TextPart(text=text))),
        Message(role="user", parts=(TextPart(text="Go on."),)),
    )


def test_all_reasoning_up_to_the_last_left_out_goes_and_later_reasoning_stays() -> None:
    # The API takes a block only when every block before it was sent too, so
    # current reasoning before the last stale one cannot be kept either.
    current = front_of("made-up-1", SMALL)
    first = own_reasoning(current, {**SEALED, "signature": "Zmlyc3Q="})
    stale = own_reasoning("made-up-other-front")
    last = own_reasoning(current, {**SEALED, "signature": "bGFzdA=="})
    messages = (
        *SMALL.messages,
        *answer(first, "One."),
        *answer(stale, "Two."),
        *answer(last, "Three."),
    )
    sent = body(dataclasses.replace(SMALL, messages=messages))["messages"]
    assert [message["content"][0] for message in sent[1::2]] == [
        {"type": "text", "text": "One."},
        {"type": "text", "text": "Two."},
        {**SEALED, "signature": "bGFzdA=="},
    ]


def test_a_counting_request_leaves_out_the_same_reasoning() -> None:
    request = dataclasses.replace(
        with_parts(OWN_REASONING, TextPart(text="Yes.")), tools=(TOOL,)
    )
    counting = json.loads(render_count_request("made-up-1", request, {}))
    assert counting["messages"] == body(request)["messages"]
    assert b"signature" not in render_count_request("made-up-1", request, {})


def test_a_message_that_held_only_stale_reasoning_is_not_sent() -> None:
    request = dataclasses.replace(
        with_parts(own_reasoning("made-up-other-front")), tools=(TOOL,)
    )
    assert [message["role"] for message in body(request)["messages"]] == ["user"]


def test_back_to_back_user_texts_go_as_one_block_with_a_blank_line_between() -> None:
    # The API would run two text blocks together, "one" and "two" as "onetwo".
    result = ToolResultPart(call_id="call_1", text="done", is_error=False)
    sent = Message(
        role="user",
        parts=(result, TextPart(text="one"), TextPart(text="two")),
    )
    request = dataclasses.replace(SMALL, messages=(sent,))
    content = body(request)["messages"][0]["content"]
    assert [block["type"] for block in content] == ["tool_result", "text"]
    assert content[1]["text"] == "one\n\ntwo"


def test_the_model_s_own_text_blocks_go_back_as_they_came() -> None:
    blocks = body(with_parts(TextPart(text="one"), TextPart(text="two")))
    assert blocks["messages"][1]["content"] == [
        {"type": "text", "text": "one"},
        {"type": "text", "text": "two"},
    ]
