"""The phone's line: the intake reads the channel in now; a replaced one closes."""

import asyncio

from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.app.phone_line import PhoneLine
from lamplighter.ports import Failure
from tests.phone_kit import StandInChannel, as_channel, stand_in

FAILED = Failure("unavailable", "none", "made up: the inbox failed", "test")


def test_the_intake_reads_each_channel_put_in_and_a_replaced_one_closes() -> None:
    first, second = StandInChannel(1), StandInChannel(2)
    line = PhoneLine(as_channel(first))
    read: list[int] = []
    cancelled: list[int] = []

    async def intake(channel: TelegramChannel) -> Failure | None:
        account = stand_in(channel).account
        read.append(account)
        if account == 2:
            return FAILED
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.append(account)
            raise
        return None

    async def scene() -> Failure | None:
        running = asyncio.ensure_future(line.run(intake))
        await asyncio.sleep(0)
        line.put(as_channel(second))
        return await running

    assert asyncio.run(scene()) is FAILED
    assert read == [1, 2] and cancelled == [1]
    assert first.closed and not second.closed
    assert line.channel is as_channel(second)


def test_with_no_channel_it_waits_for_one() -> None:
    line = PhoneLine(None)
    channel = StandInChannel(3)

    async def intake(given: TelegramChannel) -> Failure | None:
        assert given is as_channel(channel)
        return None

    async def scene() -> Failure | None:
        running = asyncio.ensure_future(line.run(intake))
        await asyncio.sleep(0)
        assert not running.done()
        line.put(as_channel(channel))
        return await running

    assert asyncio.run(scene()) is None


def test_a_channel_taken_out_is_closed_and_the_intake_waits_again() -> None:
    channel = StandInChannel(4)
    line = PhoneLine(as_channel(channel))

    async def intake(given: TelegramChannel) -> Failure | None:
        await asyncio.Event().wait()
        return None

    async def scene() -> None:
        running = asyncio.ensure_future(line.run(intake))
        await asyncio.sleep(0)
        line.put(None)
        for _ in range(5):
            await asyncio.sleep(0)
        assert channel.closed and not running.done()
        running.cancel()

    asyncio.run(scene())


def test_a_run_cancelled_from_outside_cancels_its_intake_and_close_closes_all() -> None:
    first, second = StandInChannel(5), StandInChannel(6)
    line = PhoneLine(as_channel(first))
    ended: list[str] = []

    async def intake(given: TelegramChannel) -> Failure | None:
        try:
            await asyncio.Event().wait()
        finally:
            ended.append("intake")
        return None

    async def scene() -> None:
        running = asyncio.ensure_future(line.run(intake))
        await asyncio.sleep(0)
        running.cancel()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        line.put(as_channel(second))
        await line.close()

    asyncio.run(scene())
    assert ended == ["intake"]
    assert first.closed and second.closed
