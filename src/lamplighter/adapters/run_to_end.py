"""Runs a piece of work to its end, also when its caller is stopped."""

import asyncio
from collections.abc import Awaitable


async def run_to_end[T](work: Awaitable[T]) -> T:
    """Run `work` to its end even when the caller is cancelled, then pass the cancel on.

    So a stop pressed while a service's answer is on its way, or while it is
    being saved, does not throw away tokens the service already gave.
    """
    task = asyncio.ensure_future(work)
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError
    return task.result()
