"""A request that seems too large is counted by its model before anything is taken."""

import asyncio
import dataclasses
import math
from collections.abc import AsyncGenerator, Awaitable, Callable
from functools import partial

from lamplighter.core import GaveWay, GivesWay, RightOfWay, RunSpec, TurnEnd, run_turn
from lamplighter.core.token_estimate import front_bytes, messages_bytes
from lamplighter.ports import (
    Failure,
    ModelClient,
    ModelEvent,
    ModelProfile,
    ModelRequest,
)
from tests.ladder_kit import on_this_mac
from tests.loop_kit import in_memory, stop_now
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_context_step import Reader, asked, reading
from tests.waiting_clock import JumpingClock


def half_the_estimate(request: ModelRequest) -> int:
    """The count of a made-up tokenizer of four bytes a token."""
    size = front_bytes(request.tools, request.system) + messages_bytes(request.messages)
    return size // 4


async def first_estimate(model: ModelClient, spec: RunSpec) -> object:
    """Read one page with `model`, and give the estimate its first request saved."""
    loop = dataclasses.replace(reading(ModelByRequest(Reader(1))), model=model)
    ended = await asked(loop, spec)
    assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
    events = await loop.events(SESSION)
    first = next(event for event in events if event.type == "model_request")
    return first.payload["estimate"]


def spec_with_limit(limit: int) -> RunSpec:
    context = dataclasses.replace(SPEC.context, max_prompt_tokens=limit)
    return dataclasses.replace(SPEC, context=context, system_texts=("x" * 6_000,))


def test_a_first_request_that_fits_by_the_model_s_own_count_is_sent() -> None:
    # As of a job whose accounts' tools seem too large: 3,000 tokens and more
    # at the settings' rate, and half of that by the model's count.
    spec = spec_with_limit(2_800)
    model = ModelByRequest(Reader(1), counts=half_the_estimate)
    saved = asyncio.run(first_estimate(model, spec))
    assert saved == half_the_estimate(model.requests[0])


def test_the_most_a_count_can_be_out_by_is_added_to_it() -> None:
    rough = dataclasses.replace(SPEC.models[0].profile, count_error_permille=100)
    named = dataclasses.replace(SPEC.models[0], profile=rough)
    spec = dataclasses.replace(spec_with_limit(2_800), models=(named,))
    model = ModelByRequest(Reader(1), counts=half_the_estimate)
    saved = asyncio.run(first_estimate(model, spec))
    count = half_the_estimate(model.requests[0])
    assert saved == math.ceil(count * 1.1)


def test_a_request_that_seems_to_fit_is_never_counted() -> None:
    def never(request: ModelRequest) -> int:
        del request
        raise AssertionError("the request was counted")

    asyncio.run(
        first_estimate(ModelByRequest(Reader(1), counts=never), spec_with_limit(9_000))
    )


class CountsForEver:
    """A model whose count never comes, and what happens as it is asked for one."""

    def __init__(self, asked: Callable[[], Awaitable[None]] | None = None) -> None:
        self.inner, self.asked = ModelByRequest(Reader(1)), asked

    @property
    def profile(self) -> ModelProfile:
        return self.inner.profile

    def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        return self.inner.stream(request)

    async def count_tokens(self, request: ModelRequest) -> int | Failure:
        if self.asked is not None:
            await self.asked()
        await asyncio.Event().wait()
        raise AssertionError("the count came")


def test_a_stop_while_the_model_counts_ends_the_run_cancelled() -> None:
    async def scenario() -> None:
        loop = reading(ModelByRequest(Reader(1)))
        model = CountsForEver(partial(stop_now, loop, "s1"))
        loop = dataclasses.replace(loop, model=model)
        ended = await asked(loop, spec_with_limit(2_800))
        assert isinstance(ended, TurnEnd) and ended.reason == "cancelled", ended
        assert model.inner.requests == []

    asyncio.run(scenario())


def test_a_count_is_dropped_when_a_chat_needs_the_model() -> None:
    async def scenario() -> None:
        way = RightOfWay(lambda: None, lambda: False)

        async def a_chat_calls() -> None:
            way.take()

        loop = reading(ModelByRequest(Reader(1)))
        loop = dataclasses.replace(loop, model=CountsForEver(a_chat_calls))
        await loop.inbox.accept(inbound("m1", "Read it."))
        spec = on_this_mac(spec_with_limit(2_800), kept_here=False)
        deps = dataclasses.replace(loop.deps, way=GivesWay(way))
        assert await run_turn(SESSION, spec, deps) == GaveWay(
            SESSION, "the_chat_is_done"
        )
        # No request was sent, so there is no step to take back.
        kinds = [event.type for event in await loop.events(SESSION)]
        assert kinds[-1] == "route_decided"

    asyncio.run(scenario())


def test_a_count_that_never_comes_leaves_the_estimate() -> None:
    async def scenario() -> None:
        clock = JumpingClock()
        loop = in_memory(ModelByRequest(Reader(1)), clock)
        loop = dataclasses.replace(loop, model=CountsForEver())
        ended = await asked(loop, spec_with_limit(2_800))
        assert isinstance(ended, TurnEnd) and ended.reason == "failed", ended
        kinds = [event.type for event in await loop.events(SESSION)]
        assert "context_too_large" in kinds and "model_request" not in kinds
        longest_ms = SPEC.model_deadline_ms + SPEC.cancel_bound_ms
        assert clock.seconds <= longest_ms / 1000 + 1

    asyncio.run(scenario())
