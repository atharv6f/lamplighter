"""The model client that calls a server on this Mac in the chat completions format."""

import asyncio
import contextlib
import os
from collections.abc import AsyncGenerator, Callable
from typing import Literal

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.openai_chat.errors import (
    failure,
    failure_for_response,
    may_retry,
)
from lamplighter.adapters.openai_chat.parts import (
    ADAPTER,
    prompt,
    render_request,
)
from lamplighter.adapters.openai_chat.stream import ReplyAssembler
from lamplighter.adapters.request_images import LoadedImages, with_images
from lamplighter.adapters.streamed_http import FailureWords, StreamedHttp
from lamplighter.adapters.wire_calls import to_bytes
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    parse_object,
    whole_in,
)
from lamplighter.ports import (
    BlobStore,
    Clock,
    ErrorEvent,
    Failure,
    JsonValue,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    check_request,
)

type ServerKind = Literal["llama.cpp", "vllm-metal", "mlx-lm"]
type CountKind = Literal["llama_cpp", "vllm", "none"]
# Gives the command line of the program listening on 127.0.0.1 at a port,
# or None, within the seconds given.
type PortOwner = Callable[[int, float], str | None]

_MESSAGES_PATH = "/v1/chat/completions"
# Each server's exact count of a chat request, with its template applied,
# and the field the count comes back in.
_COUNT_CALLS: dict[str, tuple[str, str]] = {
    "llama_cpp": ("/v1/chat/completions/input_tokens", "input_tokens"),
    "vllm": ("/tokenize", "count"),
}
# The HealthCheck port's bound on one answer.
_HEALTH_SECONDS = 2.0


class OpenAIChatModel:
    """One model on a chat completions server on this Mac.

    Satisfies ModelClient and HealthCheck. It builds its own HTTP client,
    which reads no proxy from the environment and follows no redirect, so no
    call can be carried off this Mac.
    """

    def __init__(
        self,
        profile: ModelProfile,
        base_url: str,
        server_dir: str,
        port_owner: PortOwner,
        clock: Clock,
        blobs: BlobStore,
        *,
        server_kind: ServerKind,
        count: CountKind,
        call_markers: tuple[str, ...],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Take the profile, the server's address and folder, and how to find its owner.

        `server_dir` is the folder the server's program is installed in, and
        `blobs` holds the images of the requests.
        `count` names the server's endpoint for an exact count of a request.
        `call_markers` are texts only a tool call in the model's own markup
        holds. `transport` is for tests only, where it is a made-up server.
        Raises ValueError for a profile of another adapter and for an
        address that might leave this Mac.
        """
        if profile.adapter != ADAPTER:
            # This adapter puts its own name on reasoning parts and failures.
            # A profile under another name would disagree with them.
            raise ValueError(f"this profile is for the adapter {profile.adapter!r}")
        base = local_address(base_url)
        if base is None:
            raise ValueError(f"the address {base_url!r} might not stay on this Mac")
        self._profile = profile
        self._base = base
        self._port = int(base.rsplit(":", 1)[1])
        self._server_dir = os.path.normpath(os.path.expanduser(server_dir))
        self._port_owner = port_owner
        self._clock = clock
        self._blobs = blobs
        self._server_kind = server_kind
        self._count = count
        self._markers = call_markers
        self._http = httpx.AsyncClient(
            trust_env=False, follow_redirects=False, transport=transport
        )
        words = FailureWords(
            failure,
            # A server on this Mac says nothing in its headers this client uses.
            lambda status, headers, body: failure_for_response(status, body),
            may_retry,
        )
        self._calls = StreamedHttp(self._http, clock, words)

    @property
    def profile(self) -> ModelProfile:
        """The profile given when this client was built."""
        return self._profile

    async def aclose(self) -> None:
        """Close the HTTP client this adapter built."""
        await self._http.aclose()

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        """Send the request and yield the reply as events.

        A request whose count plus `max_output` is above the window is not
        sent: the reply is one `too_large` error.
        """
        problem = check_request(self._profile, request)
        if problem is not None:
            yield ErrorEvent(failure=problem, model_reported=None, skipped=0)
            return
        deadline = self._clock.monotonic() + request.deadline_ms / 1000
        request, images = await with_images(self._blobs, self._profile, request)
        # Cache hints have no field in this format, so they are not sent.
        if self._count != "none":
            room = await self._room(request, images, request.retries, deadline)
            if room is not None:
                yield ErrorEvent(failure=room, model_reported=None, skipped=0)
                return
        body = render_request(self._profile.model, request, images)
        # The end checks read markup more strictly where calls were offered.
        has_tools = bool(request.tools)
        events = self._calls.stream(
            self._base + _MESSAGES_PATH,
            body,
            lambda: ReplyAssembler(body, has_tools, self._markers),
            request.retries,
            deadline,
        )
        # Closed with this stream, so a caller that stops part way ends the call.
        async with contextlib.aclosing(events):
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Ask the server for its exact count of the prompt.

        A server with no count endpoint gives `unavailable`.
        """
        problem = check_request(self._profile, request)
        if problem is not None:
            return problem
        if self._count == "none":
            return failure("unavailable", {"count": "this server cannot count"})
        deadline = self._clock.monotonic() + request.deadline_ms / 1000
        request, images = await with_images(self._blobs, self._profile, request)
        return await self._counted(request, images, request.retries, deadline)

    async def health(self) -> Failure | None:
        """Say whether the server is up, serves this model, and runs from its folder."""
        try:
            return await asyncio.wait_for(self._health_checks(), _HEALTH_SECONDS)
        except TimeoutError:
            return failure("unavailable", {"health": "no answer within two seconds"})

    async def _room(
        self,
        request: ModelRequest,
        images: LoadedImages,
        retries: int,
        deadline: float,
    ) -> Failure | None:
        """Give a Failure when the request leaves no room for its reply, or None."""
        counted = await self._counted(request, images, retries, deadline)
        if isinstance(counted, Failure):
            return counted
        if counted + request.max_output <= self._profile.window:
            return None
        detail: dict[str, JsonValue] = {
            "counted": counted,
            "max_output": request.max_output,
            "window": self._profile.window,
        }
        return failure("too_large", detail)

    async def _counted(
        self,
        request: ModelRequest,
        images: LoadedImages,
        retries: int,
        deadline: float,
    ) -> int | Failure:
        """Count the request by the server's endpoint, with the usual retries."""
        path, field = _COUNT_CALLS[self._count]
        body = to_bytes(prompt(self._profile.model, request, images))

        def count(answer: bytes) -> int:
            return whole_in(parse_object(answer.decode("utf-8", "replace")), field)

        return await self._calls.answer(
            self._base + path, body, count, retries, deadline
        )

    async def _health_checks(self) -> Failure | None:
        started = self._clock.monotonic()
        answer = await self._get("/health")
        if isinstance(answer, Failure):
            return answer
        if self._server_kind != "mlx-lm":
            # mlx_lm.server lists a folder and not the name it serves, and
            # sends an empty body when it has no Hugging Face cache folder.
            listed = await self._get("/v1/models")
            if isinstance(listed, Failure):
                return listed
            wrong = self._wrong_list(listed)
            if wrong is not None:
                return wrong
        left = _HEALTH_SECONDS - (self._clock.monotonic() - started)
        owner = await asyncio.to_thread(self._port_owner, self._port, max(left, 0.0))
        return self._wrong_owner(owner)

    async def _get(self, path: str) -> bytes | Failure:
        """Give the body of a GET that answered 200, or `unavailable`."""
        try:
            response = await self._http.get(self._base + path, timeout=None)
        except httpx.RequestError as problem:
            detail: dict[str, JsonValue] = {"transport_message": str(problem)}
            return failure("unavailable", {"path": path, **detail})
        if response.status_code != 200:
            status = response.status_code
            return failure("unavailable", {"path": path, "status": status})
        return response.content

    def _wrong_list(self, body: bytes) -> Failure | None:
        """Give `fatal` when the server's list of models lacks this model."""
        try:
            answer = parse_object(body.decode("utf-8", "replace"))
            names = {
                as_object(entry).get("id") for entry in list_or_empty(answer["data"])
            }
        except (Unreadable, KeyError) as problem:
            detail = f"the list is unreadable: {problem}"
            return failure("fatal", {"models": detail})
        if self._profile.model in names:
            return None
        detail = f"the server lists no {self._profile.model}"
        return failure("fatal", {"models": detail})

    def _wrong_owner(self, owner: str | None) -> Failure | None:
        """Give a Failure unless the program on the port runs from the server folder."""
        if owner is None:
            detail = "no program could be found listening on the port"
            return failure("unavailable", {"port_owner": detail})
        program = os.path.normpath(owner.split(maxsplit=1)[0]) if owner.strip() else ""
        if os.path.isabs(program) and program.startswith(self._server_dir + os.sep):
            return None
        # A tunnel or a proxy on the port would answer as the server does.
        return failure("fatal", {"port_owner": f"the port is held by {program!r}"})
