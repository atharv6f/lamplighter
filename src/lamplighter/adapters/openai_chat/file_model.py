"""The model client that calls a model run from a file, through a private socket."""

import contextlib
import dataclasses
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import httpx

from lamplighter.adapters.openai_chat.client import OpenAIChatModel
from lamplighter.ports import (
    BlobStore,
    Clock,
    ErrorEvent,
    Failure,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    check_request,
)

# Keeps a server for the model up while it is entered, started within the
# seconds given, and gives the path of its socket or why there is none.
type Serving = Callable[[float], AbstractAsyncContextManager[Path | Failure]]
# An HTTP request names a computer and a port, also when it goes through a
# socket, where neither is looked at.
_ADDRESS = "http://127.0.0.1:1"


def _through(socket: Path) -> httpx.AsyncBaseTransport:
    return httpx.AsyncHTTPTransport(uds=str(socket))


class FileModel:
    """One model that llama.cpp runs from its file, started when it is called.

    Satisfies ModelClient and HealthCheck. The server listens on a socket in
    a folder that only you can open, and on no port, so no web page and no
    other person on this Mac can reach it.
    """

    def __init__(
        self,
        profile: ModelProfile,
        serving: Serving,
        ready: Callable[[], Failure | None],
        clock: Clock,
        blobs: BlobStore,
        *,
        call_markers: tuple[str, ...],
        transport: Callable[[Path], httpx.AsyncBaseTransport] = _through,
    ) -> None:
        """Take the profile, what keeps a server up, and what says it could be.

        `ready` says, without starting anything, why the model could not be
        run now. `blobs` holds the images of the requests.
        `call_markers` are texts only a tool call in a model's own markup
        holds. `transport` is for tests only, where a made-up server answers
        in place of the one at the socket.
        """
        self._profile = profile
        self._serving = serving
        self._ready = ready
        self._clock = clock
        self._blobs = blobs
        self._markers = call_markers
        self._transport = transport

    @property
    def profile(self) -> ModelProfile:
        """The profile given when this client was built."""
        return self._profile

    async def aclose(self) -> None:
        """Do nothing: the server is not this client's own, and stays up for others."""

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        """Start the model if it has to be, then send the request.

        The time it takes to start counts against the request's deadline.
        """
        problem = check_request(self._profile, request)
        if problem is not None:
            yield ErrorEvent(failure=problem, model_reported=None, skipped=0)
            return
        async with self._client(request) as (client, left):
            if isinstance(client, Failure):
                yield ErrorEvent(failure=client, model_reported=None, skipped=0)
                return
            # Closed with this stream, so a caller that stops part way ends
            # the call.
            async with contextlib.aclosing(client.stream(left)) as events:
                async for event in events:
                    yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Ask the server for its exact count of the prompt."""
        problem = check_request(self._profile, request)
        if problem is not None:
            return problem
        async with self._client(request) as (client, left):
            if isinstance(client, Failure):
                return client
            return await client.count_tokens(left)

    async def health(self) -> Failure | None:
        """Say why the model could not be run now, or None. It starts nothing."""
        return self._ready()

    @contextlib.asynccontextmanager
    async def _client(
        self, request: ModelRequest
    ) -> AsyncGenerator[tuple[OpenAIChatModel | Failure, ModelRequest]]:
        """Give a client of the server, and the request with the time left for it."""
        began = self._clock.monotonic()
        async with self._serving(request.deadline_ms / 1000) as socket:
            if isinstance(socket, Failure):
                yield socket, request
                return
            took_ms = int((self._clock.monotonic() - began) * 1000)
            client = OpenAIChatModel(
                self._profile,
                _ADDRESS,
                # What listens there is the process this product started, in
                # a folder nobody else can write to.
                lambda port, seconds: True,
                self._clock,
                self._blobs,
                server_kind="llama.cpp",
                count="llama_cpp",
                call_markers=self._markers,
                transport=self._transport(socket),
            )
            left = max(request.deadline_ms - took_ms, 1)
            async with contextlib.aclosing(client):
                yield client, dataclasses.replace(request, deadline_ms=left)
