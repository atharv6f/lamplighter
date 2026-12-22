"""The payload of a `user_message` event, and what the model is shown for it."""

import json
from collections.abc import Mapping, Sequence
from datetime import datetime, tzinfo

from lamplighter.core.harness_texts import (
    FORWARDED_NOTE,
    IMAGE_WORDS_NOTE,
    image_label,
)
from lamplighter.core.worker_queue import CHAT_CHANNELS
from lamplighter.ports import (
    JOBS_CHANNEL,
    SHADOW_CHANNEL,
    USER_MESSAGE,
    Event,
    ImagePart,
    Inbound,
    JsonObject,
    TextPart,
    from_stored,
    to_plain,
)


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
    if inbound.images:
        images = [to_plain(image) for image in inbound.images]
        payload = {**payload, "images": images}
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


def images_of(payload: JsonObject) -> tuple[ImagePart, ...]:
    """Give the images of a message, in the order they were added.

    A message saved before messages could hold images has none. Raises
    ValueError for images that do not fit.
    """
    saved = payload.get("images", [])
    if not isinstance(saved, list):
        raise ValueError("a user message's images are a list")
    return tuple(from_stored(ImagePart, image) for image in saved)


def has_images(events: Sequence[Event]) -> bool:
    """Say whether any message of a session holds an image."""
    return any(
        event.type == USER_MESSAGE and bool(images_of(event.payload))
        for event in events
    )


def image_numbers(events: Sequence[Event]) -> Mapping[int, int]:
    """Give the number of the first image of each message, by the message's seq.

    `events` are the session's, from its first. Images are numbered from 1
    through the whole session, so one number names one image in every
    request, and in what you and the model say of it.
    """
    numbers: dict[int, int] = {}
    following = 1
    for event in events:
        if event.type == USER_MESSAGE:
            numbers[event.seq] = following
            following += len(images_of(event.payload))
    return numbers


def shown_images(
    payload: JsonObject, first_number: int
) -> tuple[TextPart | ImagePart, ...]:
    """Give a message's images as the model is shown them, each after its label."""
    parts: list[TextPart | ImagePart] = []
    for number, image in enumerate(images_of(payload), first_number):
        label = image_label(number, image.width, image.height)
        parts.extend((TextPart(label), image))
    return tuple(parts)


def shown_message(
    payload: JsonObject, text: str, first_number: int
) -> tuple[TextPart | ImagePart, ...]:
    """Give the parts of a message: its images, the note on them, then `text`.

    `text` is the message's `shown_text`, cut or whole. Text always follows
    the images, since the models read an image best before the words that
    ask about it, and a local server can only keep what it has read up to a
    place in text. A message of images alone has no empty text.
    """
    images = shown_images(payload, first_number)
    if not images:
        return (TextPart(text),)
    words = (TextPart(text),) if text.strip() else ()
    return (*images, TextPart(IMAGE_WORDS_NOTE), *words)


def is_outside(payload: JsonObject) -> bool:
    """Say whether a message's text is not your own words."""
    return payload.get("outside") is True
