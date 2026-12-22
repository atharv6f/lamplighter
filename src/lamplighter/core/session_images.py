"""The images a session holds, their numbers, and how the model is shown them."""

from collections.abc import Mapping, Sequence

from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.harness_texts import IMAGE_WORDS_NOTE, image_label
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    ImagePart,
    JsonObject,
    TextPart,
    from_stored,
    to_plain,
)

_ZOOM_IMAGE = "zoom_image"
_MAY_HOLD_IMAGES = (USER_MESSAGE, TOOL_RESULT)


def images_of(payload: JsonObject) -> tuple[ImagePart, ...]:
    """Give the images of a message or of a tool's result, in their own order.

    One saved before it could hold images has none. Raises ValueError for
    images that do not fit.
    """
    saved = payload.get("images", [])
    if not isinstance(saved, list):
        raise ValueError("the images of an event are a list")
    return tuple(from_stored(ImagePart, image) for image in saved)


def session_images(events: Sequence[Event]) -> tuple[ImagePart, ...]:
    """Give every image of a session, so the first is the one numbered 1."""
    return tuple(
        image
        for event in events
        if event.type in _MAY_HOLD_IMAGES
        for image in images_of(event.payload)
    )


def with_image_file(
    tool: str, arguments: JsonObject, images: Sequence[ImagePart]
) -> JsonObject:
    """Give a tool call's arguments with the file of the image they name by number.

    Only the zoom names one, and only the session's log knows which image a
    number is. A number that names none adds nothing, and the tool says so.
    """
    number = arguments.get("image")
    if tool != _ZOOM_IMAGE or type(number) is not int:
        return arguments
    if not 1 <= number <= len(images):
        return arguments
    return {**arguments, "file": to_plain(images[number - 1])}


def image_numbers(events: Sequence[Event]) -> Mapping[int, int]:
    """Give the number of the first image of each message and result, by its seq.

    `events` are the session's, from its first. Images are numbered from 1
    through the whole session, so one number names one image in every
    request, and in what you and the model say of it.
    """
    numbers: dict[int, int] = {}
    following = 1
    for event in events:
        if event.type in _MAY_HOLD_IMAGES:
            numbers[event.seq] = following
            following += len(images_of(event.payload))
    return numbers


def shown_images(
    payload: JsonObject, first_number: int
) -> tuple[TextPart | ImagePart, ...]:
    """Give an event's images as the model is shown them, each after its label."""
    parts: list[TextPart | ImagePart] = []
    for number, image in enumerate(images_of(payload), first_number):
        label = image_label(number, image.width, image.height)
        parts.extend((TextPart(label), image))
    return tuple(parts)


def shown_result_images(
    payload: JsonObject, first_number: int
) -> tuple[TextPart | ImagePart, ...]:
    """Give a tool result's images as the model is shown them, then the note on them."""
    images = shown_images(payload, first_number)
    return (*images, TextPart(IMAGE_WORDS_NOTE)) if images else ()
