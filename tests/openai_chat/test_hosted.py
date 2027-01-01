"""How the adapter calls a provider that takes chat completions, made up here."""

import asyncio
import dataclasses
import json
from typing import Any

import httpx
import pytest

from lamplighter.adapters.openai_chat import (
    GOOGLE,
    ChatAccount,
    ChatProvider,
    chat_provider,
)
from lamplighter.core import fold_reply
from lamplighter.ports import (
    Effort,
    ErrorEvent,
    Failure,
    Message,
    ModelEvent,
    ModelRequest,
    ReasoningPart,
    ReasoningTextEvent,
    Secret,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    Usage,
)
from tests.anthropic.fake_server import FakeServer
from tests.model_samples import TOOL
from tests.openai_chat.hosted_server import (
    ADDRESS,
    KEY,
    client_for,
    profile_for,
    refusal,
)
from tests.openai_chat.wire_text import DONE, chunk
from tests.streams import collect, count

OTHER = chat_provider("made_up", "Made Up AI")
DEEPSEEK = chat_provider("deepseek", "DeepSeek")
SIGNED = {"google": {"thought_signature": "made-up-signature"}}
UNSIGNED = {"google": {"thought_signature": "skip_thought_signature_validator"}}
READ = {"name": "read_file", "arguments": '{"path": "a"}'}
CALL = ToolCallPart(id="c1", name="read_file", arguments={"path": "a"})
TOLD_CALL = {"index": 0, "id": "c1", "function": READ}
SECOND = ToolCallPart(id="c2", name="read_file", arguments={"path": "b"})


def ask(*turns: Message) -> ModelRequest:
    return ModelRequest(
        system=("You are a careful helper.",),
        messages=(Message("user", (TextPart("What is on it?"),)), *turns),
        tools=(TOOL,),
        max_output=500,
        cache_hints=(),
        deadline_ms=5_000,
        retries=0,
    )


def answered(*lines: bytes) -> httpx.Response:
    return httpx.Response(200, content=b"".join(lines) + DONE)


def played(provider: ChatProvider, *lines: bytes) -> list[ModelEvent]:
    return collect(client_for(FakeServer(answered(*lines)), provider), ask())


def sent(
    provider: ChatProvider, request: ModelRequest, model: str = "made-up-model"
) -> dict[str, Any]:
    """Give the body of the call that this request makes."""
    server = FakeServer(answered(chunk({"content": "Milk."}, "stop")))
    collect(client_for(server, provider, profile=profile_for(provider, model)), request)
    return json.loads(server.requests[0].content)


def turn(*parts: Any) -> tuple[Message, Message]:
    """Give a turn of a model and the results of its calls."""
    calls = [part for part in parts if isinstance(part, ToolCallPart)]
    results = tuple(ToolResultPart(call.id, "milk", False) for call in calls)
    return Message("assistant", parts), Message("user", results)


def failure_of(answer: httpx.Response, provider: ChatProvider = OTHER) -> Failure:
    end = collect(client_for(FakeServer(answer), provider), ask())[-1]
    assert isinstance(end, ErrorEvent)
    return end.failure


def test_a_call_goes_to_the_accounts_address_with_its_key() -> None:
    server = FakeServer(answered(chunk({"content": "Milk."}, "stop")))
    collect(client_for(server, OTHER), ask())
    [request] = server.requests
    assert (request.method, str(request.url)) == ("POST", f"{ADDRESS}/chat/completions")
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert "chat_template_kwargs" not in json.loads(request.content)


def test_nothing_is_sent_while_there_is_no_account() -> None:
    server = FakeServer()
    end = collect(client_for(server, OTHER, address=lambda: None), ask())[-1]
    assert isinstance(end, ErrorEvent) and end.failure.kind == "needs_user"
    assert server.requests == []


def test_a_profile_of_another_provider_is_refused() -> None:
    with pytest.raises(ValueError, match="google"):
        client_for(FakeServer(), OTHER, profile=profile_for(GOOGLE))


def test_a_prompt_cannot_be_counted_and_a_wrong_request_is_said_first() -> None:
    client = client_for(FakeServer(), OTHER)
    counted = count(client, ask())
    assert isinstance(counted, Failure) and counted.kind == "unavailable"
    too_much = count(client, dataclasses.replace(ask(), max_output=2_001))
    assert isinstance(too_much, Failure) and too_much.kind == "invalid_input"


def test_an_effort_is_sent_as_its_word_and_nothing_when_there_is_none() -> None:
    assert "reasoning_effort" not in sent(OTHER, ask())
    deep = dataclasses.replace(ask(), effort="high")
    body = sent(OTHER, deep)
    assert body["reasoning_effort"] == "high"
    assert "extra_body" not in body


def test_google_is_asked_for_its_thoughts_with_how_hard_to_think_beside_it() -> None:
    def asked(effort: Effort | None) -> tuple[Any, Any]:
        body = sent(GOOGLE, dataclasses.replace(ask(), effort=effort))
        thinking = body.get("extra_body", {}).get("google", {}).get("thinking_config")
        return thinking, body.get("reasoning_effort")

    # Google refuses a call that says how hard to think in both ways.
    assert asked(None) == ({"include_thoughts": True}, None)
    assert asked("high") == ({"include_thoughts": True, "thinking_level": "high"}, None)
    assert asked("none") == (None, "none")


def test_googles_thoughts_are_taken_out_of_the_text() -> None:
    events = played(
        GOOGLE,
        chunk({"content": "<thought>Look at the"}),
        chunk({"content": " list.</tho"}),
        chunk({"content": "ught>Milk and"}),
        chunk({"content": " <thought>s.", "tool_calls": [TOLD_CALL]}, "tool_calls"),
    )
    pieces = [event.text for event in events if isinstance(event, ReasoningTextEvent)]
    assert pieces == ["Look at the", " list."]
    thought, text, call = fold_reply(events).message.parts
    assert thought == ReasoningPart("Look at the list.", "google", {})
    assert text == TextPart("Milk and <thought>s.")
    # It is a summary, which Google doesn't want back.
    assert "Look at" not in json.dumps(sent(GOOGLE, ask(*turn(thought, text, call))))


@pytest.mark.parametrize("text", ["<thoughtful> Milk.", "<", "Milk. </thought>"])
def test_an_answer_that_only_looks_like_a_thought_stays_whole(text: str) -> None:
    pieces = [chunk({"content": character}) for character in text]
    parts = fold_reply(played(GOOGLE, *pieces, chunk({}, "stop"))).message.parts
    assert parts == (TextPart(text),)


def test_a_google_model_with_no_thoughts_to_give_answers_without_them() -> None:
    no = "Thinking_config.include_thoughts is only enabled when thinking is enabled."
    good = chunk({"content": "Milk."}, "stop")
    server = FakeServer(refusal(400, no), answered(good), answered(good))
    client = client_for(server, GOOGLE)
    for _ in range(2):
        assert fold_reply(collect(client, ask())).message.parts == (TextPart("Milk."),)
    # The refusal is remembered, so only the first call was sent twice.
    bodies = [json.loads(request.content) for request in server.requests]
    assert ["extra_body" in body for body in bodies] == [True, False, False]


def test_another_refusal_is_not_asked_again() -> None:
    server = FakeServer(refusal(400, "A made-up fault."))
    end = collect(client_for(server, GOOGLE), ask())[-1]
    assert isinstance(end, ErrorEvent) and end.failure.kind == "invalid_input"
    assert len(server.requests) == 1


def test_googles_signature_goes_back_on_the_call_it_came_with() -> None:
    first = {"index": 0, "id": "c1", "function": READ, "extra_content": SIGNED}
    second = {"index": 1, "id": "c2", "function": {**READ, "arguments": "{}"}}
    reply = fold_reply(
        played(GOOGLE, chunk({"tool_calls": [first, second]}, "tool_calls"))
    )
    parts = reply.message.parts
    assert [part.kind for part in parts] == ["tool_call", "reasoning", "tool_call"]
    body = sent(GOOGLE, ask(*turn(*parts)), model="made-up-local")
    calls = body["messages"][2]["tool_calls"]
    assert [call.get("extra_content") for call in calls] == [SIGNED, None]


@pytest.mark.parametrize(
    "parts",
    [
        (CALL, SECOND),
        (
            CALL,
            ReasoningPart(
                "",
                "google",
                {"call_id": "c1", "extra_content": SIGNED, "model": "an-older-model"},
            ),
            SECOND,
        ),
        (
            ReasoningPart(
                "",
                "made_up",
                {"call_id": "c1", "extra_content": SIGNED, "model": "made-up-model"},
            ),
            CALL,
            SECOND,
        ),
    ],
    ids=["no signature", "another model's", "another provider's"],
)
def test_google_is_told_which_calls_it_did_not_make(parts: tuple[Any, ...]) -> None:
    calls = sent(GOOGLE, ask(*turn(*parts)))["messages"][2]["tool_calls"]
    assert [call.get("extra_content") for call in calls] == [UNSIGNED, None]


def test_deepseek_gets_a_place_for_thinking_on_each_turn_with_calls() -> None:
    thought = ReasoningPart("Look.", "deepseek", {"field": "reasoning_content"})
    body = sent(DEEPSEEK, ask(*turn(CALL), *turn(thought, SECOND)))
    turns = [m for m in body["messages"] if m["role"] == "assistant"]
    assert [m["reasoning_content"] for m in turns] == ["", "Look."]


def test_other_providers_get_neither() -> None:
    [_, _, assistant, _] = sent(OTHER, ask(*turn(CALL)))["messages"]
    assert set(assistant) == {"role", "content", "tool_calls"}
    assert set(assistant["tool_calls"][0]) == {"id", "type", "function"}


def test_mistrals_thinking_is_read_and_goes_back_as_it_came() -> None:
    thinking = {"type": "thinking", "thinking": [{"type": "text", "text": "Look."}]}
    reply = fold_reply(
        played(
            OTHER,
            chunk({"content": [thinking]}),
            chunk({"content": [{"type": "text", "text": "I will "}]}),
            chunk({"content": "look."}, "stop"),
        )
    )
    assert reply.message.parts == (
        ReasoningPart("Look.", "made_up", {"field": "thinking"}),
        TextPart("I will look."),
    )
    body = sent(OTHER, ask(*turn(*reply.message.parts, CALL)))
    assert body["messages"][2]["content"] == [
        thinking,
        {"type": "text", "text": "I will look."},
    ]


@pytest.mark.parametrize(
    ("counts", "usage"),
    [
        (
            {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            Usage(100, 0, 0, 20),
        ),
        (
            {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 170},
            Usage(100, 0, 0, 70),
        ),
        (
            {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "prompt_tokens_details": {"cached_tokens": 60},
            },
            Usage(40, 60, 0, 20),
        ),
        (
            {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "prompt_cache_hit_tokens": 60,
            },
            Usage(40, 60, 0, 20),
        ),
        ({"completion_tokens": 20}, Usage(None, None, None, 20)),
    ],
    ids=["plain", "google's thinking", "cached", "deepseek's cache", "no prompt"],
)
def test_the_tokens_are_counted(counts: dict[str, Any], usage: Usage) -> None:
    lines = (chunk({"content": "Milk."}, "stop"), chunk(None, usage=counts))
    assert fold_reply(played(OTHER, *lines)).usage == usage


def test_a_failure_names_the_provider() -> None:
    why = failure_of(refusal(402))
    assert (why.kind, why.message, why.source) == (
        "out_of_credit",
        "You're out of Made Up AI credit.",
        "ModelClient/made_up",
    )


def test_an_error_inside_the_stream_is_read() -> None:
    error = {"message": "Slow down.", "code": 429}
    end = played(OTHER, b"data: " + json.dumps({"error": error}).encode() + b"\n\n")[-1]
    assert isinstance(end, ErrorEvent) and end.failure.kind == "throttled"


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        # What Google answered to a made-up key on 22 December 2026.
        ("Please pass a valid API key", "needs_user"),
        (
            "The input token count (9) exceeds the maximum number of tokens"
            " allowed (8).",
            "too_large",
        ),
        ("model is not specified", "invalid_input"),
    ],
)
def test_googles_errors_come_in_a_list_and_tell_by_their_words(
    message: str, kind: str
) -> None:
    error = {"code": 400, "message": message, "status": "INVALID_ARGUMENT"}
    body = json.dumps([{"error": error}], indent=2) + "\n"
    why = failure_of(httpx.Response(400, content=body), GOOGLE)
    assert (why.kind, why.detail["provider_message"]) == (kind, message)


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (400, b"no such model", None),
        (402, b"", None),
        (404, b"", None),
        (422, b"", None),
        (400, b"Please pass a valid API key", "needs_user"),
        (401, b"", "needs_user"),
        # A server that runs one model answers whatever model is named.
        (200, b"{}", None),
        (403, b"", "unavailable"),
        (429, b"", "unavailable"),
        (500, b"", "unavailable"),
    ],
)
def test_what_an_answer_says_of_the_key(
    status: int, body: bytes, kind: str | None
) -> None:
    server = FakeServer(httpx.Response(status, content=body))
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    account = ChatAccount("Made Up AI", ADDRESS, http)
    why = asyncio.run(account.check(Secret("made_up", KEY)))
    assert (None if why is None else why.kind) == kind
    # No company has the model, so it costs nothing. A server that answers all
    # the same writes one token, and not for a minute.
    question = json.loads(server.requests[0].content)
    assert question == {"model": "no-such-model", "messages": [], "max_tokens": 1}
