"""Has the model on this Mac read a new chat's instructions when the service starts.

A model reads the tools and the rules before it writes a word, which takes Qwen4
more than ten seconds, and its server keeps what it has read. Read once with
nobody waiting, they cost your first chat nothing. Nothing is read for a model at
a provider, where each call costs money.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, replace

from lamplighter.app.model_set import ModelSet
from lamplighter.core import ConfigRunParts
from lamplighter.core.new_chat_request import new_chat_request
from lamplighter.core.session_model import starts_on_this_mac
from lamplighter.ports import (
    Clock,
    ErrorEvent,
    Failure,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
)

LOOK_EVERY_S = 5.0
# At the Mac's own start the model's server may come up after the service.
AGAIN_AFTER_S = 30.0
_TRIES = 10
_log = logging.getLogger(__name__)

# What a chat that starts now runs on, or None when no settings are in use.
type NewChat = Callable[[], Awaitable[ConfigRunParts | None | Failure]]


class ReadAhead:
    """Reads a new chat's instructions once, and never in the way of other work.

    Callers can rely on this:

    - A call of a model here, through a client that `goes_first` gave, ends the
      reading before it is sent. The server stops at the end of the piece it is
      on, about two seconds later at most with Qwen4.
    - A call that starts with the very text being read, as a new chat's does,
      waits for the end of the reading. Reading that text is its own first work,
      and a server may keep a call that is cut and the next one in two places,
      so the next would read all of it again.
    - No reading starts while such a call is going on, or while `may_read` says no.
    - A reading that was ended, or that failed, is tried again, `_TRIES` times in
      all. It isn't when a chat made the last call: that one read the same text.
    """

    def __init__(self, clock: Clock, may_read: Callable[[], bool]) -> None:
        """Read nothing yet. `may_read` says whether nothing else is being done."""
        self._clock = clock
        self._may_read = may_read
        self._calls = 0
        self._last_call: ModelRequest | None = None
        self._being_read: ModelRequest | None = None
        self._reading: asyncio.Task[bool] | None = None

    def goes_first(self, models: ModelSet) -> ModelSet:
        """Give the models with each on this Mac made to end a reading when called."""
        clients = {
            name: _GoesFirst(client, self) if client.profile.stays_on_mac else client
            for name, client in models.clients.items()
        }
        return replace(models, clients=clients)

    @contextlib.asynccontextmanager
    async def call(self, request: ModelRequest) -> AsyncGenerator[None]:
        """Have the reading over, and start none while entered, to send `request`."""
        self._calls += 1
        self._last_call = request
        try:
            if self._reading is not None:
                if not _same_start(self._being_read, request):
                    self._reading.cancel()
                await asyncio.wait({self._reading})
            yield
        finally:
            self._calls -= 1

    async def run(self, new_chat: NewChat) -> None:
        """Read once, when nothing else is being done."""
        for _ in range(_TRIES):
            while self._calls or not self._may_read():
                await self._clock.sleep(LOOK_EVERY_S)
            if await self._read(new_chat):
                return
            await self._clock.sleep(AGAIN_AFTER_S)

    async def _read(self, new_chat: NewChat) -> bool:
        """Say whether nothing is left to read. False when it was ended or failed."""
        reading = asyncio.ensure_future(self._read_now(new_chat))
        self._reading = reading
        try:
            await asyncio.wait({reading})
        finally:
            # When the service stops, it is this wait that is cancelled.
            reading.cancel()
            await asyncio.wait({reading})
            self._reading = self._being_read = None
        return not reading.cancelled() and reading.result()

    async def _read_now(self, new_chat: NewChat) -> bool:
        parts = await new_chat()
        if isinstance(parts, Failure):
            _log.info("The instructions were not read ahead: %s", parts.message)
            return False
        if parts is None:
            return True
        # A chat that starts on a model here is kept here, which changes its tools
        # and its facts: see `kept_if_it_starts_here`.
        spec, deps = parts.spec(False), parts.deps
        if starts_on_this_mac(spec):
            spec, deps = parts.spec(True), parts.kept_deps
        first = await new_chat_request(spec, deps)
        # Reading again what a chat read since could push its words out of the server.
        if first is None or _same_start(self._last_call, first.request):
            return True
        self._being_read = first.request
        # Called past `_GoesFirst`, which would end this very reading.
        client = deps.models[first.model]
        called = client.client if isinstance(client, _GoesFirst) else client
        answered = False
        async with contextlib.aclosing(called.stream(first.request)) as events:
            async for event in events:
                # A model answers after it has read everything. Its one word may be the
                # start of a call, which makes no whole reply and ends as an error.
                answered = answered or not isinstance(event, ErrorEvent)
                if isinstance(event, ErrorEvent) and not answered:
                    why = event.failure.message
                    _log.info("%s did not read ahead: %s", first.model, why)
                    return False
        return True


def _same_start(one: ModelRequest | None, other: ModelRequest) -> bool:
    return one is not None and (one.tools, one.system) == (other.tools, other.system)


@dataclass(frozen=True, slots=True)
class _GoesFirst:
    """A model here whose every call comes after the reading. Satisfies ModelClient."""

    client: ModelClient
    ahead: ReadAhead

    @property
    def profile(self) -> ModelProfile:
        return self.client.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        async with (
            self.ahead.call(request),
            contextlib.aclosing(self.client.stream(request)) as events,
        ):
            async for event in events:
                yield event

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        async with self.ahead.call(request):
            return await self.client.count_tokens(request)
