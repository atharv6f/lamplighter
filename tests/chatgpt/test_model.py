"""A model of a ChatGPT plan is called with a token that is good."""

import json
from pathlib import Path
from typing import Any

import httpx

from lamplighter.adapters.chatgpt import PlanModel
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.responses import CHATGPT, ResponsesModel
from lamplighter.ports import ErrorEvent, Failure, ModelEvent, StopEvent
from tests.anthropic.fake_server import FakeServer
from tests.chatgpt.world import TOKENS, World, sign_in
from tests.contract.model_clients import ask
from tests.responses.fake_server import profile_for, refusal
from tests.responses.wire_text import created, ended, text_piece
from tests.streams import collect


def good() -> httpx.Response:
    return httpx.Response(200, content=created() + text_piece("Milk.") + ended())


def model_on(world: World, server: FakeServer) -> PlanModel:
    plan = world.plan()
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    profile = profile_for(CHATGPT)
    blobs = InMemoryBlobStore(1)
    inner = ResponsesModel(CHATGPT, profile, plan.access, http, world.clock, blobs)
    return PlanModel(inner, plan)


def failure_in(events: list[ModelEvent]) -> Failure:
    [end] = events
    assert isinstance(end, ErrorEvent)
    return end.failure


def test_a_call_goes_out_with_the_renewed_token(tmp_path: Path) -> None:
    server = FakeServer(good())
    model = model_on(World(tmp_path, sign_in(0, minutes=0)), server)
    assert isinstance(collect(model, ask())[-1], StopEvent)
    [sent] = server.requests
    assert str(sent.url) == "https://api.openai.com/v1/responses"
    assert sent.headers["authorization"] == "Bearer made-up-access-1"


def test_nothing_is_sent_with_no_sign_in(tmp_path: Path) -> None:
    server = FakeServer()
    why = failure_in(collect(model_on(World(tmp_path), server), ask()))
    assert (why.kind, server.requests) == ("needs_user", [])


def test_a_model_with_no_plan_says_you_are_not_signed_in(tmp_path: Path) -> None:
    server = FakeServer()
    inner = model_on(World(tmp_path), server)
    why = failure_in(collect(PlanModel(inner, None), ask()))
    assert (why.message, server.requests) == ("You're not signed in to ChatGPT.", [])


def test_a_token_openai_refuses_is_renewed_for_the_next_call(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0))
    server = FakeServer(refusal(401, "subscription_sharing_invalid_user"), good())
    model = model_on(world, server)
    assert failure_in(collect(model, ask())).kind == "needs_user"
    assert isinstance(collect(model, ask())[-1], StopEvent)
    tokens = [sent.headers["authorization"] for sent in server.requests]
    assert tokens == ["Bearer made-up-access-0", "Bearer made-up-access-1"]
    assert world.openai.asked == [TOKENS]


def test_the_limit_of_the_plan_is_said_and_not_tried_again(tmp_path: Path) -> None:
    world = World(tmp_path, sign_in(0))
    server = FakeServer(refusal(429, "subscription_sharing_usage_limit_exceeded"))
    why = failure_in(collect(model_on(world, server), ask()))
    assert why.kind == "out_of_credit"
    assert why.message == "You've reached the usage limit of your ChatGPT plan."
    # The token is good, so it is not renewed.
    assert world.openai.asked == []


def test_a_request_has_the_form_a_plan_takes(tmp_path: Path) -> None:
    server = FakeServer(good())
    collect(model_on(World(tmp_path, sign_in(0)), server), ask())
    body: dict[str, Any] = json.loads(server.requests[0].content)
    assert "max_output_tokens" not in body
    assert (body["store"], body["stream"]) == (False, True)
    assert body["input"][0]["role"] == "developer"
    [group] = body["tools"]
    assert (group["type"], group["name"]) == ("namespace", "lamplighter")
    assert [tool["type"] for tool in group["tools"]] == ["function"]
