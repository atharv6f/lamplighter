"""The Telegram channel to your phone, which a pairing or an unpairing replaces.

The service reads the bot's messages through one channel at a time. A
pairing puts a channel in while the service runs: one that verifies no
one while a pairing waits for its code, then one for the account that
sent it. An unpairing takes the channel out. The phone's intake is one
task for the whole run, which reads whichever channel is in, and starts
again on the next one when it is replaced.
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.ports import Failure


class _Replaced:
    """What `_until_replaced` gives when the channel was replaced first."""


# An intake that reads one channel until it fails or ends.
type Intake = Callable[[TelegramChannel], Awaitable[Failure | None]]


class PhoneLine:
    """Holds the channel in now, or None, and runs the intake on it."""

    def __init__(self, channel: TelegramChannel | None) -> None:
        """Hold `channel`, the one the service started with."""
        self._now = channel
        self._replaced = asyncio.Event()
        # Each channel put in and not yet closed: the run closes the ones it
        # leaves, and `close` the rest.
        self._open: list[TelegramChannel] = [] if channel is None else [channel]

    @property
    def channel(self) -> TelegramChannel | None:
        """Give the channel in now, or None when there is none."""
        return self._now

    def put(self, channel: TelegramChannel | None) -> None:
        """Put `channel` in place of the one in now. The run moves to it."""
        if channel is not None:
            self._open.append(channel)
        self._now = channel
        self._replaced.set()

    async def run(self, intake: Intake) -> Failure | None:
        """Run `intake` on each channel put in, in turn, until one fails or ends.

        While no channel is in, it waits for one. A replaced channel's
        intake is cancelled where it waits, and the channel closed.
        """
        while True:
            self._replaced.clear()
            channel = self._now
            if channel is None:
                await self._replaced.wait()
                continue
            ended = await self._until_replaced(intake(channel))
            if not isinstance(ended, _Replaced):
                return ended
            await self._closed(channel)

    async def close(self) -> None:
        """Close every channel still open, the one in now among them."""
        for channel in list(self._open):
            await self._closed(channel)

    async def _until_replaced(
        self, reading: Awaitable[Failure | None]
    ) -> Failure | None | _Replaced:
        task = asyncio.ensure_future(reading)
        replaced = asyncio.ensure_future(self._replaced.wait())
        try:
            done, _ = await asyncio.wait(
                {task, replaced}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            # A run cancelled from outside takes its intake with it.
            replaced.cancel()
            if not task.done():
                task.cancel()
        if task in done:
            return task.result()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return _Replaced()

    async def _closed(self, channel: TelegramChannel) -> None:
        if channel in self._open:
            self._open.remove(channel)
            await channel.close()
