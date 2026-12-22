"""Photos sent to the bot: fetched, prepared, joined when an album, and lost loudly."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.adapters.telegram.api import MOST_FILE_BYTES
from lamplighter.adapters.telegram.channel import MOST_IMAGE_TRIES
from lamplighter.adapters.telegram.images import (
    NOT_DOWNLOADED,
    NOT_OPENED,
    album_of,
    by_message,
)
from lamplighter.adapters.telegram.updates import FILE_TOO_LARGE, ONLY_TEXT_AND_IMAGES
from lamplighter.core.kept_image import keep_image
from lamplighter.ports import MOST_PREPARED_BYTES, Inbound
from tests.fake_bot_api import OWNER_ID, TOKEN, Drained, FakeBotApi, MadeUpToken
from tests.fake_clock import FakeClock
from tests.made_up_images import png


class Phone:
    """The channel on a fake Bot API, with the blob store its images are kept in."""

    def __init__(self) -> None:
        self.api = FakeBotApi(FakeClock())
        self.blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
        self.channel = TelegramChannel(
            MadeUpToken(),
            OWNER_ID,
            lambda: ZoneInfo("UTC"),
            self.api.clock,
            partial(keep_image, FakeImagePreparer(), self.blobs),
            self.api.transport,
        )

    async def drained(self) -> list[Inbound]:
        """Read and save each message until the bot has no more."""
        got: list[Inbound] = []
        with pytest.raises(Drained):
            async with aclosing(self.channel.receive()) as arriving:
                async for inbound in arriving:
                    got.append(inbound)
                    await self.channel.ack(inbound.native_id)
        return got


def on_a_phone[T](scenario: Callable[[Phone], Awaitable[T]]) -> T:
    async def whole() -> T:
        phone = Phone()
        try:
            async with asyncio.timeout(10):
                return await scenario(phone)
        finally:
            await phone.channel.close()

    return asyncio.run(whole())


def read_all(plan: Callable[[FakeBotApi], object]) -> tuple[list[Inbound], Phone]:
    async def scenario(phone: Phone) -> tuple[list[Inbound], Phone]:
        plan(phone.api)
        return await phone.drained(), phone

    return on_a_phone(scenario)


def offsets(phone: Phone) -> list[int | None]:
    return [call.body.get("offset") for call in phone.api.calls_of("getUpdates")]


def test_a_photo_arrives_prepared_with_its_file_kept() -> None:
    (inbound,), phone = read_all(lambda api: api.photo("What is this?"))
    (image,) = inbound.images
    assert inbound.text == "What is this?"
    assert (image.width, image.height) == (560, 280)
    made = asyncio.run(FakeImagePreparer().prepare(png(560, 280)))
    assert asyncio.run(phone.blobs.get(image.handle)) == getattr(made, "data", None)
    assert phone.api.sent_texts() == []


def test_an_album_is_one_message_with_its_images_in_order() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo("All of these.", media_group_id="a")
        api.photo(data=png(280, 140), media_group_id="a")
        api.message("And this.")

    (album, after), _ = read_all(plan)
    assert album.text == "All of these."
    assert [image.width for image in album.images] == [560, 280]
    assert (after.text, after.images) == ("And this.", ())


def test_two_albums_one_after_the_other_are_two_messages() -> None:
    def plan(api: FakeBotApi) -> None:
        for album in ("a", "a", "b"):
            api.photo(media_group_id=album)

    got, _ = read_all(plan)
    assert [len(inbound.images) for inbound in got] == [2, 1]


def test_the_rest_of_an_album_is_waited_for() -> None:
    # The first poll ends as the first image arrives.
    async def scenario(phone: Phone) -> list[Inbound]:
        late = iter((True, True, False))

        def after_poll() -> None:
            if next(late, False):
                phone.api.photo(media_group_id="a")

        phone.api.photo("Three.", media_group_id="a")
        phone.api.after_poll = after_poll
        return await phone.drained()

    (album,) = on_a_phone(scenario)
    assert len(album.images) == 3


def test_an_album_not_saved_comes_again_whole_with_the_same_id() -> None:
    async def scenario(phone: Phone) -> list[Inbound]:
        for _ in range(2):
            phone.api.photo(media_group_id="a")
        got: list[Inbound] = []
        async with aclosing(phone.channel.receive()) as arriving:
            async for inbound in arriving:
                got.append(inbound)
                if len(got) == 2:
                    break
        return got

    first, again = on_a_phone(scenario)
    assert first.native_id == again.native_id
    assert first.images == again.images and len(first.images) == 2


def test_videos_in_an_album_are_said_once_to_be_left_out() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo("Look.", media_group_id="a")
        for _ in range(2):
            api.message(None, video={"file_id": "made-up"}, media_group_id="a")

    (album,), phone = read_all(plan)
    assert len(album.images) == 1
    assert phone.api.sent_texts() == [ONLY_TEXT_AND_IMAGES]
    assert offsets(phone)[-1] == 804


def test_a_photo_that_cannot_be_opened_is_said_and_moved_past() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo("What is this?", data=b"not an image")
        api.message("Mine.")

    got, phone = read_all(plan)
    # Its words are not read alone: they are about an image that is not there.
    assert [inbound.text for inbound in got] == ["Mine."]
    assert phone.api.sent_texts() == [NOT_OPENED]
    assert len(phone.api.calls_of("getFile")) == 1


def test_a_file_over_the_limit_is_stopped_part_way_and_said() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo(data=b"x" * (MOST_FILE_BYTES + 1))

    got, phone = read_all(plan)
    assert got == []
    assert phone.api.sent_texts() == [FILE_TOO_LARGE]


@pytest.mark.parametrize("method", ["getFile", "download"])
def test_a_download_that_fails_once_is_tried_again(method: str) -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo("What is this?")
        api.break_with(method, httpx.ReadError("made up"))

    (inbound,), phone = read_all(plan)
    assert len(inbound.images) == 1
    assert phone.api.sent_texts() == []


def test_an_answer_that_is_not_the_file_is_never_taken_for_it() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo()
        api.answer_raw("download", 404, "Not Found")

    (inbound,), phone = read_all(plan)
    assert len(inbound.images) == 1
    assert phone.api.sent_texts() == []


def test_a_download_that_never_works_is_said_and_the_next_message_read() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo("What is this?")
        api.message("Mine.")
        api.refuse("getFile", 500, times=MOST_IMAGE_TRIES)

    got, phone = read_all(plan)
    assert [inbound.text for inbound in got] == ["Mine."]
    assert phone.api.sent_texts() == [NOT_DOWNLOADED]
    assert len(phone.api.calls_of("getFile")) == MOST_IMAGE_TRIES
    # Each wait is twice the one before, so a short outage is ridden out.
    asked = [call.at for call in phone.api.calls_of("getFile")]
    gaps = [late - early for early, late in zip(asked, asked[1:], strict=False)]
    assert gaps == [1.0, 2.0, 4.0]


def test_a_photo_is_not_moved_past_until_you_were_told() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo(data=b"not an image")
        api.refuse("sendMessage", 500)

    got, phone = read_all(plan)
    assert got == []
    assert phone.api.sent_texts() == [NOT_OPENED, NOT_OPENED]
    assert offsets(phone) == [None, None, 802]


def test_a_slower_pace_is_kept_when_telegram_asks_for_it() -> None:
    def plan(api: FakeBotApi) -> None:
        api.photo()
        api.refuse("getFile", 429, parameters={"retry_after": 9})

    got, phone = read_all(plan)
    first, second = phone.api.calls_of("getFile")
    assert len(got) == 1 and second.at - first.at == 9.0


@pytest.mark.parametrize(
    "path",
    ["../bot/getMe", "photos/../../x", "/photos/1.jpg", "photos/1.jpg?x=1", "a#b", ""],
)
def test_a_path_that_leads_elsewhere_is_never_asked_for(path: str) -> None:
    async def scenario(phone: Phone) -> Any:
        answer = httpx.Response(200, json={"ok": True, "result": {"file_path": path}})
        phone.api.answer_raw("getFile", 200, answer.text)
        phone.api.photo()
        await phone.drained()
        return [call.method for call in phone.api.calls]

    methods = on_a_phone(scenario)
    # Asked again once the odd answer was given, and only then downloaded.
    assert methods.count("getFile") == 2
    assert methods.count("file-1") == 1


def test_a_download_never_logs_its_address(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    read_all(lambda api: api.photo())
    assert TOKEN not in caplog.text


def test_updates_of_no_album_are_each_a_message() -> None:
    updates = [{"update_id": 1}, {"update_id": 2, "message": {"media_group_id": 7}}]
    assert [album_of(update) for update in updates] == [None, None]
    assert by_message(updates) == [[updates[0]], [updates[1]]]
