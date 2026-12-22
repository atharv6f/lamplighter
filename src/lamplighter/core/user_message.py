"""The payload of a `user_message` event, and the text the model is shown for it."""

import json
from datetime import datetime, tzinfo

from lamplighter.core.harness_texts import FORWARDED_NOTE
from lamplighter.core.worker_queue import CHAT_CHANNELS
from lamplighter.ports import JOBS_CHANNEL, SHADOW_CHANNEL, Inbound, JsonObject


def user_message_payload(inbound: Inbound, zone: tzinfo | None = None) -> JsonObject:
    """Give the payload of the event that saves one arriving message.

    A job's brief names its job: the part of its key before the `@`. A
    rehearsal's brief names it too, and the occurrence's key. A repair's
    brief names the attempt it is and the verdict it answers. A message
    you typed names its channel, so a session that moved shows where each
    message came from. A brief, which nobody typed, names none: it is
    shown as sent from its session's own place. A message names the skill
    you picked for it, when you picked one. `zone` is where you are, as far
    as it is known: the time you sent the message is saved in it, as the
    model will be told it. With None, the model is told no time.
    """
    from_job = inbound.channel in (JOBS_CHANNEL, SHADOW_CHANNEL)
    payload: JsonObject = {
        "text": inbound.text,
        "outside": inbound.outside,
        "sent_at": inbound.sent_at,
        "received_at": inbound.received_at,
        "job_id": inbound.native_id.partition("@")[0] if from_job else None,
        "repair": None
        if inbound.repair is None
        else {
            "attempt": inbound.repair.attempt,
            "verdict_seq": inbound.repair.verdict_seq,
        },
        "channel": inbound.channel if inbound.channel in CHAT_CHANNELS else None,
        "skill": inbound.skill,
    }
    if inbound.channel == SHADOW_CHANNEL:
        # A shadow session is told apart, and its occurrence found again
        # after a restart, by this alone.
        payload["occurrence"] = inbound.native_id
    if zone is not None:
        # Saved as words, and never worked out again, so the message reads
        # the same in every later request, wherever you are by then. A word
        # that changed would break the provider's cache from there on.
        payload["told_time"] = _told_time(inbound.sent_at, zone)
    return payload


def _told_time(sent_at: str, zone: tzinfo) -> str:
    local = datetime.fromisoformat(sent_at).astimezone(zone)
    return f"{local:%A} {local.day} {local:%B %Y, %H:%M}, {zone}"


def shown_text(payload: JsonObject) -> str:
    """Give the text of a message as the model is shown it.

    Text that is not your own words, such as a forwarded message, is
    wrapped as outside text is, with a note before it, so the model never
    reads it as an instruction from you. The time it was sent comes first,
    when it was saved: the prompt's front holds no date, since the front must
    never change, so this is how the model knows what day it is. Raises
    ValueError for a payload with no text.
    """
    text = payload.get("text")
    if not isinstance(text, str):
        raise ValueError("a user message has its text")
    if is_outside(payload):
        # The key order is fixed, so the note comes before the text it is about.
        wrapper = {"from": "forwarded", "note": FORWARDED_NOTE, "outside_text": text}
        text = json.dumps(wrapper, ensure_ascii=False)
    told_time = payload.get("told_time")
    return f"[{told_time}]\n{text}" if isinstance(told_time, str) else text


def is_outside(payload: JsonObject) -> bool:
    """Say whether a message's text is not your own words."""
    return payload.get("outside") is True
