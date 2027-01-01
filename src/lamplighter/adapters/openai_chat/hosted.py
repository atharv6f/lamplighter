"""The model client that calls a provider's chat completions API with a key."""

import contextlib
import functools
import re
from collections.abc import AsyncGenerator, Callable

import httpx

from lamplighter.adapters.asked_for_thinking import AskedForThinking
from lamplighter.adapters.bearer_key import BearerKey
from lamplighter.adapters.openai_chat.chat_provider import ChatProvider
from lamplighter.adapters.openai_chat.hosted_parts import (
    hosted_usage,
    render_asking_thoughts,
    render_hosted,
)
from lamplighter.adapters.openai_chat.stream import Reading, ReplyAssembler
from lamplighter.adapters.provider_errors import (
    failure,
    failure_for_response,
    failure_in_stream,
    may_retry,
)
from lamplighter.adapters.request_images import with_images
from lamplighter.adapters.streamed_http import FailureWords, StreamedHttp
from lamplighter.adapters.wire_json import object_or_empty
from lamplighter.ports import (
    BlobStore,
    Clock,
    ErrorEvent,
    Failure,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    Secret,
    check_request,
)

_CHAT_PATH = "/chat/completions"
# What Google names when a model of theirs can't give its thoughts.
_ABOUT_THOUGHTS = re.compile(r"thinking|include_?thoughts", re.IGNORECASE)


class HostedChatModel:
    """One model of a provider that takes chat completions. Satisfies ModelClient.

    The key reaches a request only as it is sent, so neither this client nor
    the HTTP client shows it. The HTTP client should be built with
    `trust_env=False`, so it reads no proxy, no `.netrc` and no key-log
    setting from the environment.
    """

    def __init__(
        self,
        provider: ChatProvider,
        address: Callable[[], str | None],
        profile: ModelProfile,
        key: Callable[[], Secret | None],
        http: httpx.AsyncClient,
        clock: Clock,
        blobs: BlobStore,
    ) -> None:
        """Take the provider, and what gives its address and its key now.

        `address` gives the part of the address before `/chat/completions`,
        or None while you have no account there.
        """
        if profile.adapter != provider.name:
            # The provider's name goes on reasoning parts and failures. A
            # profile under another name would disagree with them.
            raise ValueError(f"this profile is for the adapter {profile.adapter!r}")
        self._provider = provider
        self._address = address
        self._profile = profile
        self._clock = clock
        self._blobs = blobs
        make = functools.partial(failure, provider)
        self._reading = Reading(
            made_by=provider.name,
            model=profile.model,
            failure=make,
            failure_for_error=lambda error: failure_in_stream(
                provider, object_or_empty(error)
            ),
            usage=hosted_usage,
            tags_thoughts=provider.tags_thoughts,
        )
        self._thinking = AskedForThinking(_ABOUT_THOUGHTS)
        for_response = functools.partial(failure_for_response, provider)
        words = FailureWords(make, for_response, may_retry)
        self._calls = StreamedHttp(http, clock, words, BearerKey(key))

    @property
    def profile(self) -> ModelProfile:
        """The profile given when this client was built."""
        return self._profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        """Send the request and yield the reply as events."""
        problem = check_request(self._profile, request)
        address = self._address()
        if problem is None and address is None:
            why = "there is no account with this provider"
            problem = failure(self._provider, "needs_user", {"account": why})
        if problem is not None:
            yield ErrorEvent(failure=problem, model_reported=None, skipped=0)
            return
        deadline = self._clock.monotonic() + request.deadline_ms / 1000
        sent, images = await with_images(self._blobs, self._profile, request)

        def send(asking: bool) -> AsyncGenerator[ModelEvent]:
            render = render_asking_thoughts if asking else render_hosted
            body = render(self._provider, self._profile.model, sent, images)
            return self._calls.stream(
                f"{address}{_CHAT_PATH}",
                body,
                # A provider reads its models' own markup, so none is looked for.
                lambda: ReplyAssembler(self._reading, body, request.tools, ()),
                request.retries,
                deadline,
            )

        # Only Google has to be asked. The others think aloud by themselves.
        asks = self._provider.tags_thoughts
        events = self._thinking.stream(send) if asks else send(False)
        # Closed with this stream, so a caller that stops part way ends the call.
        async with contextlib.aclosing(events):
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        """Give `unavailable`: this format has no way to count a prompt."""
        problem = check_request(self._profile, request)
        if problem is not None:
            return problem
        why = "this provider cannot count a prompt"
        return failure(self._provider, "unavailable", {"count": why})
