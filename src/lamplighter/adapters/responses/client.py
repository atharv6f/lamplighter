"""The model client that calls a provider's Responses API over HTTP."""

import contextlib
from collections.abc import AsyncGenerator, Callable, Generator, Mapping

import httpx

from lamplighter.adapters.request_images import with_images
from lamplighter.adapters.responses.errors import (
    failure,
    failure_for_response,
    may_retry,
)
from lamplighter.adapters.responses.parts import prompt, render_request
from lamplighter.adapters.responses.provider import Provider
from lamplighter.adapters.responses.stream import ReplyAssembler
from lamplighter.adapters.streamed_http import FailureWords, StreamedHttp
from lamplighter.adapters.wire_calls import to_bytes
from lamplighter.adapters.wire_json import parse_object, whole_in
from lamplighter.ports import (
    BlobStore,
    Clock,
    ErrorEvent,
    Failure,
    FailureKind,
    JsonValue,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    check_request,
)


class _KeyAuth(httpx.Auth):
    """Sets the key on each request as it is sent, so no header store holds it.

    The key is asked for at each request, so a new one is used at once. A
    request sent with none is refused by the provider as unauthorised.
    """

    def __init__(self, key: Callable[[], Secret | None]) -> None:
        self._key = key

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response]:
        key = self._key()
        if key is not None:
            request.headers["authorization"] = f"Bearer {key.reveal()}"
        yield request


class ResponsesModel:
    """One model of a provider that offers the Responses API. Satisfies ModelClient.

    The key reaches a request only as it is sent, so neither this client nor
    the HTTP client shows it in a `repr` or in its headers. The HTTP client
    should be built with `trust_env=False`, so it reads no proxy, no
    `.netrc` and no key-log setting from the environment.
    """

    def __init__(
        self,
        provider: Provider,
        profile: ModelProfile,
        key: Callable[[], Secret | None],
        http: httpx.AsyncClient,
        clock: Clock,
        blobs: BlobStore,
    ) -> None:
        """Take the provider, the profile, the key's giver and where images are kept."""
        if profile.adapter != provider.name:
            # The provider's name goes on reasoning parts and failures. A
            # profile under another name would disagree with them.
            raise ValueError(f"this profile is for the adapter {profile.adapter!r}")
        self._provider = provider
        self._profile = profile
        self._clock = clock
        self._blobs = blobs

        def make(kind: FailureKind, detail: dict[str, JsonValue]) -> Failure:
            return failure(provider, kind, detail)

        def for_response(
            status: int, headers: Mapping[str, str], body: bytes
        ) -> Failure:
            return failure_for_response(provider, status, headers, body)

        words = FailureWords(make, for_response, may_retry)
        self._calls = StreamedHttp(http, clock, words, _KeyAuth(key))

    @property
    def profile(self) -> ModelProfile:
        """The profile given when this client was built."""
        return self._profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        """Send the request and yield the reply as events."""
        problem = check_request(self._profile, request)
        if problem is not None:
            yield ErrorEvent(failure=problem, model_reported=None, skipped=0)
            return
        deadline = self._clock.monotonic() + request.deadline_ms / 1000
        model = self._profile.model
        sent, images = await with_images(self._blobs, self._profile, request)
        body = render_request(self._provider, model, sent, images)
        events = self._calls.stream(
            f"{self._provider.base_url}/responses",
            body,
            lambda: ReplyAssembler(self._provider, model, body),
            request.retries,
            deadline,
        )
        # Closed with this stream, so a caller that stops part way ends the call.
        async with contextlib.aclosing(events):
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Ask the provider for its exact count of the prompt.

        A provider with no count endpoint gives `unavailable`.
        """
        problem = check_request(self._profile, request)
        if problem is not None:
            return problem
        if not self._provider.counts:
            why = "this provider cannot count a prompt"
            return failure(self._provider, "unavailable", {"count": why})
        deadline = self._clock.monotonic() + request.deadline_ms / 1000
        sent, images = await with_images(self._blobs, self._profile, request)
        return await self._calls.answer(
            f"{self._provider.base_url}/responses/input_tokens",
            to_bytes(prompt(self._provider, self._profile.model, sent, images)),
            _count_in,
            request.retries,
            deadline,
        )


def _count_in(answer: bytes) -> int:
    return whole_in(parse_object(answer.decode("utf-8", "replace")), "input_tokens")
