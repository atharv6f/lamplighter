"""The model step saves when the first piece of a reply's text came."""

import asyncio
from collections.abc import AsyncGenerator

from lamplighter.adapters import ScriptedReply
from lamplighter.core import TurnEnd, run_turn
from lamplighter.ports import (
    Clock,
    Event,
    Failure,
    ModelEvent,
    ModelProfile,
    ModelRequest,
    TextEvent,
    TextPart,
    ToolCallPart,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import JumpingClock

WAIT_S = 2
PAUSE_S = 3


class _PausingModel:
    """Waits on the clock after each reply's first text piece. Satisfies ModelClient.

    So the first piece comes well before the reply ends, and a time taken at
    the end, or at the last piece, is not the first piece's.
    """

    def __init__(self, inner: ModelByRequest, clock: Clock) -> None:
        self._inner = inner
        self._clock = clock

    @property
    def profile(self) -> ModelProfile:
        return self._inner.profile

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        paused = False
        async for event in self._inner.stream(request):
            yield event
            if isinstance(event, TextEvent) and not paused:
                paused = True
                await self._clock.sleep(PAUSE_S)

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        return await self._inner.count_tokens(request)


def responses(*turns: ScriptedReply) -> list[Event]:
    """Run one turn whose model waits before each reply, and give its responses."""

    async def scenario() -> list[Event]:
        clock = JumpingClock()
        model = ModelByRequest(in_order(*turns), clock, WAIT_S)
        loop = in_memory(_PausingModel(model, clock), clock)
        accepted = await loop.inbox.accept(inbound("m1", "Tell me the time."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
        events = await loop.log.read(SESSION, 0)
        assert not isinstance(events, Failure), events
        return [e for e in events if e.type == "model_response"]

    return asyncio.run(scenario())


def test_a_reply_with_text_saves_the_time_to_its_first_piece() -> None:
    (response,) = responses(ScriptedReply((TextPart("It is noon."),), "end"))
    assert response.payload["first_text_ms"] == WAIT_S * 1000
    assert response.duration_ms == (WAIT_S + PAUSE_S) * 1000


def test_a_reply_of_only_tool_calls_saves_no_time() -> None:
    time = ToolCallPart(id="c1", name="current_time", arguments={})
    calls, text = responses(
        ScriptedReply((time,), "tool_calls"),
        ScriptedReply((TextPart("It is noon."),), "end"),
    )
    assert "first_text_ms" not in calls.payload
    assert text.payload["first_text_ms"] == WAIT_S * 1000
