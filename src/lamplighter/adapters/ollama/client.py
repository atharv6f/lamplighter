"""The model client that calls one of the models Ollama has on this Mac."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.ollama.errors import (
    failure,
    failure_for_response,
    may_retry,
)
from lamplighter.adapters.ollama.parts import ADAPTER, render_request
from lamplighter.adapters.ollama.stream import ReplyAssembler
from lamplighter.adapters.port_holder import HoldsPort, wrong_holder
from lamplighter.adapters.request_images import with_images
from lamplighter.adapters.streamed_http import FailureWords, StreamedHttp
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    parse_object,
)
from lamplighter.adapters.wire_lines import LineReader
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

# The HealthCheck port's bound on one answer.
_HEALTH_SECONDS = 2.0


class OllamaModel:
    """One model that Ollama runs on this Mac.

    Satisfies ModelClient and HealthCheck. It builds its own HTTP client,
    which reads no proxy from the environment and follows no redirect.
    Ollama also lists models that run on its own computers: such a model
    is not healthy here, so no call can be carried off this Mac.
    """

    def __init__(
        self,
        profile: ModelProfile,
        base_url: str,
        holds_port: HoldsPort,
        clock: Clock,
        blobs: BlobStore,
        *,
        call_markers: tuple[str, ...],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Take the profile, Ollama's address, and what checks who is there.

        `blobs` holds the images of the requests.
        `call_markers` are texts only a tool call in a model's own markup
        holds. `transport` is for tests only, where it is a made-up server.
        Raises ValueError for a profile of another adapter and for an
        address that might leave this Mac.
        """
        if profile.adapter != ADAPTER:
            raise ValueError(f"this profile is for the adapter {profile.adapter!r}")
        base = local_address(base_url)
        if base is None:
            raise ValueError(f"the address {base_url!r} might not stay on this Mac")
        self._profile = profile
        self._base = base
        self._port = int(base.rsplit(":", 1)[1])
        self._holds_port = holds_port
        self._clock = clock
        self._blobs = blobs
        self._markers = call_markers
        self._http = httpx.AsyncClient(
            trust_env=False, follow_redirects=False, transport=transport
        )
        words = FailureWords(
            failure,
            lambda status, headers, body: failure_for_response(status, body),
            may_retry,
        )
        self._calls = StreamedHttp(self._http, clock, words, reader=LineReader)

    @property
    def profile(self) -> ModelProfile:
        """The profile given when this client was built."""
        return self._profile

    async def aclose(self) -> None:
        """Close the HTTP client this adapter built."""
        await self._http.aclose()

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        """Send the request and yield the reply as events.

        Ollama refuses a prompt above the window, which ends the reply with
        one `too_large` error. It cuts a reply that runs past the window.
        """
        problem = check_request(self._profile, request)
        if problem is not None:
            yield ErrorEvent(failure=problem, model_reported=None, skipped=0)
            return
        # Cache hints have no field in this format, so they are not sent.
        request, images = await with_images(self._blobs, self._profile, request)
        window = self._profile.window
        body = render_request(self._profile.model, window, request, images)
        has_tools = bool(request.tools)
        events = self._calls.stream(
            self._base + "/api/chat",
            body,
            lambda: ReplyAssembler(body, has_tools, self._markers),
            request.retries,
            self._clock.monotonic() + request.deadline_ms / 1000,
        )
        # Closed with this stream, so a caller that stops part way ends the call.
        async with contextlib.aclosing(events):
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Give `unavailable`: Ollama has no way to count a prompt."""
        problem = check_request(self._profile, request)
        if problem is not None:
            return problem
        return failure("unavailable", {"count": "Ollama cannot count"})

    async def health(self) -> Failure | None:
        """Say whether Ollama is up and has this model on this Mac."""
        try:
            return await asyncio.wait_for(self._health_checks(), _HEALTH_SECONDS)
        except TimeoutError:
            return failure("unavailable", {"health": "no answer within two seconds"})

    async def _health_checks(self) -> Failure | None:
        started = self._clock.monotonic()
        try:
            answer = await self._http.get(self._base + "/api/tags", timeout=None)
        except httpx.RequestError as problem:
            return failure("unavailable", {"transport_message": str(problem)})
        if answer.status_code != 200:
            return failure("unavailable", {"status": answer.status_code})
        missing = self._missing(answer.content)
        if missing is not None:
            return missing
        left = _HEALTH_SECONDS - (self._clock.monotonic() - started)
        wrong = await wrong_holder(self._holds_port, self._port, left)
        return None if wrong is None else failure(*wrong)

    def _missing(self, body: bytes) -> Failure | None:
        """Give `fatal` unless the list has this model, run on this Mac."""
        try:
            listed = parse_object(body.decode("utf-8", "replace"))
            entries = [as_object(e) for e in list_or_empty(listed.get("models"))]
        except Unreadable as problem:
            return failure("fatal", {"models": f"the list is unreadable: {problem}"})
        name = self._profile.model
        entry = next((e for e in entries if e.get("name") == name), None)
        if entry is None:
            return failure("fatal", {"models": f"Ollama has no {name}"})
        if entry.get("remote_host") or entry.get("remote_model"):
            return failure("fatal", {"models": f"{name} does not run on this Mac"})
        return None
