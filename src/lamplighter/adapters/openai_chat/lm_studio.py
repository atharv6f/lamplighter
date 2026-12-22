"""The model client that calls one of the models LM Studio has on this Mac."""

import asyncio
import contextlib
from collections.abc import AsyncGenerator, Generator
from typing import Any

import httpx

from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.openai_chat.errors import (
    failure,
    failure_for_response,
    may_retry,
)
from lamplighter.adapters.openai_chat.parts import ADAPTER, render_request
from lamplighter.adapters.openai_chat.stream import ReplyAssembler, local_reading
from lamplighter.adapters.port_holder import HoldsPort, wrong_holder
from lamplighter.adapters.request_images import with_images
from lamplighter.adapters.streamed_http import FailureWords, StreamedHttp
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    object_or_empty,
    parse_object,
    text_in,
    whole_or_none,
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

# LM Studio's own calls, which list the models and load one.
_MODELS_PATH = "/api/v1/models"
_CHAT_PATH = "/v1/chat/completions"
# The HealthCheck port's bound on one answer.
_HEALTH_SECONDS = 2.0


class LmStudioModel:
    """One model of LM Studio's, loaded with the profile's window before a call.

    Satisfies ModelClient and HealthCheck. A chat request cannot say how
    large a window it needs: LM Studio loads a model that is not in memory
    with a setting of its own, which is often a few thousand tokens. So this
    client loads it first, and closes a copy that was loaded with less, as
    one model twice in memory rarely fits. It builds its own HTTP client,
    which reads no proxy from the environment and follows no redirect.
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
        """Take the profile, LM Studio's address, and what checks who is there.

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
        self._reading = local_reading(profile.model)
        self._base = base
        self._port = int(base.rsplit(":", 1)[1])
        self._holds_port = holds_port
        self._clock = clock
        self._blobs = blobs
        self._markers = call_markers
        # Two calls at once would each load a copy.
        self._loading = asyncio.Lock()
        self._http = httpx.AsyncClient(
            trust_env=False, follow_redirects=False, transport=transport
        )
        words = FailureWords(
            failure,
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
        """Load the model if it has to be, then send the request.

        The time it takes to load counts against the request's deadline.
        """
        deadline = self._clock.monotonic() + request.deadline_ms / 1000
        problem = check_request(self._profile, request)
        if problem is None:
            problem = await self._made_ready(request.deadline_ms / 1000)
        if problem is not None:
            yield ErrorEvent(failure=problem, model_reported=None, skipped=0)
            return
        # Cache hints have no field in this format, so they are not sent.
        request, images = await with_images(self._blobs, self._profile, request)
        body = render_request(self._profile.model, request, images)
        has_tools = bool(request.tools)
        events = self._calls.stream(
            self._base + _CHAT_PATH,
            body,
            lambda: ReplyAssembler(self._reading, body, has_tools, self._markers),
            request.retries,
            deadline,
        )
        # Closed with this stream, so a caller that stops part way ends the call.
        async with contextlib.aclosing(events):
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Give `unavailable`: LM Studio has no way to count a prompt."""
        problem = check_request(self._profile, request)
        if problem is not None:
            return problem
        return failure("unavailable", {"count": "LM Studio cannot count"})

    async def health(self) -> Failure | None:
        """Say whether LM Studio is up and has this model on this Mac.

        A model that is not in memory is healthy: the next call loads it.
        """
        try:
            return await asyncio.wait_for(self._health_checks(), _HEALTH_SECONDS)
        except TimeoutError:
            return failure("unavailable", {"health": "no answer within two seconds"})

    async def _health_checks(self) -> Failure | None:
        started = self._clock.monotonic()
        try:
            entry = await self._entry()
        except _Stopped as stopped:
            return stopped.failure
        if entry is None:
            return self._not_there()
        left = _HEALTH_SECONDS - (self._clock.monotonic() - started)
        wrong = await wrong_holder(self._holds_port, self._port, left)
        return None if wrong is None else failure(*wrong)

    async def _made_ready(self, seconds: float) -> Failure | None:
        """Load the model with the profile's window, or say what stopped it."""
        try:
            async with asyncio.timeout(seconds), self._loading:
                entry = await self._entry()
                if entry is None:
                    return self._not_there()
                await self._load_wide_enough(entry)
        except TimeoutError:
            return failure("timeout", {"load": "the model took too long to load"})
        except _Stopped as stopped:
            return stopped.failure
        return None

    async def _load_wide_enough(self, entry: dict[str, Any]) -> None:
        window = self._profile.window
        wide = {copy: held >= window for copy, held in _copies(entry).items()}
        # A small copy is closed even beside a wide one: a call names the
        # model and not the copy, so either could take it.
        for copy in (copy for copy, fits in wide.items() if not fits):
            await self._ask("POST", "/unload", {"instance_id": copy})
        if not any(wide.values()):
            await self._ask(
                "POST",
                "/load",
                {"model": self._profile.model, "context_length": window},
            )

    async def _entry(self) -> dict[str, Any] | None:
        """Give what LM Studio lists of this model, or None when it has none."""
        listed = await self._ask("GET", "", None)
        with _reading():
            entries = map(as_object, list_or_empty(listed.get("models")))
            return next(
                (e for e in entries if e.get("key") == self._profile.model), None
            )

    async def _ask(
        self, method: str, path: str, body: dict[str, JsonValue] | None
    ) -> dict[str, Any]:
        """Make one of LM Studio's own calls. Raises `_Stopped` for any other answer."""
        try:
            response = await self._http.request(
                method, self._base + _MODELS_PATH + path, json=body, timeout=None
            )
        except httpx.RequestError as problem:
            detail: dict[str, JsonValue] = {"transport_message": str(problem)}
            raise _Stopped(failure("unavailable", detail)) from problem
        if response.status_code != 200:
            raise _Stopped(failure_for_response(response.status_code, response.content))
        with _reading():
            return parse_object(response.content.decode("utf-8", "replace"))

    def _not_there(self) -> Failure:
        detail = f"LM Studio has no {self._profile.model}"
        return failure("fatal", {"models": detail})


class _Stopped(Exception):
    """A failure that ends a step made of several calls. Caught in this file."""

    def __init__(self, why: Failure) -> None:
        super().__init__(why.message)
        self.failure = why


@contextlib.contextmanager
def _reading() -> Generator[None]:
    """Turn an answer that cannot be read into `_Stopped`."""
    try:
        yield
    except Unreadable as problem:
        why = failure("fatal", {"models": f"the answer is unreadable: {problem}"})
        raise _Stopped(why) from problem


def _copies(entry: dict[str, Any]) -> dict[str, int]:
    """Give the window of each copy of the model that is in memory, by its id."""
    copies: dict[str, int] = {}
    with _reading():
        for copy in map(as_object, list_or_empty(entry.get("loaded_instances"))):
            settings = object_or_empty(copy.get("config"))
            copies[text_in(copy, "id")] = whole_or_none(settings, "context_length") or 0
    return copies
