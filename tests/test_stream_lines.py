"""Tests for the bounded wait the socket's wires use for each write and close."""

import asyncio
import gc
from typing import Any

import pytest

from lamplighter.adapters.stream_lines import within_bound
from tests.waiting_clock import WaitingClock


async def _cancelled_as_its_work_fails() -> None:
    async def close_failing() -> None:
        waiting.cancel()
        raise ConnectionResetError

    waiting = asyncio.ensure_future(within_bound(close_failing(), WaitingClock()))
    with pytest.raises(asyncio.CancelledError):
        await waiting


def test_a_wait_cancelled_as_its_work_fails_leaves_no_error_unread() -> None:
    # The service stops a connection by cancelling its task, which may be
    # waiting on a close that fails in the same moment.
    async def play() -> list[dict[str, Any]]:
        lost: list[dict[str, Any]] = []
        asyncio.get_running_loop().set_exception_handler(
            lambda _loop, context: lost.append(context)
        )
        await _cancelled_as_its_work_fails()
        # asyncio logs an error no one read once its task is let go.
        gc.collect()
        await asyncio.sleep(0)
        return lost

    assert asyncio.run(play()) == []


def test_a_wait_cancelled_before_its_work_ends_cancels_the_work() -> None:
    async def play() -> bool:
        began = asyncio.Event()
        ended = asyncio.Event()

        async def close_never_ending() -> None:
            began.set()
            try:
                await asyncio.Event().wait()
            finally:
                ended.set()

        waiting = asyncio.ensure_future(
            within_bound(close_never_ending(), WaitingClock())
        )
        await began.wait()
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        await asyncio.sleep(0)
        return ended.is_set()

    assert asyncio.run(play())
