"""One call to the Bot API: its result, or the Failure for each way it goes wrong."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from lamplighter.adapters.telegram.api import BotApi, Upload
from lamplighter.ports import Failure, FailureEffect
from tests.fake_bot_api import TOKEN, FakeBotApi, MadeUpToken
from tests.fake_clock import FakeClock

type Plan = Callable[[FakeBotApi], None]


def call(
    plan: Plan,
    method: str = "sendMessage",
    if_cut_off: FailureEffect = "unknown",
    token: str = TOKEN,
) -> tuple[Any, FakeBotApi]:
    async def scenario() -> tuple[Any, FakeBotApi]:
        api = FakeBotApi(FakeClock())
        plan(api)
        async with httpx.AsyncClient(transport=api.transport) as http:
            bot = BotApi(MadeUpToken(token), http)
            found = await bot.call(method, {"chat_id": 1, "text": "Hi."}, 5, if_cut_off)
        return found, api

    return asyncio.run(scenario())


def failure_of(plan: Plan, method: str = "sendMessage", **more: Any) -> Failure:
    found, _ = call(plan, method, **more)
    assert isinstance(found, Failure)
    assert found.source == "Channel/telegram"
    return found


def test_a_call_gives_its_result_from_the_url_of_its_method() -> None:
    found, api = call(nothing_planned, "getMe")
    assert found == {"id": 1, "is_bot": True, "username": "made_up_lamp_bot"}
    (made,) = api.calls
    assert made.method == "getMe"
    assert made.body == {"chat_id": 1, "text": "Hi."}
    assert made.content_type == "application/json"


@pytest.mark.parametrize(
    ("parameters", "headers", "wait_ms"),
    [
        ({"retry_after": 7}, {}, 7000),
        ({"retry_after": 7}, {"Retry-After": "3"}, 7000),
        (None, {"Retry-After": "3"}, 3000),
        ({"retry_after": "7"}, {"Retry-After": b"\xb2"}, 1000),
        (None, {"Retry-After": "1.5"}, 1000),
        (None, {}, 1000),
        ({"retry_after": 0}, {}, 1000),
    ],
)
def test_a_429_asks_for_a_wait(
    parameters: dict[str, Any] | None, headers: dict[str, str | bytes], wait_ms: int
) -> None:
    found = failure_of(
        lambda api: api.refuse(
            "sendMessage", 429, parameters=parameters, headers=headers
        )
    )
    assert found.kind == "throttled" and found.effect == "none"
    assert found.retry_after_ms == wait_ms


@pytest.mark.parametrize(
    ("status", "kind", "message"),
    [
        (400, "invalid_input", "Telegram refused the request as wrong."),
        (401, "fatal", "The Telegram token was refused."),
        (404, "fatal", "The Telegram token was refused."),
        (403, "denied", "Telegram refused to deliver: the bot may be blocked."),
        (409, "conflict", "Another program is reading this bot's messages."),
        (418, "invalid_input", "Telegram refused the request as wrong."),
    ],
)
def test_each_refusal_has_its_own_kind_and_words(
    status: int, kind: str, message: str
) -> None:
    found = failure_of(lambda api: api.refuse("sendMessage", status, "Made-up words"))
    assert (found.kind, found.effect, found.message) == (kind, "none", message)
    assert found.retry_after_ms is None
    assert found.detail == {"status": status, "description": "Made-up words"}


def test_the_code_in_the_answer_wins_over_the_http_status() -> None:
    answer = '{"ok": false, "error_code": 403, "description": "Made-up words"}'
    found = failure_of(lambda api: api.answer_raw("sendMessage", 400, answer))
    assert found.kind == "denied" and found.detail["status"] == 403


def test_an_answer_of_ok_false_with_status_200_is_a_refusal() -> None:
    answer = '{"ok": false, "error_code": 400, "description": "Made-up words"}'
    found = failure_of(lambda api: api.answer_raw("sendMessage", 200, answer))
    assert found.kind == "invalid_input"


def test_telegrams_words_are_kept_short_in_the_detail() -> None:
    found = failure_of(lambda api: api.refuse("sendMessage", 400, "w" * 5000))
    assert found.detail["description"] == "w" * 200


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("made-up words"),
        httpx.ConnectTimeout("made-up words"),
        httpx.PoolTimeout("made-up words"),
    ],
)
@pytest.mark.parametrize("if_cut_off", ["unknown", "none"])
def test_a_connection_that_was_never_made_says_nothing_was_sent(
    error: Exception, if_cut_off: FailureEffect
) -> None:
    found = failure_of(
        lambda api: api.break_with("sendMessage", error), if_cut_off=if_cut_off
    )
    assert (found.kind, found.effect) == ("unavailable", "none")
    assert found.message == "Telegram could not be reached."


@pytest.mark.parametrize(
    "error",
    [
        httpx.ReadTimeout("made-up words"),
        httpx.WriteTimeout("made-up words"),
        httpx.RemoteProtocolError("made-up words"),
        httpx.ReadError("made-up words"),
    ],
)
@pytest.mark.parametrize("if_cut_off", ["unknown", "none"])
def test_a_connection_lost_part_way_takes_the_effect_given(
    error: Exception, if_cut_off: FailureEffect
) -> None:
    found = failure_of(
        lambda api: api.break_with("sendMessage", error), if_cut_off=if_cut_off
    )
    assert (found.kind, found.effect) == ("unavailable", if_cut_off)
    assert found.message == "The connection to Telegram was lost."


@pytest.mark.parametrize(
    ("status", "text"),
    [
        (500, '{"ok": false, "error_code": 500, "description": "Made-up"}'),
        (502, "<html>made-up gateway page</html>"),
        (200, "<html>made-up page</html>"),
        (200, "[1, 2]"),
        (200, ""),
        (400, "not json"),
    ],
)
@pytest.mark.parametrize("if_cut_off", ["unknown", "none"])
def test_a_5xx_or_an_answer_that_is_not_as_documented_takes_the_effect_given(
    status: int, text: str, if_cut_off: FailureEffect
) -> None:
    found = failure_of(
        lambda api: api.answer_raw("sendMessage", status, text), if_cut_off=if_cut_off
    )
    assert (found.kind, found.effect) == ("unavailable", if_cut_off)
    assert found.message == "Telegram did not answer as it should."


@pytest.mark.parametrize("if_cut_off", ["unknown", "none"])
def test_an_answer_not_in_the_encoding_it_names_takes_the_effect_given(
    if_cut_off: FailureEffect,
) -> None:
    found = failure_of(
        lambda api: api.answer_raw(
            "sendMessage", 200, "made-up, not gzip", {"Content-Encoding": "gzip"}
        ),
        if_cut_off=if_cut_off,
    )
    assert (found.kind, found.effect) == ("unavailable", if_cut_off)
    assert found.message == "Telegram did not answer as it should."


@pytest.mark.parametrize(
    "token",
    [
        "",
        "4242:" + "a" * 29,
        "4242:" + "a" * 30 + "/getMe",
        "4242:" + "a" * 30 + "?x=1",
        "4242:" + "a" * 30 + " ",
        "x4242:" + "a" * 30,
        ":" + "a" * 30,
        "4242" + "a" * 30,
    ],
)
def test_a_token_of_the_wrong_form_is_refused_with_no_call(token: str) -> None:
    found, api = call(nothing_planned, token=token)
    assert isinstance(found, Failure)
    assert (found.kind, found.message) == ("fatal", "The Telegram token was refused.")
    assert api.calls == []


def test_a_file_is_sent_as_a_form_with_the_body_as_its_fields() -> None:
    async def scenario() -> FakeBotApi:
        api = FakeBotApi(FakeClock())
        async with httpx.AsyncClient(transport=api.transport) as http:
            bot = BotApi(MadeUpToken(), http)
            upload = Upload("document", "reply.txt", "Made-up text é😀".encode())
            await bot.call("sendDocument", {"chat_id": 42}, 5, "unknown", upload)
        return api

    (made,) = asyncio.run(scenario()).calls
    assert made.content_type.startswith("multipart/form-data")
    assert b'name="chat_id"\r\n\r\n42\r\n' in made.content
    assert b'name="document"; filename="reply.txt"' in made.content
    assert "Made-up text é😀".encode() in made.content


def nothing_planned(api: FakeBotApi) -> None:
    pass


EVERY_FAILURE: list[Plan] = [
    lambda api: api.refuse("sendMessage", 400),
    lambda api: api.refuse("sendMessage", 401),
    lambda api: api.refuse("sendMessage", 403),
    lambda api: api.refuse("sendMessage", 409),
    lambda api: api.refuse("sendMessage", 429, parameters={"retry_after": 2}),
    lambda api: api.answer_raw("sendMessage", 502, "made-up"),
    lambda api: api.break_with("sendMessage", httpx.ConnectError(f"/bot{TOKEN}/")),
    lambda api: api.break_with("sendMessage", httpx.ReadTimeout(f"/bot{TOKEN}/")),
]


def test_the_token_is_in_no_failure_and_no_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    failures: list[Any] = []
    for plan in [*EVERY_FAILURE, nothing_planned]:
        found, _ = call(plan)
        failures.append(found)
    secret_part = TOKEN.split(":", 1)[1]
    assert len(caplog.records) > 0
    for text in [repr(failures), caplog.text]:
        assert TOKEN not in text
        assert secret_part not in text


def test_the_token_is_revealed_once_for_each_call_and_never_before() -> None:
    async def scenario() -> tuple[int, int]:
        api = FakeBotApi(FakeClock())
        token = MadeUpToken()
        async with httpx.AsyncClient(transport=api.transport) as http:
            bot = BotApi(token, http)
            before = token.reveals
            for _ in range(3):
                await bot.call("getMe", {}, 5, "none")
        return before, token.reveals

    assert asyncio.run(scenario()) == (0, 3)


def test_a_request_to_another_host_is_still_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    async def scenario(send: Callable[[httpx.AsyncClient], Awaitable[Any]]) -> None:
        api = FakeBotApi(FakeClock())
        async with httpx.AsyncClient(transport=api.transport) as http:
            BotApi(MadeUpToken(), http)
            await send(http)

    asyncio.run(scenario(lambda http: http.get("https://example.com/made-up")))
    assert "example.com/made-up" in caplog.text
