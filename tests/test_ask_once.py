"""One request sent to a model, folded into its reply, and stopped when you ask."""

import asyncio
from collections.abc import AsyncGenerator

from lamplighter.core.ask_once import Stopped, ask_once
from lamplighter.ports import (
    ModelEvent,
    ModelProfile,
    ModelRequest,
    StopEvent,
    TextEvent,
)
from tests.model_by_request import PROFILE

REQUEST = ModelRequest(
    system=("Made-up system text.",),
    messages=(),
    tools=(),
    max_output=100,
    cache_hints=(),
    deadline_ms=1_000,
    retries=0,
)


class Slow:
    """A model that writes one word, then waits until its stream is closed."""

    def __init__(self) -> None:
        self.closed = False

    @property
    def profile(self) -> ModelProfile:
        return PROFILE

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        del request
        try:
            yield TextEvent(index=0, text="Made-up")
            await asyncio.sleep(3600)
            yield StopEvent("end", "end", None, 0)
        finally:
            self.closed = True

    async def count_tokens(self, request: ModelRequest) -> int:
        del request
        return 0


class Quick(Slow):
    """A model that answers at once."""

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        del request
        yield TextEvent(index=0, text="Made-up answer.")
        yield StopEvent("end", "end", None, 0)


def test_the_whole_reply_is_folded() -> None:
    reply = asyncio.run(ask_once(Quick(), REQUEST, lambda: False))
    assert not isinstance(reply, Stopped) and isinstance(reply.end, StopEvent)


def test_a_stop_asked_while_the_model_answers_closes_the_call() -> None:
    model = Slow()
    asked = [False]

    async def scene() -> object:
        task = asyncio.ensure_future(ask_once(model, REQUEST, lambda: asked[0]))
        await asyncio.sleep(0.05)
        asked[0] = True
        return await asyncio.wait_for(task, timeout=5)

    # The request was out, and no counts came.
    assert asyncio.run(scene()) == Stopped(sent=True, usage=None)
    assert model.closed


def test_a_stop_asked_before_the_call_sends_nothing() -> None:
    model = Slow()
    assert asyncio.run(ask_once(model, REQUEST, lambda: True)) == Stopped(False, None)
