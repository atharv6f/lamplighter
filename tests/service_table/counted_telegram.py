"""The Telegram channel with its calls counted, and the row each send is for."""

import contextlib
from collections.abc import AsyncGenerator, Callable
from contextvars import ContextVar
from zoneinfo import ZoneInfo

import httpx

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.ports import (
    Clock,
    DeliveryReceipt,
    Failure,
    Inbound,
    KeepImage,
    Outbound,
    Secret,
)
from tests.port_counter import Counter

# The row whose send is under way in this task. The made-up Telegram's
# answer runs in the task that called it, so it reads the row there, and a
# notice or a progress line sent from another task has none.
_SENDING: ContextVar[Outbound | None] = ContextVar("sending", default=None)


def sending() -> Outbound | None:
    """Give the outbox row whose send is under way in this task, if any."""
    return _SENDING.get()


class RowTelegram(TelegramChannel):
    """The Telegram channel, with `sending` giving the row its `send` is under way for.

    The made-up Telegram keeps the row as shown once it takes the message,
    whatever `send` then answers. Counting is apart, in `CountedTelegram`,
    so a run with no counted call still shows the outside each row.
    """

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        """Show one message, with `sending` giving its row."""
        under_way = _SENDING.set(out)
        try:
            return await super().send(out)
        finally:
            _SENDING.reset(under_way)


class CountedTelegram(RowTelegram):
    """Counts `receive`, `ack`, `send` and `show_progress`, as `CountedChannel` does.

    It is the channel itself, not a wrapper, because the service needs a
    Telegram channel, with its notices and its close. Each update `receive`
    gives is one call: the poll that gives it is the one that confirms the
    update before it.
    """

    def __init__(
        self,
        token: Secret,
        owner_id: int,
        zone: Callable[[], ZoneInfo],
        clock: Clock,
        keep_image: KeepImage,
        transport: httpx.AsyncBaseTransport,
        counter: Counter,
    ) -> None:
        """Talk as `TelegramChannel` does, and count on `counter`."""
        super().__init__(token, owner_id, zone, clock, keep_image, transport)
        self._counter = counter

    async def receive(self) -> AsyncGenerator[Inbound]:
        """Yield each update as the channel does, each one a counted call."""
        # Closed with this generator, so a kill leaves no generator to end.
        async with contextlib.aclosing(super().receive()) as updates:
            while True:
                yield await self._counter.around("channel.receive", updates.__anext__)

    async def ack(self, native_id: str) -> None:
        """Move past the update, as a counted call."""
        await self._counter.around(
            "channel.ack", lambda: super(CountedTelegram, self).ack(native_id)
        )

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        """Show one message, as a counted call, with `sending` giving its row."""
        return await self._counter.around(
            "channel.send", lambda: super(CountedTelegram, self).send(out)
        )

    async def show_progress(self, run_id: str, text: str) -> None:
        """Show a progress line, as a counted call."""
        await self._counter.around(
            "channel.show_progress",
            lambda: super(CountedTelegram, self).show_progress(run_id, text),
        )
