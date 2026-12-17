"""The Telegram channel on a fake Bot API: what it reads, confirms, sends, waits for."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from lamplighter.adapters.telegram import BotInfo, TelegramChannel
from lamplighter.adapters.telegram import channel as channel_module
from lamplighter.adapters.telegram.channel import TAKEN_NOTICE
from lamplighter.adapters.telegram.text import FILE_LINE
from lamplighter.adapters.telegram.updates import ONLY_TEXT
from lamplighter.ports import (
    ApprovalAsk,
    Capabilities,
    DeliveryReceipt,
    Failure,
    Inbound,
    Outbound,
    Stamp,
    utc_text,
)
from tests.fake_bot_api import (
    BOT_NAME,
    OWNER_ID,
    STRANGER_ID,
    TOKEN,
    Drained,
    FakeBotApi,
    MadeUpToken,
)
from tests.fake_clock import START, FakeClock

ZONE = ZoneInfo("Pacific/Chatham")
APPROVAL = "0123456789abcdef"
NO_PREVIEW = {"is_disabled": True}

type Scenario[T] = Callable[[TelegramChannel, FakeBotApi], Awaitable[T]]
type Plan = Callable[[FakeBotApi], None]


def run[T](
    scenario: Scenario[T], plan: Callable[[FakeBotApi], None] = lambda _: None
) -> T:
    async def whole() -> T:
        api = FakeBotApi(FakeClock())
        plan(api)
        channel = TelegramChannel(
            MadeUpToken(), OWNER_ID, lambda: ZONE, api.clock, api.transport
        )
        try:
            # A channel broken so that it never moves on fails here, not hangs.
            async with asyncio.timeout(10):
                return await scenario(channel, api)
        finally:
            await channel.close()

    return asyncio.run(whole())


async def take(channel: TelegramChannel, count: int, ack: bool = True) -> list[Inbound]:
    got: list[Inbound] = []
    async with aclosing(channel.receive()) as arriving:
        async for inbound in arriving:
            got.append(inbound)
            if ack:
                await channel.ack(inbound.native_id)
            if len(got) == count:
                break
    return got


async def until_drained(channel: TelegramChannel) -> list[Inbound]:
    got: list[Inbound] = []
    with pytest.raises(Drained):
        async for inbound in channel.receive():
            got.append(inbound)
            await channel.ack(inbound.native_id)
    return got


def poll_offsets(api: FakeBotApi) -> list[int | None]:
    return [call.body.get("offset") for call in api.calls_of("getUpdates")]


def poll_gaps(api: FakeBotApi) -> list[float]:
    times = [call.at for call in api.calls_of("getUpdates")]
    return [later - earlier for earlier, later in zip(times, times[1:], strict=False)]


def reply(text: str, **more: Any) -> Outbound:
    return Outbound(
        out_id="out-1", session_id="sess-a", kind="reply", text=text, **more
    )


# The start: the token and the webhook.


def test_the_check_reads_the_bot_and_removes_any_webhook() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        return await channel.check()

    found = run(scenario)
    assert found == BotInfo(user_name=BOT_NAME)


def test_the_check_asks_for_the_bot_then_keeps_waiting_updates() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[Any]:
        await channel.check()
        return [(call.method, call.body) for call in api.calls]

    assert run(scenario) == [
        ("getMe", {}),
        ("deleteWebhook", {"drop_pending_updates": False}),
    ]


def test_a_refused_token_stops_the_check_before_the_webhook() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        return await channel.check(), [call.method for call in api.calls]

    found, methods = run(scenario, lambda api: api.refuse("getMe", 401))
    assert isinstance(found, Failure) and found.kind == "fatal"
    assert methods == ["getMe"]


def test_a_webhook_that_cannot_be_removed_fails_the_check() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        return await channel.check()

    found = run(scenario, lambda api: api.refuse("deleteWebhook", 400))
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_a_bot_with_no_user_name_is_an_answer_not_as_documented() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        return await channel.check()

    answer = json.dumps({"ok": True, "result": {"id": 1, "is_bot": True}})
    found = run(scenario, lambda api: api.answer_raw("getMe", 200, answer))
    assert isinstance(found, Failure) and found.kind == "unavailable"


def test_telegram_has_buttons_and_edits_and_leaves_the_mac() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Capabilities:
        return channel.capabilities

    assert run(scenario) == Capabilities(buttons=True, edits=True, leaves_mac=True)


# What arrives, and the place in Telegram's queue.


def test_a_poll_waits_long_for_messages_and_presses_only() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> dict[str, Any]:
        await until_drained(channel)
        return api.calls_of("getUpdates")[0].body

    assert run(scenario) == {
        "timeout": 50,
        "allowed_updates": ["message", "callback_query"],
    }


def test_messages_arrive_in_order_and_each_ack_moves_the_place_past_it() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        first = api.message("One.")
        second = api.message("Two.")
        got = await until_drained(channel)
        return got, first, second, poll_offsets(api)

    got, first, second, offsets = run(scenario)
    assert [inbound.text for inbound in got] == ["One.", "Two."]
    assert offsets == [None, second["update_id"] + 1]
    assert first["update_id"] + 1 == second["update_id"]


def test_a_message_not_saved_is_given_again_from_the_same_place() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.message("One.")
        api.message("Two.")
        got = await take(channel, 2, ack=False)
        return got, poll_offsets(api)

    got, offsets = run(scenario)
    assert [inbound.text for inbound in got] == ["One.", "One."]
    assert got[0].native_id == got[1].native_id
    assert offsets == [None, None]


def test_an_ack_of_another_message_moves_nothing() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.message("One.")
        async with aclosing(channel.receive()) as arriving:
            async for inbound in arriving:
                await channel.ack(f"m:{OWNER_ID}:1")
                await channel.ack(inbound.native_id.replace("m:", "c:"))
                break
        return await take(channel, 1)

    (again,) = run(scenario)
    assert again.text == "One."


def test_a_message_from_a_stranger_is_counted_and_moved_past_once_dropped() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.message("Hello?", sender=STRANGER_ID)
        api.message("Mine.")
        got = await until_drained(channel)
        return got, channel.from_others

    got, from_others = run(scenario)
    assert [inbound.sender.verified for inbound in got] == [False, True]
    assert got[0].text == "" and got[1].text == "Mine."
    assert from_others == 1


def test_a_message_with_no_text_is_answered_and_moved_past_with_no_ack() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        sticker = api.message(None, sticker={"file_id": "made-up"})
        got = await until_drained(channel)
        return got, sticker, api.calls_of("sendMessage"), poll_offsets(api)

    got, sticker, told, offsets = run(scenario)
    assert got == []
    assert [call.body["text"] for call in told] == [ONLY_TEXT]
    assert told[0].body["chat_id"] == OWNER_ID
    assert offsets == [None, sticker["update_id"] + 1]


def test_a_press_of_something_else_is_answered_with_no_text() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        press = api.press("made-up-data")
        api.message("Mine.")
        await until_drained(channel)
        return press, [call.body for call in api.calls_of("answerCallbackQuery")]

    press, answers = run(scenario)
    assert answers == [{"callback_query_id": press["callback_query"]["id"]}]


def test_a_saved_press_is_answered_and_its_buttons_removed() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        press = api.press(f"y:{APPROVAL}", on_message=31)
        got = await until_drained(channel)
        later = [(call.method, call.body) for call in api.calls[1:-1]]
        return got, press, later

    got, press, later = run(scenario)
    assert [inbound.kind for inbound in got] == ["approval_answer"]
    assert later == [
        (
            "answerCallbackQuery",
            {"callback_query_id": press["callback_query"]["id"], "text": "Saved."},
        ),
        (
            "editMessageReplyMarkup",
            {
                "chat_id": OWNER_ID,
                "message_id": 31,
                "reply_markup": {"inline_keyboard": []},
            },
        ),
    ]


def test_a_press_not_saved_is_not_answered() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.press(f"n:{APPROVAL}")
        await take(channel, 1, ack=False)
        return api.calls_of("answerCallbackQuery"), api.calls_of(
            "editMessageReplyMarkup"
        )

    assert run(scenario) == ([], [])


def test_an_answer_or_edit_that_fails_still_moves_the_place(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def plan(api: FakeBotApi) -> None:
        api.refuse("answerCallbackQuery", 400)
        api.break_with("editMessageReplyMarkup", httpx.ConnectError("made-up"))

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        press = api.press(f"y:{APPROVAL}")
        await until_drained(channel)
        return press, poll_offsets(api)

    press, offsets = run(scenario, plan)
    assert offsets == [None, press["update_id"] + 1]
    assert "answerCallbackQuery failed" in caplog.text
    assert "editMessageReplyMarkup failed" in caplog.text


# Waits after a failed poll.


def test_a_poll_that_hangs_on_the_clock_that_counts_sleep_is_made_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(channel_module, "WATCH_STEP_S", 0.01)

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.message("After the wake.")
        async with asyncio.timeout(5):
            got = await take(channel, 1)
        return got, poll_gaps(api)

    got, gaps = run(scenario, lambda api: api.hang("getUpdates", 70.0))
    assert [inbound.text for inbound in got] == ["After the wake."]
    assert gaps == [71.0]


def test_failed_polls_wait_twice_as_long_each_time_up_to_five_minutes() -> None:
    def plan(api: FakeBotApi) -> None:
        for _ in range(11):
            api.break_with("getUpdates", httpx.ConnectError("made-up"))

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.message("One.")
        await take(channel, 1)
        api.break_with("getUpdates", httpx.ReadTimeout("made-up"))
        api.message("Two.")
        await take(channel, 1)
        return poll_gaps(api), api.clock.slept

    gaps, slept = run(scenario, plan)
    assert gaps == [1, 2, 4, 8, 16, 32, 64, 128, 256, 300, 300, 0, 1]
    # In short steps, so a sleep of the Mac delays the end by one step at most.
    assert max(slept) == 15


def test_a_good_poll_after_failed_ones_is_logged_once_with_how_long_it_was_held(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    def plan(api: FakeBotApi) -> None:
        for _ in range(3):
            api.break_with("getUpdates", httpx.ConnectError("made-up"))

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> None:
        # The first poll that works finds nothing, and is held its whole
        # timeout. The message comes in time for the next.
        api.ends_when_empty = False
        polls: list[None] = []

        def after_poll() -> None:
            polls.append(None)
            if len(polls) == 2:
                api.message("One.")

        api.after_poll = after_poll
        await take(channel, 1)

    run(scenario, plan)
    again = [r.getMessage() for r in caplog.records if "works again" in r.getMessage()]
    assert again == [
        "Polling Telegram works again. Failed polls before it: 3."
        " Telegram held the poll that worked for 50.0 s."
    ]


def test_a_429_on_a_poll_waits_as_long_as_telegram_asked() -> None:
    def plan(api: FakeBotApi) -> None:
        api.refuse("getUpdates", 429, parameters={"retry_after": 7})
        api.break_with("getUpdates", httpx.ConnectError("made-up"))

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[float]:
        api.message("One.")
        await take(channel, 1)
        return poll_gaps(api)

    assert run(scenario, plan) == [7, 1]


@pytest.mark.parametrize(
    "answer",
    [
        {"ok": True, "result": {"not": "a list"}},
        {"ok": True, "result": [{"message": {"message_id": 1}}]},
    ],
)
def test_a_poll_answer_not_as_documented_is_waited_out(answer: dict[str, Any]) -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.message("One.")
        return await take(channel, 1), poll_gaps(api)

    got, gaps = run(
        scenario, lambda api: api.answer_raw("getUpdates", 200, json.dumps(answer))
    )
    assert [inbound.text for inbound in got] == ["One."]
    assert gaps == [1]


def test_ten_minutes_of_another_reader_tells_you_once_and_says_since_when() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        await until_drained(channel)
        return api.sent_texts(), channel.taken_since, poll_gaps(api)

    told, since, gaps = run(
        scenario, lambda api: api.refuse("getUpdates", 409, times=90)
    )
    assert told == [TAKEN_NOTICE]
    # The notice is paced as any send, so it starts no wait of its own.
    assert set(gaps) == {10}
    assert since == utc_text(START + timedelta(seconds=600))


def test_another_reader_for_less_than_ten_minutes_says_nothing() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        await until_drained(channel)
        return api.sent_texts(), channel.taken_since

    assert run(scenario, lambda api: api.refuse("getUpdates", 409, times=60)) == (
        [],
        None,
    )


def test_a_good_poll_ends_the_taken_state_and_starts_its_count_again() -> None:
    def plan(api: FakeBotApi) -> None:
        api.refuse("getUpdates", 409, times=61)

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        api.message("One.")
        await take(channel, 1)
        after_first = channel.taken_since
        api.refuse("getUpdates", 409, times=60)
        await until_drained(channel)
        return after_first, channel.taken_since, api.sent_texts()

    after_first, since, told = run(scenario, plan)
    assert after_first is None and since is None
    assert told == [TAKEN_NOTICE]


# What is sent.


def test_a_reply_is_one_plain_message_to_you_with_no_preview() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        receipt = await channel.send(reply("The kettle is on."))
        return receipt, api.calls_of("sendMessage")

    receipt, (sent,) = run(scenario)
    assert sent.body == {
        "chat_id": OWNER_ID,
        "text": "The kettle is on.",
        "link_preview_options": NO_PREVIEW,
    }
    assert isinstance(receipt, DeliveryReceipt)
    assert receipt.at == utc_text(START) and receipt.channel == "telegram"
    (native_id,) = receipt.native_ids
    assert native_id.startswith(f"m:{OWNER_ID}:")


def test_a_reply_ends_with_its_stamp_and_a_repeat_says_so_first() -> None:
    stamp = Stamp(
        sent_at="2026-11-26T07:30:00.000Z",
        seen_at="2026-11-26T07:31:00.000Z",
        job_id=None,
        catch_up=False,
    )

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[str]:
        await channel.send(
            reply("The kettle is on.", stamp=stamp, maybe_duplicate=True)
        )
        return api.sent_texts()

    assert run(scenario) == [
        "(This may be a repeat.)\nThe kettle is on.\n\n(seen 21:16)"
    ]


def test_each_message_shows_its_times_in_your_zone_as_it_is_then() -> None:
    stamp = Stamp(
        sent_at="2026-11-26T07:30:00.000Z",
        seen_at="2026-11-26T07:31:00.000Z",
        job_id=None,
        catch_up=False,
    )
    zones = [ZONE]

    async def whole() -> list[str]:
        api = FakeBotApi(FakeClock())
        channel = TelegramChannel(
            MadeUpToken(), OWNER_ID, lambda: zones[0], api.clock, api.transport
        )
        try:
            await channel.send(reply("First.", stamp=stamp))
            # You change your zone while the channel runs.
            zones[0] = ZoneInfo("Europe/Lisbon")
            await channel.send(reply("Second.", stamp=stamp))
            return api.sent_texts()
        finally:
            await channel.close()

    assert asyncio.run(whole()) == [
        "First.\n\n(seen 21:16)",
        "Second.\n\n(seen 07:31)",
    ]


def test_a_long_reply_is_a_first_part_and_then_the_whole_text_in_a_file() -> None:
    text = "a" * 3000 + "\n\n" + "b😀" * 2000

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        receipt = await channel.send(reply(text))
        return receipt, api.calls[0], api.calls[1]

    receipt, first, filed = run(scenario)
    assert first.method == "sendMessage"
    assert (
        first.body["text"] == "a" * 3000 + "\n\n(The whole reply is in the file below.)"
    )
    assert filed.method == "sendDocument"
    assert b'filename="reply.txt"' in filed.content
    assert text.encode() in filed.content
    assert filed.at - first.at >= 1.0
    assert isinstance(receipt, DeliveryReceipt)
    assert len(set(receipt.native_ids)) == 2


def test_a_long_text_told_is_a_first_part_and_then_the_whole_text_in_a_file() -> None:
    text = "a" * 3000 + "\n\n" + "b" * 2000

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        await channel.tell(text)
        return api.calls[0], api.calls[1]

    first, filed = run(scenario)
    assert first.method == "sendMessage"
    assert first.body["text"] == "a" * 3000 + f"\n\n{FILE_LINE}"
    assert filed.method == "sendDocument"
    assert text.encode() in filed.content


FILE_FAILURES: list[tuple[Plan, str]] = [
    (lambda api: api.refuse("sendDocument", 400), "invalid_input"),
    (
        lambda api: api.break_with("sendDocument", httpx.ConnectError("x")),
        "unavailable",
    ),
]


@pytest.mark.parametrize(("plan", "kind"), FILE_FAILURES)
def test_a_file_that_fails_after_its_first_part_says_the_reply_may_have_gone(
    plan: Plan, kind: str
) -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        return await channel.send(reply("a" * 5000))

    found = run(scenario, plan)
    assert isinstance(found, Failure)
    assert (found.kind, found.effect) == (kind, "unknown")


SEND_FAILURES: list[tuple[Plan, str, str]] = [
    (
        lambda api: api.break_with("sendMessage", httpx.ConnectError("x")),
        "unavailable",
        "none",
    ),
    (
        lambda api: api.break_with("sendMessage", httpx.ReadTimeout("x")),
        "unavailable",
        "unknown",
    ),
    (
        lambda api: api.answer_raw("sendMessage", 502, "made-up"),
        "unavailable",
        "unknown",
    ),
    (lambda api: api.refuse("sendMessage", 400), "invalid_input", "none"),
    (lambda api: api.refuse("sendMessage", 403), "denied", "none"),
    (lambda api: api.refuse("sendMessage", 401), "fatal", "none"),
    (
        lambda api: api.refuse("sendMessage", 429, parameters={"retry_after": 3}),
        "throttled",
        "none",
    ),
]


@pytest.mark.parametrize(("plan", "kind", "effect"), SEND_FAILURES)
def test_a_failed_send_says_whether_it_may_have_been_shown(
    plan: Plan, kind: str, effect: str
) -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        return await channel.send(reply("The kettle is on."))

    found = run(scenario, plan)
    assert isinstance(found, Failure)
    assert (found.kind, found.effect) == (kind, effect)


def test_a_question_is_sent_with_its_buttons_and_its_argument_entity() -> None:
    ask = ApprovalAsk(
        approval_id=APPROVAL,
        summary="Fetch a page?\nurl: https://example.com/made-up",
        code_reason=None,
        expires_at="2026-11-26T08:35:12.000Z",
    )
    out = Outbound(
        out_id="out-2",
        session_id="sess-a",
        kind="approval_request",
        text="Fetch a page?",
        approval=ask,
    )

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> dict[str, Any]:
        await channel.send(out)
        return api.calls_of("sendMessage")[0].body

    body = run(scenario)
    assert body["chat_id"] == OWNER_ID and "parse_mode" not in body
    assert body["text"].startswith("Fetch a page?\nurl: https://example.com/made-up\n")
    assert body["text"].endswith("It closes at 22:20.")
    assert body["entities"] == [{"type": "pre", "offset": 14, "length": 32}]
    assert (
        body["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        == f"y:{APPROVAL}"
    )


def test_sends_to_your_chat_are_at_least_a_second_apart() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[float]:
        for text in ["One.", "Two.", "Three."]:
            await channel.send(reply(text))
        api.clock.seconds += 5
        await channel.send(reply("Four."))
        return [call.at for call in api.calls_of("sendMessage")]

    assert run(scenario) == [0, 1, 2, 7]


def test_a_line_told_straight_goes_to_your_chat() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[Any]:
        await channel.tell("Made-up line.")
        return [call.body for call in api.calls]

    assert run(scenario) == [
        {
            "chat_id": OWNER_ID,
            "text": "Made-up line.",
            "link_preview_options": NO_PREVIEW,
        }
    ]


def test_lines_told_straight_are_paced_as_any_send() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[float]:
        await channel.tell("One.")
        await channel.tell("Two.")
        await channel.send(reply("Three."))
        return [call.at for call in api.calls]

    assert run(scenario) == [0, 1, 2]


def test_a_line_told_and_taken_says_so_and_a_refused_one_gives_why() -> None:
    async def scenario(
        channel: TelegramChannel, api: FakeBotApi
    ) -> tuple[Failure | None, Failure | None, list[float]]:
        taken = await channel.tell_taken("One.")
        api.refuse("sendMessage", 400)
        refused = await channel.tell_taken("Two.")
        return taken, refused, [call.at for call in api.calls_of("sendMessage")]

    taken, refused, at = run(scenario)
    assert taken is None
    assert isinstance(refused, Failure)
    # Paced as any send.
    assert at == [0, 1]


def test_a_line_cut_off_on_its_way_may_have_been_taken() -> None:
    def plan(api: FakeBotApi) -> None:
        api.break_with("sendMessage", httpx.ReadTimeout("made-up"))

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Failure | None:
        del api
        return await channel.tell_taken("One.")

    cut = run(scenario, plan)
    assert isinstance(cut, Failure)
    assert cut.effect == "unknown"


class SharedClock(FakeClock):
    """A fake clock whose sleepers share time: each ends at its own time, not later.

    Each sleep gives the other tasks a turn first, as a real wait does.
    """

    async def sleep(self, seconds: float) -> None:
        until = self.seconds + seconds
        await asyncio.sleep(0)
        if self.seconds < until:
            await super().sleep(until - self.seconds)


def test_sends_made_at_once_from_two_tasks_still_go_a_second_apart() -> None:
    async def scenario() -> list[float]:
        api = FakeBotApi(SharedClock())
        channel = TelegramChannel(
            MadeUpToken(), OWNER_ID, lambda: ZONE, api.clock, api.transport
        )
        try:
            await channel.tell("One.")
            await asyncio.gather(channel.tell("Two."), channel.send(reply("Three.")))
        finally:
            await channel.close()
        return [call.at for call in api.calls]

    assert asyncio.run(scenario()) == [0, 1, 2]


# Progress.


def test_progress_is_one_message_per_run_edited_as_it_works() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[Any]:
        await channel.show_progress("run-1", "Reading.")
        await channel.show_progress("run-1", "Writing.")
        await channel.show_progress("run-2", "Reading.")
        return [(call.method, call.body.get("text")) for call in api.calls]

    assert run(scenario) == [
        ("sendMessage", "Reading."),
        ("editMessageText", "Writing."),
        ("sendMessage", "Reading."),
    ]


def test_progress_that_has_not_changed_is_not_sent_again() -> None:
    # Telegram refuses an edit that changes nothing, so it would only warn.
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> list[Any]:
        for text in ("Reading.", "Reading.", "Writing.", "Writing.", "Writing."):
            await channel.show_progress("run-1", text)
        return [(call.method, call.body.get("text")) for call in api.calls]

    def plan(api: FakeBotApi) -> None:
        api.refuse("editMessageText", 429)

    # The refused edit is tried again, since the message still shows the old line.
    assert run(scenario, plan) == [
        ("sendMessage", "Reading."),
        ("editMessageText", "Writing."),
        ("editMessageText", "Writing."),
    ]


def test_progress_edits_the_message_it_sent() -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        receipt = await channel.send(reply("Before."))
        await channel.show_progress("run-1", "Reading.")
        await channel.show_progress("run-1", "Writing.")
        return receipt, api.calls_of("editMessageText")[0].body

    receipt, edit = run(scenario)
    assert isinstance(receipt, DeliveryReceipt)
    sent_id = int(receipt.native_ids[0].rsplit(":", 1)[1])
    assert edit == {
        "chat_id": OWNER_ID,
        "message_id": sent_id + 1,
        "text": "Writing.",
        "link_preview_options": NO_PREVIEW,
    }


def test_progress_that_fails_is_logged_and_never_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> int:
        await channel.show_progress("run-1", "Reading.")
        await channel.show_progress("run-1", "Writing.")
        return len(api.calls_of("sendMessage"))

    def plan(api: FakeBotApi) -> None:
        api.refuse("sendMessage", 400)

    assert run(scenario, plan) == 2
    assert "progress line was not shown" in caplog.text


def test_progress_that_hangs_returns_within_its_limit(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(channel_module, "PROGRESS_LIMIT_S", 0.05)

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> None:
        async with asyncio.timeout(5):
            await channel.show_progress("run-1", "Reading.")

    run(scenario, lambda api: api.hang("sendMessage", 0.0))
    assert "took too long" in caplog.text


# The token.


def test_the_token_is_in_no_log_line_no_failure_and_no_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    errors = [httpx.ConnectError(TOKEN), httpx.ReadTimeout(TOKEN)]

    def plan(api: FakeBotApi) -> None:
        for status in [400, 401, 403, 404, 409, 500]:
            api.refuse("getUpdates", status, f"Made-up words {status}")
        for error in errors:
            api.break_with("getUpdates", error)
        api.refuse("getUpdates", 429, parameters={"retry_after": 1})
        api.answer_raw("getUpdates", 200, "not json")

    async def scenario(channel: TelegramChannel, api: FakeBotApi) -> Any:
        token = MadeUpToken()
        planted = TelegramChannel(
            token, OWNER_ID, lambda: ZONE, api.clock, api.transport
        )
        api.message("Hello.")
        api.press(f"y:{APPROVAL}")
        got = await until_drained(planted)
        failures: list[Any] = []
        for status in [400, 401, 403, 429, 500]:
            api.refuse("sendMessage", status)
            failures.append(await planted.send(reply("The kettle is on.")))
        for error in errors:
            api.break_with("sendMessage", error)
            failures.append(await planted.send(reply("The kettle is on.")))
        await planted.show_progress("run-1", "Reading.")
        await planted.close()
        return got, failures, token.reveals, len(api.calls)

    got, failures, reveals, calls = run(scenario, plan)
    assert len(got) == 2 and all(isinstance(found, Failure) for found in failures)
    assert reveals == calls
    secret_part = TOKEN.split(":", 1)[1]
    for text in [caplog.text, repr(failures), repr(got)]:
        assert TOKEN not in text and secret_part not in text
    assert "Polling Telegram failed" in caplog.text
