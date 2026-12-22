"""Reads one Telegram update into a message for the inbox, or a skip. Pure.

The first rule that holds wins: a message or press from anyone but you, in
any chat but your private one, is a message that is not verified, which
the intake confirms and drops. Its text is kept only when it is the code
of an open pairing, sent in a private chat, so the intake can pair that
account. Only then is what you sent read.
"""

import dataclasses
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from lamplighter.adapters.telegram.api import MOST_FILE_BYTES
from lamplighter.adapters.wire_json import Unreadable, as_object, text_in, whole_in
from lamplighter.ports import Inbound, Sender, utc_text

CHANNEL = "telegram"


def conversation_of(chat_id: int) -> str:
    """Give the conversation of a Telegram chat, as each message from it names it.

    Your private chat with the bot has your account's id as its chat id,
    so the paired phone's conversation is the one of your account's id.
    """
    return f"chat:{chat_id}"


ONLY_TEXT_AND_IMAGES = "This version reads only text and images."
FILE_TOO_LARGE = "An image in your message is too large. Send a smaller one."
_COMMANDS = {
    "/stop": "stop",
    "stop": "stop",
    "Stop": "stop",
    "/status": "status",
    "/new": "new",
    "/workspaces": "workspaces",
}
# Commands followed by words of their own: a repository, then a task or
# a pull request's number.
_COMMANDS_WITH_WORDS = {"/code": "code", "/review": "review"}
_PRESS = re.compile(r"([yn]):([0-9a-f]{16})")
# Any of these says the text is not your own words.
_OUTSIDE_KEYS = ("forward_origin", "external_reply", "via_bot")


@dataclass(frozen=True, slots=True)
class Arrived:
    """An update that is a message for the intake.

    `file_id` names its image at Telegram, which is not downloaded yet.
    """

    update_id: int
    inbound: Inbound
    file_id: str | None = None


@dataclass(frozen=True, slots=True)
class Skipped:
    """An update the adapter handles itself and moves past.

    `tell` is a text to send to your chat, and `answer` a press to answer
    with no text, so the phone stops its spinner.
    """

    update_id: int
    tell: str | None = None
    answer: str | None = None


def read_update(
    update: object, owner_id: int, received_at: str, code: str | None = None
) -> Arrived | Skipped:
    """Give what one update is. Raises Unreadable when it has no update id.

    `code` is the code of the pairing open now, or None when none is.
    """
    fields = as_object(update)
    update_id = whole_in(fields, "update_id")
    try:
        if "message" in fields:
            message = as_object(fields["message"])
            return _message(update_id, message, owner_id, received_at, code)
        if "callback_query" in fields:
            press = as_object(fields["callback_query"])
            return _press(update_id, press, owner_id, received_at)
    except Unreadable:
        # An update that is not as documented is moved past, never retried.
        return Skipped(update_id)
    return Skipped(update_id)


def native_message_id(chat_id: int, message_id: int) -> str:
    """Give the native id of a message in a chat."""
    return f"m:{chat_id}:{message_id}"


def _message(
    update_id: int,
    message: dict[str, Any],
    owner_id: int,
    received_at: str,
    code: str | None,
) -> Arrived | Skipped:
    sender_id = whole_in(as_object(message.get("from")), "id")
    chat = as_object(message.get("chat"))
    chat_id = whole_in(chat, "id")
    yours = (
        sender_id == owner_id and chat_id == owner_id and chat.get("type") == "private"
    )
    native_id = native_message_id(chat_id, whole_in(message, "message_id"))
    sent_at = _time(whole_in(message, "date"))
    base = _inbound(native_id, chat_id, sender_id, yours, received_at, sent_at)
    text = message.get("text")
    if not yours:
        private = chat_id == sender_id and chat.get("type") == "private"
        if private and _is_code(text, code):
            return Arrived(update_id, dataclasses.replace(base, text=str(text).strip()))
        return Arrived(update_id, base)
    file_id = _image_in(message)
    if isinstance(file_id, _TooLarge):
        return Skipped(update_id, tell=FILE_TOO_LARGE)
    if file_id is not None:
        caption = message.get("caption")
        text = caption if isinstance(caption, str) else ""
    if not isinstance(text, str):
        return Skipped(update_id, tell=ONLY_TEXT_AND_IMAGES)
    outside = any(key in message for key in _OUTSIDE_KEYS)
    replied = message.get("reply_to_message")
    reply_to = None
    if replied is not None:
        reply_to = native_message_id(
            chat_id, whole_in(as_object(replied), "message_id")
        )
    # The words under an image are about it, never a command.
    command = None if outside or file_id is not None else _command_of(text)
    return Arrived(
        update_id,
        Inbound(
            channel=CHANNEL,
            native_id=native_id,
            conversation=base.conversation,
            sender=base.sender,
            kind="message" if command is None else "command",
            text=text,
            sent_at=sent_at,
            received_at=received_at,
            command=command,
            outside=outside,
            reply_to=reply_to,
        ),
        file_id,
    )


class _TooLarge:
    """Says that a message's image is over what Telegram gives a bot."""


def _image_in(message: dict[str, Any]) -> str | _TooLarge | None:
    # A photo comes in several sizes, the same picture each time. An image
    # sent as a file comes once, as it was.
    photo = message.get("photo")
    if isinstance(photo, list) and photo:
        sizes = [as_object(size) for size in cast(list[object], photo)]
    else:
        document = message.get("document")
        if document is None or not _is_image(as_object(document)):
            return None
        sizes = [as_object(document)]
    fitting = [size for size in sizes if _file_bytes(size) <= MOST_FILE_BYTES]
    if not fitting:
        return _TooLarge()
    return text_in(max(fitting, key=_pixels), "file_id")


def _is_image(document: dict[str, Any]) -> bool:
    media_type = document.get("mime_type")
    return isinstance(media_type, str) and media_type.startswith("image/")


def _file_bytes(size: dict[str, Any]) -> int:
    # Telegram may leave the size out. The download has its own limit.
    return whole_in(size, "file_size") if "file_size" in size else 0


def _pixels(size: dict[str, Any]) -> int:
    if "width" not in size:
        return 0
    return whole_in(size, "width") * whole_in(size, "height")


def _is_code(text: object, code: str | None) -> bool:
    # Spaces around it are let be, as a pairing at the terminal lets them.
    return isinstance(text, str) and text.strip() == code


def _press(
    update_id: int, press: dict[str, Any], owner_id: int, received_at: str
) -> Arrived | Skipped:
    press_id = text_in(press, "id")
    sender_id = whole_in(as_object(press.get("from")), "id")
    message = as_object(press.get("message"))
    chat_id = whole_in(as_object(message.get("chat")), "id")
    yours = sender_id == owner_id and chat_id == owner_id
    native_id = f"c:{press_id}"
    base = _inbound(native_id, chat_id, sender_id, yours, received_at, received_at)
    if not yours:
        return Arrived(update_id, base)
    data = press.get("data")
    found = _PRESS.fullmatch(data) if isinstance(data, str) else None
    if found is None:
        return Skipped(update_id, answer=press_id)
    pressed = native_message_id(chat_id, whole_in(message, "message_id"))
    return Arrived(
        update_id,
        Inbound(
            channel=CHANNEL,
            native_id=native_id,
            conversation=base.conversation,
            sender=base.sender,
            kind="approval_answer",
            text="",
            sent_at=received_at,
            received_at=received_at,
            approval_id=found.group(2),
            answer="yes" if found.group(1) == "y" else "no",
            reply_to=pressed,
        ),
    )


def _inbound(
    native_id: str,
    chat_id: int,
    sender_id: int,
    yours: bool,
    received_at: str,
    sent_at: str,
) -> Inbound:
    # What a message from anyone shows the intake. Its text is never kept.
    return Inbound(
        channel=CHANNEL,
        native_id=native_id,
        conversation=conversation_of(chat_id),
        sender=Sender(id=str(sender_id), verified=yours),
        kind="message",
        text="",
        sent_at=sent_at,
        received_at=received_at,
    )


def _command_of(text: str) -> str | None:
    found = _COMMANDS.get(_command_word(text))
    if found is not None:
        return found
    words = text.split(None, 1)
    return _COMMANDS_WITH_WORDS.get(_command_word(words[0])) if words else None


def _command_word(text: str) -> str:
    # `/status@my_bot` is how a client sends a command picked from the menu.
    word = text.strip()
    if word.startswith("/"):
        word = word.split("@", 1)[0]
    return word


def _time(seconds: int) -> str:
    return utc_text(datetime.fromtimestamp(seconds, UTC))
