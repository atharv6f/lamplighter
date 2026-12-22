"""Send one request to a model and fold its reply, with no tool run and no retry.

A developer asks the model again at one saved step to see whether it would
do the same. Nothing of the answer is acted on, and nothing is saved here:
the caller shows it.
"""

import asyncio
from collections.abc import Callable
from contextlib import aclosing
from dataclasses import dataclass

from lamplighter.core.reply import Reply, fold_reply
from lamplighter.ports import ModelClient, ModelEvent, ModelRequest, Usage, UsageEvent

# How often a stop you asked for is looked at while the model answers.
_LOOK_S = 1.0

# Says whether you asked to stop.
type StopAsked = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class Stopped:
    """A call you stopped: whether the request had gone out, and the counts that came.

    A request that went out may have been billed, so its caller counts it
    as spent: by `usage` when counts arrived, as a call with no price else.
    """

    sent: bool
    usage: Usage | None


async def ask_once(
    model: ModelClient, request: ModelRequest, stop: StopAsked
) -> Reply | Stopped:
    """Give the model's whole reply, or what a stop you asked for left.

    A call that failed is a reply that ends with its error, as the model's
    client gives it. Closing the stream, which a stop does, ends the call.
    """
    got: list[ModelEvent] = []
    sent: list[bool] = []
    reading = asyncio.ensure_future(_read(model, request, got, sent))
    try:
        while not reading.done():
            if stop():
                return Stopped(bool(sent), _usage(got))
            await asyncio.wait({reading}, timeout=_LOOK_S)
        await reading
    finally:
        if not reading.done():
            reading.cancel()
            await asyncio.gather(reading, return_exceptions=True)
    return fold_reply(got)


async def _read(
    model: ModelClient, request: ModelRequest, got: list[ModelEvent], sent: list[bool]
) -> None:
    # Marked before the stream is opened: from here the request may be out.
    sent.append(True)
    async with aclosing(model.stream(request)) as stream:
        async for event in stream:
            got.append(event)


def _usage(got: list[ModelEvent]) -> Usage | None:
    counts = [event.usage for event in got if isinstance(event, UsageEvent)]
    return counts[-1] if counts else None
