"""The event that says you took a waiting message back."""

import hashlib

from lamplighter.core.event_types import MESSAGE_TAKEN_BACK, READ_VERSION
from lamplighter.ports import Inbound, NewEvent, inbound_event_id
from lamplighter.ports.json_value import JsonObject


def taken_back_event(session_id: str, message: Inbound, at: str) -> NewEvent:
    """Give the `message_taken_back` for a message that waited in the inbox.

    It is saved in the session's side log. It names the message by the id
    its `user_message` would have had, and keeps a hash of its text, never
    the text: you took it back.
    """
    payload: JsonObject = {
        "session": session_id,
        "message": inbound_event_id(message.channel, message.native_id),
        "channel": message.channel,
        "native_id": message.native_id,
        "sent_at": message.sent_at,
        "text_hash": hashlib.sha256(message.text.encode("utf-8")).hexdigest(),
    }
    return NewEvent(MESSAGE_TAKEN_BACK, READ_VERSION[MESSAGE_TAKEN_BACK], payload, at)
