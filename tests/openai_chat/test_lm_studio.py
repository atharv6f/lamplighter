"""How a model of LM Studio's is loaded with its window, called and checked."""

import asyncio
import base64
import dataclasses
import json
import time
from collections.abc import Callable, Sequence
from typing import Any

import httpx
import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.openai_chat import LmStudioModel
from lamplighter.ports import (
    MOST_PREPARED_BYTES,
    BlobHandle,
    BlobStore,
    ErrorEvent,
    Failure,
    ImagePart,
    Message,
    ModelProfile,
    StopEvent,
    TextEvent,
    TextPart,
)
from tests.contract.model_clients import ask
from tests.fake_clock import FakeClock
from tests.openai_chat.fake_server import MARKERS
from tests.openai_chat.wire_text import DONE, MODEL, chunk
from tests.streams import collect, count

BASE_URL = "http://127.0.0.1:1234"
WINDOW = 32_768
PROFILE = ModelProfile(
    adapter="openai_chat",
    model=MODEL,
    max_output=2_000,
    tool_calls=True,
    cache_hints=0,
    count_error_permille=0,
    window=WINDOW,
    concurrent_requests=1,
    stays_on_mac=True,
)
REPLY = chunk({"content": "Milk."}) + chunk({}, "stop") + DONE


class MadeUpLmStudio:
    """Keeps the copies in memory by their id and window, and every call made to it."""

    def __init__(self, copies: dict[str, int], keys: Sequence[str] = (MODEL,)) -> None:
        self.copies = copies
        self.keys = keys
        self.calls: list[str] = []
        self.asked: dict[str, Any] = {}
        self.answers: dict[str, httpx.Response] = {}

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1/models")
        body: dict[str, Any] = json.loads(request.content or b"{}")
        self.calls.append(path or "list")
        # Another call may come in while one is on its way.
        await asyncio.sleep(0)
        if path in self.answers:
            return self.answers[path]
        if path == "":
            return httpx.Response(200, json={"models": self._listed()})
        if path == "/load":
            self.copies[f"{body['model']}:new"] = body["context_length"]
            return httpx.Response(200, json={"status": "loaded"})
        if path == "/unload":
            del self.copies[body["instance_id"]]
            return httpx.Response(200, json={"instance_id": body["instance_id"]})
        assert path == "/v1/chat/completions"
        assert body["model"] == MODEL
        self.asked = body
        return httpx.Response(200, content=REPLY)

    def _listed(self) -> list[dict[str, Any]]:
        copies = [
            {"id": copy, "config": {"context_length": window}}
            for copy, window in self.copies.items()
        ]
        return [
            {"key": key, "loaded_instances": copies if key == MODEL else []}
            for key in self.keys
        ]


def client_for(
    server: MadeUpLmStudio,
    holds: Callable[[int, float], bool | None] = lambda port, seconds: True,
    profile: ModelProfile = PROFILE,
    blobs: BlobStore | None = None,
) -> LmStudioModel:
    return LmStudioModel(
        profile,
        BASE_URL,
        holds,
        FakeClock(),
        blobs or InMemoryBlobStore(MOST_PREPARED_BYTES),
        call_markers=MARKERS,
        transport=httpx.MockTransport(server),
    )


def test_a_model_not_in_memory_is_loaded_with_the_profiles_window() -> None:
    server = MadeUpLmStudio({}, keys=("other", MODEL))
    events = collect(client_for(server), ask())
    assert events[0] == TextEvent(0, "Milk.")
    assert isinstance(events[-1], StopEvent)
    assert server.calls == ["list", "/load", "/v1/chat/completions"]
    assert server.copies == {f"{MODEL}:new": WINDOW}


@pytest.mark.parametrize("window", [WINDOW, WINDOW * 2])
def test_a_copy_that_is_wide_enough_is_used_as_it_is(window: int) -> None:
    server = MadeUpLmStudio({MODEL: window})
    collect(client_for(server), ask())
    assert server.calls == ["list", "/v1/chat/completions"]


def test_a_copy_loaded_with_less_is_closed_before_a_wide_one_is_loaded() -> None:
    server = MadeUpLmStudio({MODEL: WINDOW - 1})
    collect(client_for(server), ask())
    assert server.calls == ["list", "/unload", "/load", "/v1/chat/completions"]
    assert server.copies == {f"{MODEL}:new": WINDOW}


def test_a_small_copy_beside_a_wide_one_is_closed_and_nothing_is_loaded() -> None:
    server = MadeUpLmStudio({MODEL: 4_096, f"{MODEL}:2": WINDOW})
    collect(client_for(server), ask())
    assert server.calls == ["list", "/unload", "/v1/chat/completions"]
    assert server.copies == {f"{MODEL}:2": WINDOW}


def test_two_calls_at_once_load_one_copy() -> None:
    server = MadeUpLmStudio({})
    client = client_for(server)

    async def both() -> None:
        async def one() -> None:
            async for _ in client.stream(ask()):
                pass

        await asyncio.gather(one(), one())

    asyncio.run(both())
    assert server.calls.count("/load") == 1


@pytest.mark.parametrize(
    ("path", "answer", "kind"),
    [
        ("", httpx.Response(401, json={"error": "a token is needed"}), "needs_user"),
        ("", httpx.Response(200, content=b"not json"), "fatal"),
        ("", httpx.Response(200, json={"models": []}), "fatal"),
        ("", httpx.Response(200, json={"models": ["one"]}), "fatal"),
        (
            "",
            httpx.Response(
                200, json={"models": [{"key": MODEL, "loaded_instances": [{}]}]}
            ),
            "fatal",
        ),
        ("/load", httpx.Response(500, json={"error": {"message": "m"}}), "transient"),
    ],
)
def test_a_model_that_could_not_be_loaded_ends_the_reply_unasked(
    path: str, answer: httpx.Response, kind: str
) -> None:
    server = MadeUpLmStudio({})
    server.answers[path] = answer
    [end] = collect(client_for(server), ask())
    assert isinstance(end, ErrorEvent)
    assert end.failure.kind == kind
    assert "/v1/chat/completions" not in server.calls


def test_a_model_that_takes_too_long_to_load_is_a_timeout() -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(60)
        raise AssertionError

    client = LmStudioModel(
        PROFILE,
        BASE_URL,
        lambda port, seconds: True,
        FakeClock(),
        InMemoryBlobStore(1),
        call_markers=(),
        transport=httpx.MockTransport(slow),
    )
    [end] = collect(client, dataclasses.replace(ask(), deadline_ms=50))
    assert isinstance(end, ErrorEvent)
    assert end.failure.kind == "timeout"


def test_a_request_the_profile_refuses_loads_nothing() -> None:
    server = MadeUpLmStudio({})
    [end] = collect(client_for(server), dataclasses.replace(ask(), max_output=9_999))
    assert isinstance(end, ErrorEvent)
    assert server.calls == []


# Its health.


def health(client: LmStudioModel) -> Failure | None:
    return asyncio.run(client.health())


def test_a_model_whose_owner_is_found_slowly_on_a_busy_mac_is_healthy() -> None:
    def holds(port: int, seconds: float) -> bool:
        time.sleep(2.2)
        return True

    assert health(client_for(MadeUpLmStudio({}), holds)) is None


def test_a_model_not_in_memory_is_healthy_and_is_not_loaded() -> None:
    server = MadeUpLmStudio({})
    assert health(client_for(server)) is None
    assert server.calls == ["list"]


def test_a_model_lm_studio_does_not_have_is_fatal() -> None:
    answer = health(client_for(MadeUpLmStudio({}, keys=("other",))))
    assert isinstance(answer, Failure)
    assert answer.kind == "fatal"


@pytest.mark.parametrize(("held", "kind"), [(False, "fatal"), (None, "unavailable")])
def test_another_program_or_none_on_the_port_fails(
    held: bool | None, kind: str
) -> None:
    answer = health(client_for(MadeUpLmStudio({}), lambda port, seconds: held))
    assert isinstance(answer, Failure)
    assert answer.kind == kind


def test_a_count_says_there_is_none_and_asks_nothing() -> None:
    server = MadeUpLmStudio({})
    answer = count(client_for(server), ask())
    assert isinstance(answer, Failure)
    assert (answer.kind, server.calls) == ("unavailable", [])


@pytest.mark.parametrize(
    ("profile", "address", "words"),
    [
        (dataclasses.replace(PROFILE, adapter="ollama"), BASE_URL, "adapter"),
        (PROFILE, "http://localhost:1234", "might not stay on this Mac"),
    ],
)
def test_what_it_refuses_to_be_built_with(
    profile: ModelProfile, address: str, words: str
) -> None:
    with pytest.raises(ValueError, match=words):
        LmStudioModel(
            profile,
            address,
            lambda port, seconds: True,
            FakeClock(),
            InMemoryBlobStore(1),
            call_markers=(),
        )


def test_an_image_of_the_request_reaches_the_model() -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    handle = asyncio.run(blobs.put(b"made-up picture", "image/png"))
    assert isinstance(handle, BlobHandle)
    parts = (ImagePart(handle, 28, 28), TextPart("What is this?"))
    server = MadeUpLmStudio({"made-up": PROFILE.window})
    profile = dataclasses.replace(PROFILE, images=True)
    asked = dataclasses.replace(ask(), messages=(Message("user", parts),))
    collect(client_for(server, profile=profile, blobs=blobs), asked)
    data = base64.b64encode(b"made-up picture").decode("ascii")
    url = {"url": f"data:image/png;base64,{data}"}
    [shown, _] = server.asked["messages"][-1]["content"]
    assert shown == {"type": "image_url", "image_url": url}
