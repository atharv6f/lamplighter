"""The made-up Telegram's faults: its errors, a network down, a sleep, its 24 hour drop.

Each test calls it as the service does, through the Telegram adapter's
own `BotApi`, on the jumping loop, so a wait takes no real time and the
clock says how long each call took.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any, Literal

import httpx
import pytest

from lamplighter.adapters.telegram.api import BotApi
from lamplighter.ports import Failure, JsonValue, Secret
from tests.fake_bot_api import TOKEN
from tests.sim.clock import START, SimClock
from tests.sim.loop import LoopTime, VirtualLoop
from tests.sim_bot_api import KEPT_S, Asleep, Offline, Refusal, SimBotApi

SEND: dict[str, JsonValue] = {"chat_id": 1, "text": "Made-up reply."}
# The service polls with a timeout of 50 seconds, and reads for 10 more.
POLL: dict[str, JsonValue] = {"timeout": 50}
POLL_READ_S = 60.0
SEND_READ_S = 30.0

type Scene = Callable[[BotApi, SimClock], Awaitable[None]]


def _at(seconds: float) -> timedelta:
    return timedelta(seconds=seconds)


def _run(api: SimBotApi, scene: Scene) -> None:
    """Play `scene` against `api` on the jumping loop, from START."""
    time = LoopTime()
    clock = SimClock(time)

    async def whole() -> None:
        transport = api.transport(clock, lambda: True)
        async with httpx.AsyncClient(transport=transport) as http:
            await scene(BotApi(Secret("token", TOKEN), http), clock)

    asyncio.run(whole(), loop_factory=lambda: VirtualLoop(time))


async def _send(bot: BotApi) -> Any | Failure:
    return await bot.call("sendMessage", SEND, SEND_READ_S, "unknown")


async def _poll(bot: BotApi) -> Any | Failure:
    return await bot.call("getUpdates", POLL, POLL_READ_S, "none")


def _texts(found: Any | Failure) -> list[str]:
    assert not isinstance(found, Failure), found
    return [update["message"]["text"] for update in found]


def test_a_429_answers_one_call_from_its_time_with_its_wait() -> None:
    api = SimBotApi(refusals=[Refusal(START + _at(10), 429, retry_after=7)])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        assert not isinstance(await _send(bot), Failure)
        await asyncio.sleep(10)
        refused = await _send(bot)
        assert isinstance(refused, Failure)
        assert (refused.kind, refused.effect, refused.retry_after_ms) == (
            "throttled",
            "none",
            7000,
        )
        assert not isinstance(await _send(bot), Failure)
        assert api.refusals == []

    _run(api, scene)


def test_a_409_waits_for_a_poll() -> None:
    api = SimBotApi(refusals=[Refusal(START, 409)])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        assert not isinstance(await _send(bot), Failure)
        refused = await _poll(bot)
        assert isinstance(refused, Failure) and refused.kind == "conflict"

    _run(api, scene)


def test_a_500_says_telegram_did_not_answer_as_it_should() -> None:
    api = SimBotApi(refusals=[Refusal(START, 500)])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        refused = await _send(bot)
        assert isinstance(refused, Failure)
        # A send that met a server error may have gone.
        assert (refused.kind, refused.effect) == ("unavailable", "unknown")

    _run(api, scene)


def test_a_refused_network_fails_each_call_at_once_until_it_is_back() -> None:
    api = SimBotApi(offline=[Offline(START + _at(5), 100, "refused")])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        await asyncio.sleep(5)
        failed = await _send(bot)
        assert isinstance(failed, Failure)
        # Refused before it left, so it did not go.
        assert (failed.kind, failed.effect) == ("unavailable", "none")
        assert clock.now() == START + _at(5)
        await asyncio.sleep(100)
        assert not isinstance(await _send(bot), Failure)

    _run(api, scene)


def test_a_silent_network_holds_a_new_call_for_its_connect_timeout() -> None:
    api = SimBotApi(offline=[Offline(START, 3600, "silent")])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        failed = await _send(bot)
        assert isinstance(failed, Failure)
        # No connection was made, so the send did not go.
        assert (failed.kind, failed.effect) == ("unavailable", "none")
        # The connect timeout is the read timeout's, at most 10 seconds.
        assert clock.now() == START + _at(10)

    _run(api, scene)


@pytest.mark.parametrize("how", ["refused", "silent"])
def test_a_poll_the_network_goes_down_under_waits_out_its_read_timeout(
    how: Literal["refused", "silent"],
) -> None:
    api = SimBotApi(offline=[Offline(START + _at(20), 3600, how)])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        failed = await _poll(bot)
        assert isinstance(failed, Failure)
        # Its connection was open, so it hears nothing more, from either.
        assert (failed.kind, failed.effect) == ("unavailable", "none")
        assert clock.now() == START + _at(POLL_READ_S)

    _run(api, scene)


def _sleep_at(at_s: float, seconds: float) -> Callable[[SimClock], None]:
    # Sleeps the Mac at `at_s` on the loop, as the simulation plays a sleep.
    def arm(clock: SimClock) -> None:
        asyncio.get_running_loop().call_later(at_s, clock.sleep_machine, seconds)

    return arm


def test_a_poll_the_mac_sleeps_under_times_out_on_the_time_awake() -> None:
    # Asleep from 20 seconds for an hour, under a poll held for 50. Telegram
    # gives your message at 100 seconds to that poll while the Mac sleeps,
    # which never hears it, so the poll fails once it has been awake for
    # its read timeout: 20 seconds before the sleep and 40 after.
    api = SimBotApi(asleep=[Asleep(START + _at(20), 3600)])
    api.message("Made-up message in the night.", START + _at(100))

    async def scene(bot: BotApi, clock: SimClock) -> None:
        _sleep_at(20, 3600)(clock)
        failed = await _poll(bot)
        assert isinstance(failed, Failure) and failed.kind == "unavailable"
        assert clock.now() == START + _at(3600 + POLL_READ_S)
        assert _texts(await _poll(bot)) == ["Made-up message in the night."]

    _run(api, scene)


def test_a_silent_network_s_connect_timeout_counts_the_time_awake() -> None:
    # The Mac sleeps 5 seconds into a new call's wait for its connection,
    # and the call waits 5 seconds more once awake.
    api = SimBotApi(
        offline=[Offline(START, 7200, "silent")],
        asleep=[Asleep(START + _at(5), 100)],
    )

    async def scene(bot: BotApi, clock: SimClock) -> None:
        _sleep_at(5, 100)(clock)
        failed = await _send(bot)
        assert isinstance(failed, Failure) and failed.kind == "unavailable"
        assert clock.now() == START + _at(110)

    _run(api, scene)


def test_a_poll_after_a_sleep_is_answered() -> None:
    # A sleep breaks only a poll open across it.
    api = SimBotApi(asleep=[Asleep(START + _at(20), 3600)])
    api.message("Made-up message in the night.", START + _at(100))

    async def scene(bot: BotApi, clock: SimClock) -> None:
        _sleep_at(20, 3600)(clock)
        await asyncio.sleep(30)
        assert _texts(await _poll(bot)) == ["Made-up message in the night."]
        assert clock.now() == START + _at(3600 + 30)

    _run(api, scene)


def test_refusals_answer_in_the_order_of_their_times() -> None:
    later = Refusal(START + _at(20), 500)
    api = SimBotApi(refusals=[later, Refusal(START + _at(10), 429, retry_after=3)])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        await asyncio.sleep(30)
        first, second = await _send(bot), await _send(bot)
        assert isinstance(first, Failure) and first.kind == "throttled"
        assert isinstance(second, Failure) and second.kind == "unavailable"

    _run(api, scene)


def test_an_update_no_poll_confirms_in_24_hours_is_dropped() -> None:
    api = SimBotApi()
    kept = api.message("Kept.", START + _at(10))
    dropped = api.message("Dropped.", START + _at(10))

    async def scene(bot: BotApi, clock: SimClock) -> None:
        # Given, but not confirmed: a poll's offset never passed it.
        assert _texts(await _poll(bot)) == ["Kept.", "Dropped."]
        await asyncio.sleep(KEPT_S + 15)
        assert _texts(await _poll(bot)) == []
        assert api.dropped == {kept.update_id, dropped.update_id}
        later = api.message("Later.", clock.now())
        assert _texts(await _poll(bot)) == ["Later."]
        assert later.update_id not in api.dropped

    _run(api, scene)


def test_an_update_is_kept_24_hours_to_the_second() -> None:
    api = SimBotApi()
    sent = api.message("Kept a day.", START)

    async def scene(bot: BotApi, clock: SimClock) -> None:
        await asyncio.sleep(KEPT_S - 1)
        assert _texts(await _poll(bot)) == ["Kept a day."]
        await asyncio.sleep(1)
        assert _texts(await _poll(bot)) == []
        assert api.dropped == {sent.update_id}

    _run(api, scene)


def test_an_update_confirmed_is_never_dropped() -> None:
    api = SimBotApi()
    sent = api.message("Confirmed.", START)

    async def scene(bot: BotApi, clock: SimClock) -> None:
        assert _texts(await _poll(bot)) == ["Confirmed."]
        confirm: dict[str, JsonValue] = {"timeout": 0, "offset": sent.update_id + 1}
        assert _texts(await bot.call("getUpdates", confirm, POLL_READ_S, "none")) == []
        await asyncio.sleep(KEPT_S + 10)
        await _poll(bot)
        assert api.dropped == set()

    _run(api, scene)


def test_a_dropped_update_sent_twice_is_not_given_again() -> None:
    api = SimBotApi()
    sent = api.message("Twice.", START, twice=True)
    after = api.message("After.", START + _at(KEPT_S + 10))

    async def scene(bot: BotApi, clock: SimClock) -> None:
        await asyncio.sleep(KEPT_S + 10)
        assert _texts(await _poll(bot)) == ["After."]
        assert api.dropped == {sent.update_id}
        # Every poll after, from the one that confirms, gives no copy.
        confirm: dict[str, JsonValue] = {"timeout": 0, "offset": after.update_id + 1}
        assert _texts(await bot.call("getUpdates", confirm, POLL_READ_S, "none")) == []
        await asyncio.sleep(3600)
        assert _texts(await _poll(bot)) == []

    _run(api, scene)


def test_a_poll_fails_even_when_the_network_is_back_before_it_would_end() -> None:
    # Down from 20 to 30 seconds, under a poll held for 50: its connection
    # broke at 20, so no answer ever comes on it.
    api = SimBotApi(offline=[Offline(START + _at(20), 10, "silent")])

    async def scene(bot: BotApi, clock: SimClock) -> None:
        failed = await _poll(bot)
        assert isinstance(failed, Failure) and failed.kind == "unavailable"
        assert clock.now() == START + _at(POLL_READ_S)

    _run(api, scene)
