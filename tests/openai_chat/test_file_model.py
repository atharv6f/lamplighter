"""The client of a model run from a file: its server, its deadline and its end."""

import asyncio
import contextlib
import dataclasses
from collections.abc import AsyncGenerator
from pathlib import Path

import httpx

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.openai_chat import FileModel
from lamplighter.ports import (
    MOST_PREPARED_BYTES,
    BlobHandle,
    BlobStore,
    ErrorEvent,
    Failure,
    ImagePart,
    Message,
    ModelProfile,
    ModelRequest,
    StopEvent,
    TextPart,
)
from tests.contract.model_clients import ask
from tests.contract.test_model_client import TEXT_REPLY
from tests.fake_clock import FakeClock
from tests.openai_chat.fake_server import MARKERS, Handler, profile_for, serving
from tests.streams import collect, collect_first, count

PROFILE = profile_for("llama_cpp")
SOCKET = Path("/made-up/model.sock")
DOWN = Failure(kind="fatal", effect="none", message="Broken.", source="made up")


class MadeUpServer:
    """Stands for the one server of model files, and notes what is asked of it."""

    def __init__(self, handler: Handler, given: Path | Failure = SOCKET) -> None:
        self.handler = handler
        self.given = given
        self.clock = FakeClock()
        self.start_seconds = 0.0
        self.asked: list[float] = []
        self.held = 0

    @contextlib.asynccontextmanager
    async def serving(self, seconds: float) -> AsyncGenerator[Path | Failure]:
        self.asked.append(seconds)
        self.clock.seconds += self.start_seconds
        self.held += 1
        try:
            yield self.given
        finally:
            self.held -= 1

    def client(
        self,
        why: Failure | None = None,
        profile: ModelProfile = PROFILE,
        blobs: BlobStore | None = None,
    ) -> FileModel:
        def transport(socket: Path) -> httpx.AsyncBaseTransport:
            assert socket == SOCKET
            return httpx.MockTransport(self.handler)

        return FileModel(
            profile,
            self.serving,
            lambda: why,
            self.clock,
            blobs or InMemoryBlobStore(1),
            call_markers=MARKERS,
            transport=transport,
        )


def request(**more: int) -> ModelRequest:
    return dataclasses.replace(ask(), **more)


def test_a_call_holds_the_server_until_its_reply_is_over() -> None:
    held: list[int] = []
    serve, played = serving("llama_cpp", [TEXT_REPLY])

    async def noted(sent: httpx.Request) -> httpx.Response:
        held.append(server.held)
        return await serve(sent)

    server = MadeUpServer(noted)
    events = collect(server.client(), request(deadline_ms=9_000))
    assert isinstance(events[-1], StopEvent)
    assert server.asked == [9.0]
    # The count and the call.
    assert held == [1, 1]
    assert server.held == 0
    assert len(played.requests) == 1


def test_a_caller_that_stops_part_way_lets_go_of_the_server() -> None:
    server = MadeUpServer(serving("llama_cpp", [TEXT_REPLY])[0])
    assert len(collect_first(server.client(), request(), 1)) == 1
    assert server.held == 0


def test_a_server_that_did_not_start_ends_the_call_with_its_failure() -> None:
    serve, played = serving("llama_cpp", [TEXT_REPLY])
    client = MadeUpServer(serve, DOWN).client()
    assert collect(client, request()) == [
        ErrorEvent(failure=DOWN, model_reported=None, skipped=0)
    ]
    assert count(client, request()) == DOWN
    assert played.requests == []


def test_the_time_a_start_takes_counts_against_the_deadline() -> None:
    async def never(sent: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3_600)
        raise AssertionError("nobody waits this long")

    server = MadeUpServer(never)
    # A tenth of a second of the hour is left, and the call is over by then.
    server.start_seconds = 3_599.9
    [end] = collect(server.client(), request(deadline_ms=3_600_000, retries=0))
    assert isinstance(end, ErrorEvent) and end.failure.kind == "timeout"


def test_a_request_the_model_cannot_take_starts_nothing() -> None:
    server = MadeUpServer(serving("llama_cpp", [TEXT_REPLY])[0])
    client = server.client()
    too_long = request(max_output=client.profile.max_output + 1)
    [error] = collect(client, too_long)
    assert isinstance(error, ErrorEvent)
    assert count(client, too_long) == error.failure
    assert server.asked == []


def test_its_health_starts_nothing() -> None:
    server = MadeUpServer(serving("llama_cpp", [])[0])
    assert asyncio.run(server.client().health()) is None
    assert asyncio.run(server.client(DOWN).health()) == DOWN
    assert server.asked == []


def test_an_image_of_the_request_reaches_the_server() -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    handle = asyncio.run(blobs.put(b"made-up picture", "image/png"))
    assert isinstance(handle, BlobHandle)
    parts = (ImagePart(handle, 28, 28), TextPart("What is this?"))
    serve, played = serving("llama_cpp", [TEXT_REPLY])
    profile = dataclasses.replace(PROFILE, images=True)
    client = MadeUpServer(serve).client(profile=profile, blobs=blobs)
    asked = dataclasses.replace(request(), messages=(Message("user", parts),))
    assert isinstance(collect(client, asked)[-1], StopEvent)
    assert b'"image_url"' in played.requests[0].content
