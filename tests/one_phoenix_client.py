"""A sink on a Phoenix that a test can call from one event loop after another."""

from collections.abc import Awaitable, Callable, Sequence

import httpx

from lamplighter.adapters.phoenix import PhoenixSink
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.ports import Failure, Span, TracePlace


class OnePhoenixClient:
    """A Phoenix sink with a new HTTP client for each call.

    Each test step runs in an event loop of its own, and a client belongs
    to the loop it was made in.
    """

    def __init__(self, url: str) -> None:
        self.url = url
        self.leaves_this_mac = PhoenixSink(
            url, None, httpx.AsyncClient(), SystemClock()
        ).leaves_this_mac

    async def export(self, spans: Sequence[Span], place: TracePlace) -> Failure | None:
        return await self._with(lambda sink: sink.export(spans, place))

    async def clear_other_places(
        self, trace_ids: Sequence[str], place: TracePlace
    ) -> Failure | None:
        return await self._with(lambda sink: sink.clear_other_places(trace_ids, place))

    async def forget(self, chat_id: str) -> Failure | None:
        return await self._with(lambda sink: sink.forget(chat_id))

    async def _with(
        self, call: Callable[[PhoenixSink], Awaitable[Failure | None]]
    ) -> Failure | None:
        async with httpx.AsyncClient(trust_env=False) as http:
            # A real Phoenix stores in real time, so the confirm window must be
            # real seconds too.
            return await call(PhoenixSink(self.url, None, http, SystemClock()))
