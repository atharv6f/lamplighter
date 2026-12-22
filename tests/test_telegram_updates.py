"""How one Telegram update is read: who it is from, what kind it is, and its ids."""

from typing import Any

import pytest

from lamplighter.adapters.telegram.api import MOST_FILE_BYTES
from lamplighter.adapters.telegram.updates import (
    FILE_TOO_LARGE,
    ONLY_TEXT_AND_IMAGES,
    Arrived,
    Skipped,
    read_update,
)
from lamplighter.adapters.wire_json import Unreadable
from lamplighter.ports import Sender
from tests.fake_bot_api import GROUP_ID, OWNER_ID, STRANGER_ID, FakeBotApi
from tests.fake_clock import FakeClock

RECEIVED = "2026-11-26T07:35:12.345Z"
APPROVAL = "0123456789abcdef"


@pytest.fixture
def api() -> FakeBotApi:
    return FakeBotApi(FakeClock())


def read(update: dict[str, Any]) -> Arrived | Skipped:
    return read_update(update, OWNER_ID, RECEIVED)


def arrived(update: dict[str, Any]) -> Arrived:
    found = read(update)
    assert isinstance(found, Arrived)
    return found


def test_a_message_from_you_arrives_with_its_ids_and_times(api: FakeBotApi) -> None:
    update = api.message("Water the made-up plants.")
    found = arrived(update)
    message_id = update["message"]["message_id"]
    assert found.update_id == update["update_id"]
    inbound = found.inbound
    assert inbound.channel == "telegram"
    assert inbound.native_id == f"m:{OWNER_ID}:{message_id}"
    assert inbound.conversation == f"chat:{OWNER_ID}"
    assert inbound.sender.id == str(OWNER_ID) and inbound.sender.verified
    assert inbound.kind == "message" and inbound.command is None
    assert inbound.text == "Water the made-up plants."
    assert inbound.sent_at == "2026-09-21T14:13:20.000Z"
    assert inbound.received_at == RECEIVED
    assert inbound.reply_to is None and not inbound.outside


@pytest.mark.parametrize(
    ("sender", "chat", "chat_type"),
    [
        (STRANGER_ID, STRANGER_ID, "private"),
        (OWNER_ID, GROUP_ID, "group"),
        (OWNER_ID, OWNER_ID, "group"),
        (STRANGER_ID, OWNER_ID, "private"),
    ],
)
def test_a_message_from_anyone_else_or_anywhere_else_is_not_verified(
    api: FakeBotApi, sender: int, chat: int, chat_type: str
) -> None:
    update = api.message("/stop", sender=sender, chat=chat, chat_type=chat_type)
    inbound = arrived(update).inbound
    assert not inbound.sender.verified
    assert inbound.sender.id == str(sender)
    assert inbound.kind == "message" and inbound.command is None
    assert inbound.text == ""
    assert inbound.conversation == f"chat:{chat}"


def test_a_message_from_a_stranger_with_no_text_is_still_not_verified(
    api: FakeBotApi,
) -> None:
    inbound = arrived(api.message(None, sender=STRANGER_ID)).inbound
    assert not inbound.sender.verified


@pytest.mark.parametrize(
    ("sender", "chat"), [(STRANGER_ID, OWNER_ID), (OWNER_ID, GROUP_ID)]
)
def test_a_press_from_anyone_else_or_anywhere_else_is_not_verified(
    api: FakeBotApi, sender: int, chat: int
) -> None:
    update = api.press(f"y:{APPROVAL}", sender=sender, chat=chat)
    inbound = arrived(update).inbound
    assert not inbound.sender.verified
    assert inbound.kind == "message" and inbound.approval_id is None
    assert inbound.native_id == f"c:{update['callback_query']['id']}"


def test_a_message_from_you_with_no_text_is_answered_by_the_adapter(
    api: FakeBotApi,
) -> None:
    update = api.message(None, sticker={"file_id": "made-up"})
    assert read(update) == Skipped(update["update_id"], tell=ONLY_TEXT_AND_IMAGES)


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("/stop", "stop"),
        ("stop", "stop"),
        ("Stop", "stop"),
        ("  stop \n", "stop"),
        ("/status", "status"),
        ("/status@made_up_lamp_bot", "status"),
        ("/new", "new"),
        (" /new@made_up_lamp_bot ", "new"),
        ("/workspaces", "workspaces"),
        ("/code shop Add a discount.", "code"),
        ("/code@made_up_lamp_bot shop\nAdd a discount.", "code"),
        ("/code", "code"),
        ("/review shop 42", "review"),
        ("/review@made_up_lamp_bot shop 42", "review"),
        ("/review", "review"),
    ],
)
def test_a_command_word_is_a_command(api: FakeBotApi, text: str, command: str) -> None:
    inbound = arrived(api.message(text)).inbound
    assert inbound.kind == "command" and inbound.command == command
    assert inbound.text == text


@pytest.mark.parametrize(
    "text",
    [
        "STOP",
        "stop now",
        "/stop now",
        "/start",
        "status",
        "/codes x y",
        "/reviews x 1",
        "",
    ],
)
def test_any_other_text_is_a_message(api: FakeBotApi, text: str) -> None:
    inbound = arrived(api.message(text)).inbound
    assert inbound.kind == "message" and inbound.command is None


@pytest.mark.parametrize(
    "outside",
    [
        {"forward_origin": {"type": "hidden_user", "date": 1, "sender_user_name": "A"}},
        {"external_reply": {"origin": {"type": "hidden_user", "date": 1}}},
        {"via_bot": {"id": 9, "is_bot": True, "first_name": "Made-up bot"}},
    ],
)
def test_text_that_is_not_your_own_words_is_outside_and_never_a_command(
    api: FakeBotApi, outside: dict[str, Any]
) -> None:
    for text in ("/stop", "/code shop Add a discount."):
        inbound = arrived(api.message(text, **outside)).inbound
        assert inbound.outside
        assert inbound.kind == "message" and inbound.command is None
        assert inbound.text == text


def test_a_reply_names_the_message_it_answers(api: FakeBotApi) -> None:
    replied = {"message_id": 12, "chat": {"id": OWNER_ID, "type": "private"}}
    inbound = arrived(api.message("Yes.", reply_to_message=replied)).inbound
    assert inbound.reply_to == f"m:{OWNER_ID}:12"


@pytest.mark.parametrize(("letter", "answer"), [("y", "yes"), ("n", "no")])
def test_a_press_of_a_question_button_is_an_answer(
    api: FakeBotApi, letter: str, answer: str
) -> None:
    update = api.press(f"{letter}:{APPROVAL}", on_message=31)
    inbound = arrived(update).inbound
    assert inbound.sender.verified
    assert inbound.kind == "approval_answer"
    assert inbound.approval_id == APPROVAL and inbound.answer == answer
    assert inbound.native_id == f"c:{update['callback_query']['id']}"
    assert inbound.reply_to == f"m:{OWNER_ID}:31"
    assert inbound.text == ""
    assert inbound.sent_at == RECEIVED and inbound.received_at == RECEIVED


@pytest.mark.parametrize(
    "data",
    [
        "x:0123456789abcdef",
        "y:0123456789ABCDEF",
        "y:0123456789abcde",
        "y:0123456789abcdef0",
        "y0123456789abcdef",
        "",
    ],
)
def test_a_press_with_other_data_is_answered_and_moved_past(
    api: FakeBotApi, data: str
) -> None:
    update = api.press(data)
    press_id = update["callback_query"]["id"]
    assert read(update) == Skipped(update["update_id"], answer=press_id)


@pytest.mark.parametrize(
    "update",
    [
        {"update_id": 5, "edited_message": {"message_id": 1}},
        {"update_id": 5, "message": {"message_id": 1, "date": 1}},
        {"update_id": 5, "message": "not an object"},
        {"update_id": 5, "callback_query": {"id": "p", "from": {"id": OWNER_ID}}},
    ],
)
def test_an_update_not_as_documented_is_moved_past(update: dict[str, Any]) -> None:
    assert read(update) == Skipped(5)


@pytest.mark.parametrize("update", [{}, {"update_id": "5"}, {"update_id": True}, []])
def test_an_update_with_no_id_cannot_be_read(update: Any) -> None:
    with pytest.raises(Unreadable):
        read_update(update, OWNER_ID, RECEIVED)


CODE = "482913"


def test_a_strangers_private_message_that_is_the_open_code_keeps_it(
    api: FakeBotApi,
) -> None:
    update = api.message(f" {CODE} ", sender=STRANGER_ID, chat=STRANGER_ID)
    found = read_update(update, OWNER_ID, RECEIVED, CODE)
    assert isinstance(found, Arrived)
    assert found.inbound.text == CODE
    assert found.inbound.sender == Sender(id=str(STRANGER_ID), verified=False)
    assert found.inbound.conversation == f"chat:{STRANGER_ID}"


@pytest.mark.parametrize(
    ("text", "chat", "chat_type", "code"),
    [
        ("482914", STRANGER_ID, "private", CODE),
        (CODE, GROUP_ID, "group", CODE),
        (CODE, STRANGER_ID, "group", CODE),
        (CODE, STRANGER_ID, "private", None),
    ],
)
def test_a_strangers_other_text_is_never_kept(
    api: FakeBotApi, text: str, chat: int, chat_type: str, code: str | None
) -> None:
    update = api.message(text, sender=STRANGER_ID, chat=chat, chat_type=chat_type)
    found = read_update(update, OWNER_ID, RECEIVED, code)
    assert isinstance(found, Arrived)
    assert found.inbound.text == "" and not found.inbound.sender.verified


def test_your_own_message_reads_the_same_while_a_pairing_is_open(
    api: FakeBotApi,
) -> None:
    update = api.message(CODE)
    assert read_update(update, OWNER_ID, RECEIVED, CODE) == read(update)


def test_a_photo_is_a_message_with_its_caption_and_its_largest_size(
    api: FakeBotApi,
) -> None:
    found = arrived(api.photo("What is this?"))
    assert found.inbound.kind == "message"
    assert (found.inbound.text, found.file_id) == ("What is this?", "file-1")
    assert arrived(api.photo()).inbound.text == ""


def test_the_words_under_a_photo_are_never_a_command(api: FakeBotApi) -> None:
    inbound = arrived(api.photo("stop")).inbound
    assert (inbound.kind, inbound.command, inbound.text) == ("message", None, "stop")


def test_a_photo_too_large_for_a_bot_is_taken_in_its_next_size(api: FakeBotApi) -> None:
    update = api.photo()
    update["message"]["photo"][1]["file_size"] = MOST_FILE_BYTES + 1
    assert arrived(update).file_id == "small"


def test_an_image_sent_as_a_file_is_read_and_another_file_is_not(
    api: FakeBotApi,
) -> None:
    file = {"file_id": "made-up", "file_size": 7_000}
    image = {**file, "mime_type": "image/png"}
    assert arrived(api.message(None, document=image)).file_id == "made-up"
    for other in ({**file, "mime_type": "application/pdf"}, file):
        update = api.message(None, document=other)
        assert read(update) == Skipped(update["update_id"], tell=ONLY_TEXT_AND_IMAGES)


def test_an_image_file_too_large_for_a_bot_is_answered_so(api: FakeBotApi) -> None:
    file = {
        "file_id": "made-up",
        "mime_type": "image/png",
        "file_size": MOST_FILE_BYTES + 1,
    }
    update = api.message("", document=file)
    assert read(update) == Skipped(update["update_id"], tell=FILE_TOO_LARGE)


def test_a_photo_from_anyone_else_is_never_fetched(api: FakeBotApi) -> None:
    update = api.photo("Look.")
    update["message"]["from"]["id"] = STRANGER_ID
    found = arrived(update)
    assert not found.inbound.sender.verified
    assert (found.file_id, found.inbound.text) == (None, "")


def test_a_forwarded_photo_s_caption_is_outside_text(api: FakeBotApi) -> None:
    found = arrived(api.photo("Look.", forward_origin={"type": "user"}))
    assert found.inbound.outside and found.file_id is not None
