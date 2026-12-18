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
from typing import Any

from lamplighter.adapters.wire_json import Unreadable, as_object, text_in, whole_in
from lamplighter.ports import Inbound, Sender, utc_text

CHANNEL = "telegram"


def conversation_of(chat_id: int) -> str:
    """Give the conversation of a Telegram chat, as each message from it names it.

    Your private chat with the bot has your account's id as its chat id,
    so the paired phone's conversation is the one of your account's id.
    """
    return f"chat:{chat_id}"


ONLY_TEXT = "This version reads only text messages."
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
    """An update that is a message for the intake."""

    update_id: int
    inbound: Inbound


@dataclass(frozen=True, slots=True)
class Skipped:
    """An update the adapter handles itself and moves past.

    `tell_chat` is a chat to send `ONLY_TEXT` to, and `answer` a press to
    answer with no text, so the phone stops its spinner.
    """

    update_id: int
    tell_chat: int | None = None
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
    if not isinstance(text, str):
        return Skipped(update_id, tell_chat=chat_id)
    outside = any(key in message for key in _OUTSIDE_KEYS)
    replied = message.get("reply_to_message")
    reply_to = None
    if replied is not None:
        reply_to = native_message_id(
            chat_id, whole_in(as_object(replied), "message_id")
        )
    command = None if outside else _command_of(text)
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
    )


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
