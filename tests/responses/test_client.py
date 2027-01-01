import dataclasses
import json

import httpx
import pytest

from lamplighter.adapters.provider_errors import failure_for_response
from lamplighter.adapters.responses import OPENAI, OPENROUTER, Provider
from lamplighter.ports import ErrorEvent, Failure, ModelEvent, Secret, StopEvent
from tests.anthropic.fake_server import FakeServer
from tests.contract.model_clients import ask
from tests.fake_clock import FakeClock
from tests.responses.fake_server import KEY, client_for, counted, profile_for, refusal
from tests.responses.wire_text import created, ended, failed, text_piece
from tests.streams import collect, count

GOOD = created() + text_piece("Milk.") + ended()


def good() -> httpx.Response:
    return httpx.Response(200, content=GOOD)


def the_failure(events: list[ModelEvent]) -> Failure:
    end = events[-1]
    assert isinstance(end, ErrorEvent)
    return end.failure


@pytest.mark.parametrize(
    ("provider", "address"),
    [
        (OPENAI, "https://api.openai.com/v1/responses"),
        (OPENROUTER, "https://openrouter.ai/api/v1/responses"),
    ],
    ids=["openai", "openrouter"],
)
def test_a_call_goes_to_the_provider_with_its_key(
    provider: Provider, address: str
) -> None:
    server = FakeServer(good())
    assert isinstance(collect(client_for(server, provider), ask())[-1], StopEvent)
    [sent] = server.requests
    assert (sent.method, str(sent.url)) == ("POST", address)
    assert sent.headers["authorization"] == f"Bearer {KEY}"


def test_a_new_key_is_used_from_the_next_call() -> None:
    keys = [Secret("openai", "made-up-old"), Secret("openai", "made-up-new")]
    server = FakeServer(good(), good())
    client = client_for(server, OPENAI, key=lambda: keys.pop(0))
    collect(client, ask())
    collect(client, ask())
    assert [sent.headers["authorization"] for sent in server.requests] == [
        "Bearer made-up-old",
        "Bearer made-up-new",
    ]


def test_a_call_with_no_key_is_sent_without_one_and_needs_the_user() -> None:
    server = FakeServer(refusal(401, "invalid_api_key"))
    events = collect(client_for(server, OPENAI, key=lambda: None), ask())
    assert "authorization" not in server.requests[0].headers
    why = the_failure(events)
    assert (why.kind, why.message) == (
        "needs_user",
        "OpenAI rejected your account or key.",
    )


def test_a_profile_of_another_provider_is_refused() -> None:
    with pytest.raises(ValueError, match="openrouter"):
        client_for(FakeServer(), OPENAI, profile=profile_for(OPENROUTER))


def test_a_request_the_profile_cannot_serve_is_never_sent() -> None:
    server = FakeServer()
    client = client_for(server, OPENAI)
    too_much = dataclasses.replace(ask(), max_output=2_001)
    assert the_failure(collect(client, too_much)).kind == "invalid_input"
    counted_wrong = count(client, too_much)
    assert isinstance(counted_wrong, Failure)
    assert counted_wrong.kind == "invalid_input"
    assert server.requests == []


def test_a_fault_before_any_content_is_tried_again_with_the_same_bytes() -> None:
    server = FakeServer(refusal(500), created_then_failed(), good())
    asked = dataclasses.replace(ask(), retries=2)
    assert isinstance(collect(client_for(server, OPENAI), asked)[-1], StopEvent)
    assert len({sent.content for sent in server.requests}) == 1
    assert len(server.requests) == 3


def created_then_failed() -> httpx.Response:
    return httpx.Response(200, content=created() + failed("server_error"))


def test_a_spent_balance_is_not_tried_again_though_it_is_a_429() -> None:
    server = FakeServer(refusal(429, "insufficient_quota"))
    asked = dataclasses.replace(ask(), retries=2)
    why = the_failure(collect(client_for(server, OPENAI), asked))
    assert why.kind == "out_of_credit"
    assert why.message == "You're out of OpenAI credit."
    assert len(server.requests) == 1


def test_the_wait_the_provider_asks_for_is_the_wait_taken() -> None:
    clock = FakeClock()
    before = clock.monotonic()
    server = FakeServer(refusal(429, headers={"retry-after": "3"}), good())
    asked = dataclasses.replace(ask(), retries=1)
    collect(client_for(server, OPENAI, clock), asked)
    assert clock.monotonic() - before == 3


def test_a_count_asks_for_the_same_prompt() -> None:
    server = FakeServer(counted(14))
    assert count(client_for(server, OPENAI), ask()) == 14
    [sent] = server.requests
    assert str(sent.url) == "https://api.openai.com/v1/responses/input_tokens"
    assert b'"input"' in sent.content
    assert b'"stream"' not in sent.content


def test_a_provider_that_cannot_count_is_not_asked() -> None:
    server = FakeServer()
    answer = count(client_for(server, OPENROUTER), ask())
    assert isinstance(answer, Failure)
    assert answer.kind == "unavailable"
    assert server.requests == []


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (302, "fatal"),
        (400, "invalid_input"),
        (401, "needs_user"),
        (402, "out_of_credit"),
        (403, "needs_user"),
        (404, "fatal"),
        (408, "transient"),
        (413, "too_large"),
        (418, "invalid_input"),
        (429, "throttled"),
        (500, "transient"),
        (502, "transient"),
        (503, "unavailable"),
        (504, "timeout"),
    ],
)
def test_each_status_maps_to_one_kind_with_or_without_a_body(
    status: int, kind: str
) -> None:
    for body in (b"", b"<html>", refusal(status).content):
        why = failure_for_response(OPENROUTER, status, {}, body)
        assert (why.kind, why.effect) == (kind, "none")
        assert why.source == "ModelClient/openrouter"


def test_a_prompt_over_the_window_is_too_large_by_its_code_or_its_words() -> None:
    by_code = b'{"error": {"code": "context_length_exceeded", "message": "Made up."}}'
    by_words = (
        b'{"error": {"code": 400,'
        b' "message": "This endpoint\'s maximum context length is 9 tokens."}}'
    )
    for body in (by_code, by_words):
        assert failure_for_response(OPENAI, 400, {}, body).kind == "too_large"


def test_the_providers_words_go_into_the_detail_and_never_the_message() -> None:
    body = b'{"error": {"code": "invalid_prompt", "message": "It said: my secret"}}'
    why = failure_for_response(OPENAI, 400, {"x-request-id": "req_made_up"}, body)
    assert "my secret" not in why.message
    assert why.detail["provider_message"] == "It said: my secret"
    assert why.detail["request_id"] == "req_made_up"


NOT_VERIFIED = json.dumps(
    {
        "error": {
            "message": "Your organization must be verified to generate reasoning "
            "summaries.",
            "type": "invalid_request_error",
            "param": "reasoning.summary",
            "code": "unsupported_value",
        }
    }
)


def test_a_summary_of_the_thinking_is_asked_for_beside_the_effort() -> None:
    server = FakeServer(good())
    collect(client_for(server, OPENAI), dataclasses.replace(ask(), effort="high"))
    sent = json.loads(server.requests[0].content)
    assert sent["reasoning"] == {"effort": "high", "summary": "auto"}


def test_an_account_that_may_not_have_summaries_gets_its_answers_without() -> None:
    server = FakeServer(httpx.Response(400, content=NOT_VERIFIED), good(), good())
    client = client_for(server, OPENAI)
    for _ in range(2):
        assert isinstance(collect(client, ask())[-1], StopEvent)
    # The refusal is remembered, so only the first call was sent twice.
    bodies = [json.loads(request.content) for request in server.requests]
    assert ["reasoning" in body for body in bodies] == [True, False, False]
