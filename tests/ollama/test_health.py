"""The Ollama client's health, and what it refuses to be built with."""

import asyncio
import dataclasses
import json
import time
from typing import Any

import httpx
import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.ollama import OllamaModel
from lamplighter.ports import MODEL_HEALTH_SECONDS, Failure, ModelProfile
from tests.anthropic.fake_server import FakeServer
from tests.contract.model_clients import ask
from tests.fake_clock import FakeClock
from tests.ollama.fake_server import BASE_URL, PORT, PROFILE, client_for, its_own
from tests.ollama.wire_text import MODEL
from tests.streams import count


def listing(*models: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, content=json.dumps({"models": models}))


def health(client: OllamaModel) -> Failure | None:
    return asyncio.run(client.health())


def test_ollama_with_the_model_is_healthy() -> None:
    server = FakeServer(listing({"name": "other:7b"}, {"name": MODEL}))
    assert health(client_for(server)) is None
    assert [str(r.url) for r in server.requests] == [f"{BASE_URL}/api/tags"]


@pytest.mark.parametrize("field", ["remote_host", "remote_model"])
def test_a_model_run_on_other_computers_is_never_healthy(field: str) -> None:
    entry = {"name": MODEL, field: "https://ollama.example"}
    answer = health(client_for(FakeServer(listing(entry))))
    assert isinstance(answer, Failure)
    assert answer.kind == "fatal"


@pytest.mark.parametrize(
    "response",
    [
        listing(),
        listing({"name": "other:7b"}),
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, content=b'{"models": ["made-up:30b"]}'),
    ],
)
def test_a_list_without_the_model_is_fatal(response: httpx.Response) -> None:
    answer = health(client_for(FakeServer(response)))
    assert isinstance(answer, Failure)
    assert answer.kind == "fatal"


@pytest.mark.parametrize(
    "answer", [httpx.Response(503), httpx.ConnectError("made up"), httpx.Response(302)]
)
def test_ollama_that_does_not_answer_the_list_is_unavailable(
    answer: httpx.Response | Exception,
) -> None:
    got = health(client_for(FakeServer(answer)))
    assert isinstance(got, Failure)
    assert got.kind == "unavailable"


def test_another_program_on_the_port_is_fatal() -> None:
    asked: list[int] = []

    def holds(port: int, seconds: float) -> bool:
        asked.append(port)
        assert 0 < seconds <= MODEL_HEALTH_SECONDS
        return False

    server = FakeServer(listing({"name": MODEL}))
    answer = health(client_for(server, holds_port=holds))
    assert isinstance(answer, Failure)
    assert answer.kind == "fatal"
    assert asked == [PORT]


def test_ollama_whose_owner_is_found_slowly_on_a_busy_mac_is_healthy() -> None:
    def holds(port: int, seconds: float) -> bool:
        time.sleep(2.2)
        return True

    server = FakeServer(listing({"name": MODEL}))
    assert health(client_for(server, holds_port=holds)) is None


def test_ollama_that_never_answers_is_unavailable_in_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("lamplighter.adapters.ollama.client.MODEL_HEALTH_SECONDS", 0.5)

    async def never() -> httpx.Response:
        await asyncio.sleep(60)
        raise AssertionError

    began = time.monotonic()
    answer = health(client_for(FakeServer(never)))
    assert isinstance(answer, Failure)
    assert answer.kind == "unavailable"
    assert time.monotonic() - began < 1.5


def test_a_count_says_there_is_none_and_asks_nothing() -> None:
    server = FakeServer()
    answer = count(client_for(server), ask())
    assert isinstance(answer, Failure)
    assert answer.kind == "unavailable"
    assert server.requests == []


def build(profile: ModelProfile, address: str) -> OllamaModel:
    return OllamaModel(
        profile,
        address,
        its_own,
        FakeClock(),
        InMemoryBlobStore(1),
        call_markers=(),
    )


@pytest.mark.parametrize(
    "address", ["http://localhost:11434", "http://0.0.0.0:11434", "https://ollama.com"]
)
def test_an_address_that_might_leave_the_mac_is_refused(address: str) -> None:
    with pytest.raises(ValueError, match="might not stay on this Mac"):
        build(PROFILE, address)


def test_a_profile_of_another_adapter_is_refused() -> None:
    with pytest.raises(ValueError, match="adapter"):
        build(dataclasses.replace(PROFILE, adapter="anthropic"), BASE_URL)


def test_no_proxy_from_the_environment_carries_a_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Port 1 refuses. A call through the proxy would name the proxy's port.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        body = json.dumps({"models": [{"name": MODEL}]}).encode()
        head = f"HTTP/1.1 200 OK\r\ncontent-length: {len(body)}\r\n\r\n"
        writer.write(head.encode() + body)
        await writer.drain()
        writer.close()

    async def ask_a_real_port() -> Failure | None:
        async with await asyncio.start_server(serve, "127.0.0.1", 0) as listening:
            port = listening.sockets[0].getsockname()[1]
            client = build(PROFILE, f"http://127.0.0.1:{port}")
            answer = await client.health()
            await client.aclose()
            return answer

    assert asyncio.run(ask_a_real_port()) is None
