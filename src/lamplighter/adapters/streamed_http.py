"""One model call over HTTP: its deadline, its retries and its streamed reply.

The clients of the servers that speak OpenAI's formats make their calls
through this. What differs between them, the words for a failure and the
shape of the stream, each hands in.
"""

import asyncio
import contextlib
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Awaitable,
    Callable,
    Mapping,
)
from dataclasses import dataclass
from typing import Protocol

import httpx

from lamplighter.adapters.sse import SseEvent, SseReader
from lamplighter.adapters.wire_json import Unreadable
from lamplighter.ports import (
    Clock,
    ErrorEvent,
    Failure,
    FailureKind,
    JsonValue,
    ModelEvent,
    ReasoningTextEvent,
    StopEvent,
    UsageEvent,
)

# The waits Anthropic's own client libraries use between attempts, in seconds.
_FIRST_WAIT = 0.5
_LONGEST_WAIT = 8.0
# What can go wrong on the network: the deadline comes, or the library reports
# a fault. Both are expected, so both become failure values.
_NETWORK_PROBLEMS = (TimeoutError, httpx.RequestError)


class WireReader(Protocol):
    """Cuts the bytes of a body into the events its format is made of."""

    def feed(self, piece: bytes) -> list[SseEvent]:
        """Take the next bytes of the body and give every event they complete."""
        ...


class Assembler(Protocol):
    """Turns the events of one stream into model events, and knows when it is over."""

    finished: bool

    def feed(self, event: SseEvent) -> list[ModelEvent]:
        """Take one event of the stream and give the model events it completes."""
        ...

    def end_of_stream(self) -> list[ModelEvent]:
        """Say the body is over."""
        ...

    def fail(self, why: Failure) -> list[ModelEvent]:
        """End the reply with a failure."""
        ...


@dataclass(frozen=True, slots=True)
class FailureWords:
    """How one adapter says what went wrong.

    `make` builds a failure of a kind, `for_response` the one for a response
    whose status is not 200, from its status, headers and body, and
    `may_retry` says whether a call that ended with one may be tried again.
    """

    make: Callable[[FailureKind, dict[str, JsonValue]], Failure]
    for_response: Callable[[int, Mapping[str, str], bytes], Failure]
    may_retry: Callable[[Failure], bool]


@dataclass(frozen=True, slots=True)
class _Refused:
    """An attempt that failed before it gave any content.

    Nothing of the reply has reached the caller, so another attempt may follow. If
    none does, `usage` and `error` end the stream.
    """

    usage: UsageEvent | None
    error: ErrorEvent
    retry: bool


class StreamedHttp:
    """Makes the calls of one model client: a streamed reply, or one whole answer."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        clock: Clock,
        words: FailureWords,
        auth: httpx.Auth | None = None,
        reader: Callable[[], WireReader] = SseReader,
    ) -> None:
        """Take the HTTP client, the clock, the failure words and what signs a call.

        `reader` makes what cuts each streamed body into its events.
        """
        self._http = http
        self._clock = clock
        self._words = words
        self._auth = auth
        self._reader = reader

    async def stream(
        self,
        url: str,
        body: bytes,
        assembler: Callable[[], Assembler],
        retries: int,
        deadline: float,
    ) -> AsyncGenerator[ModelEvent]:
        """Send `body` and yield the reply as events, tried again only before any."""
        attempt = 0
        while True:
            refused = None
            # When the caller closes this stream part way, the attempt must be
            # closed with it. Left alone, its connection would stay open until
            # the garbage collector found it.
            attempt_events = self._attempt(url, body, assembler(), deadline)
            async with contextlib.aclosing(attempt_events) as events:
                async for event in events:
                    if isinstance(event, _Refused):
                        refused = event
                    else:
                        yield event
            if refused is None:
                return
            wait = self._wait_before_retry(refused, attempt, retries, deadline)
            if wait is None:
                if refused.usage is not None:
                    yield refused.usage
                yield refused.error
                return
            await self._clock.sleep(wait)
            attempt += 1

    async def answer[T](
        self,
        url: str,
        body: bytes,
        read: Callable[[bytes], T],
        retries: int,
        deadline: float,
    ) -> T | Failure:
        """Send `body` and give what `read` makes of the whole answer.

        `read` raises `Unreadable` for an answer that is not as documented.
        """
        attempt = 0
        while True:
            given = await self._answer_once(url, body, read, deadline)
            if not isinstance(given, _Refused):
                return given
            wait = self._wait_before_retry(given, attempt, retries, deadline)
            if wait is None:
                return given.error.failure
            await self._clock.sleep(wait)
            attempt += 1

    def _wait_before_retry(
        self, refused: _Refused, attempt: int, retries: int, deadline: float
    ) -> float | None:
        """Give the seconds to wait before the next attempt, or None for no attempt."""
        if not refused.retry or attempt >= retries:
            return None
        asked = refused.error.failure.retry_after_ms
        if asked is None:
            wait = min(_FIRST_WAIT * 2**attempt, _LONGEST_WAIT)
        else:
            wait = asked / 1000
        # An attempt that would start at or after the deadline is not made.
        # This is also why a call that ran out of time is never tried again.
        return wait if self._clock.monotonic() + wait < deadline else None

    async def _attempt(
        self, url: str, body: bytes, assembler: Assembler, deadline: float
    ) -> AsyncGenerator[ModelEvent | _Refused]:
        """Make one HTTP call and yield its events, or one _Refused.

        Only pieces of thinking may come before a _Refused.
        """
        response = await self._open(url, body, deadline)
        if isinstance(response, _Refused):
            yield response
            return
        reader = self._reader()
        chunks = response.aiter_bytes()
        usage: UsageEvent | None = None
        gave_content = False
        try:
            while not assembler.finished:
                for event in await self._read(chunks, reader, assembler, deadline):
                    if isinstance(event, UsageEvent):
                        # Held back until the last event shows who gets it.
                        usage = event
                    elif isinstance(event, ErrorEvent) and not gave_content:
                        retry = self._words.may_retry(event.failure)
                        yield _Refused(usage=usage, error=event, retry=retry)
                    elif isinstance(event, ReasoningTextEvent):
                        # Only shown, so it doesn't stand in a retry's way.
                        yield event
                    elif isinstance(event, (StopEvent, ErrorEvent)):
                        if usage is not None:
                            yield usage
                        yield event
                    else:
                        gave_content = True
                        yield event
        finally:
            await response.aclose()

    async def _open(
        self, url: str, body: bytes, deadline: float
    ) -> httpx.Response | _Refused:
        """Send one request. Give the response if its status is 200, still open."""
        # The deadline is the only time limit. The library's own limits are per
        # read, and a model may think for a long time between two reads.
        headers = {"content-type": "application/json"}
        request = self._http.build_request(
            "POST", url, content=body, headers=headers, timeout=None
        )
        try:
            response = await self._in_time(
                self._http.send(request, stream=True, auth=self._auth), deadline
            )
        except _NETWORK_PROBLEMS as problem:
            return self._refused(self._network_failure(problem))
        if response.status_code == 200:
            return response
        try:
            text = await self._in_time(response.aread(), deadline)
        except _NETWORK_PROBLEMS:
            # The status alone still says what kind of failure this is.
            text = b""
        finally:
            await response.aclose()
        why = self._words.for_response(response.status_code, response.headers, text)
        return self._refused(why)

    async def _answer_once[T](
        self, url: str, body: bytes, read: Callable[[bytes], T], deadline: float
    ) -> T | _Refused:
        """Make one call and give what `read` makes of its answer."""
        response = await self._open(url, body, deadline)
        if isinstance(response, _Refused):
            return response
        try:
            text = await self._in_time(response.aread(), deadline)
        except _NETWORK_PROBLEMS as problem:
            return self._refused(self._network_failure(problem))
        finally:
            await response.aclose()
        try:
            return read(text)
        except Unreadable as problem:
            why = self._words.make("transient", {"unreadable": str(problem)})
            return self._refused(why)

    async def _read(
        self,
        chunks: AsyncIterator[bytes],
        reader: WireReader,
        assembler: Assembler,
        deadline: float,
    ) -> list[ModelEvent]:
        """Read the next bytes of the body and give the model events they complete."""
        try:
            chunk = await self._in_time(anext(chunks, None), deadline)
        except _NETWORK_PROBLEMS as problem:
            return assembler.fail(self._network_failure(problem))
        if chunk is None:
            return assembler.end_of_stream()
        return [
            event
            for wire_event in reader.feed(chunk)
            for event in assembler.feed(wire_event)
        ]

    async def _in_time[T](self, step: Awaitable[T], deadline: float) -> T:
        """Wait for one network step. Raise TimeoutError once the deadline has come."""
        # The time left is read from the clock that was passed in, which keeps
        # counting while the Mac sleeps. The wait itself is the event loop's,
        # and its timer stops while the Mac sleeps. So a step that is waiting
        # when the lid is shut can overrun by the time it had left. The step
        # after it reads the clock again and stops at once.
        return await asyncio.wait_for(step, deadline - self._clock.monotonic())

    def _refused(self, why: Failure) -> _Refused:
        error = ErrorEvent(failure=why, model_reported=None, skipped=0)
        return _Refused(usage=None, error=error, retry=self._words.may_retry(why))

    def _network_failure(self, problem: TimeoutError | httpx.RequestError) -> Failure:
        if isinstance(problem, TimeoutError):
            why = "the deadline of the request passed"
            return self._words.make("timeout", {"reason": why})
        detail: dict[str, JsonValue] = {"transport_message": str(problem)}
        if isinstance(problem, httpx.ConnectError):
            return self._words.make("unavailable", detail)
        # The connection was made and then dropped.
        return self._words.make("transient", detail)
