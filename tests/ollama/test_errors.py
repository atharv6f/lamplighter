"""How the Ollama client maps what Ollama reports as wrong to failure kinds."""

import dataclasses

import httpx
import pytest

from lamplighter.adapters.ollama.errors import failure_for_response, may_retry
from lamplighter.ports import ErrorEvent
from tests.anthropic.fake_server import FakeServer
from tests.contract.model_clients import ask
from tests.ollama.fake_server import client_for
from tests.ollama.wire_text import error_body, line
from tests.streams import collect

ROWS = [
    (400, "invalid_input"),
    (401, "needs_user"),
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
]


@pytest.mark.parametrize(("status", "kind"), ROWS)
@pytest.mark.parametrize("body", [error_body(), b"", b"not json", b"{}"])
def test_each_status_maps_to_one_kind_whatever_the_body(
    status: int, kind: str, body: bytes
) -> None:
    failure = failure_for_response(status, body)
    assert (failure.kind, failure.effect) == (kind, "none")
    assert failure.source == "ModelClient/ollama"


@pytest.mark.parametrize("status", [400, 500])
@pytest.mark.parametrize(
    "words",
    [
        "request (9000 tokens) exceeds the available context size (4096 tokens)",
        "input exceeds the model's maximum context length",
        "The prompt is longer than the context length currently available",
    ],
)
def test_a_prompt_over_the_window_is_too_large_whatever_the_status(
    status: int, words: str
) -> None:
    assert failure_for_response(status, error_body(words)).kind == "too_large"


@pytest.mark.parametrize(
    "words",
    ["the model ran Out Of Memory", "not enough memory", "insufficient memory"],
)
def test_a_model_that_does_not_fit_in_memory_is_not_loaded_again(words: str) -> None:
    failure = failure_for_response(500, error_body(words))
    assert failure.kind == "unavailable"
    assert not may_retry(failure)


def test_the_servers_words_go_into_the_detail_and_never_the_message() -> None:
    failure = failure_for_response(400, error_body("Made up."))
    assert "Made up." not in failure.message
    assert failure.detail == {"status": 400, "provider_message": "Made up."}


def test_a_prompt_found_too_large_part_way_says_so() -> None:
    body = line({"content": "Tea"}) + error_body("exceeds the available context size")
    end = collect(client_for(FakeServer(httpx.Response(200, content=body))), ask())[-1]
    assert isinstance(end, ErrorEvent)
    assert end.failure.kind == "too_large"


@pytest.mark.parametrize(("status", "calls"), [(500, 2), (503, 2), (400, 1), (404, 1)])
def test_only_what_may_clear_by_itself_is_tried_again(status: int, calls: int) -> None:
    answers = [httpx.Response(status, content=error_body()) for _ in range(2)]
    server = FakeServer(*answers)
    collect(client_for(server), dataclasses.replace(ask(), retries=1))
    assert len(server.requests) == calls


def test_a_refused_connection_is_unavailable() -> None:
    [end] = collect(client_for(FakeServer(httpx.ConnectError("made up"))), ask())
    assert isinstance(end, ErrorEvent)
    assert end.failure.kind == "unavailable"
