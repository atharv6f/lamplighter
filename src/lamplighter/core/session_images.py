"""The images a session holds, their numbers, and how the model is shown them."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.harness_texts import (
    IMAGE_WORDS_NOTE,
    image_label,
    page_label,
)
from lamplighter.core.session_files import files_of
from lamplighter.ports import (
    USER_MESSAGE,
    AttachedFile,
    Event,
    ImagePart,
    JsonObject,
    TextPart,
    from_stored,
    to_plain,
)

_ZOOM_IMAGE = "zoom_image"
_LOOK_AT_PAGE = "look_at_page"
_MAY_HOLD_IMAGES = (USER_MESSAGE, TOOL_RESULT)


@dataclass(frozen=True, slots=True)
class FirstNumbers:
    """The numbers of the first image and the first file of one message or result."""

    image: int
    file: int


def own_images(payload: JsonObject) -> tuple[ImagePart, ...]:
    """Give the images of a message or of a tool's result, in their own order.

    One saved before it could hold images has none. Raises ValueError for
    images that do not fit.
    """
    saved = payload.get("images", [])
    if not isinstance(saved, list):
        raise ValueError("the images of an event are a list")
    return tuple(from_stored(ImagePart, image) for image in saved)


def images_of(payload: JsonObject) -> tuple[ImagePart, ...]:
    """Give every image an event shows: its own, then the pages of its files."""
    pages = (
        picture.image
        for sent in files_of(payload)
        for picture in sent.file.pictures[: sent.pictured]
    )
    return (*own_images(payload), *pages)


def session_images(events: Sequence[Event]) -> tuple[ImagePart, ...]:
    """Give every image of a session, so the first is the one numbered 1."""
    return tuple(
        image
        for event in events
        if event.type in _MAY_HOLD_IMAGES
        for image in images_of(event.payload)
    )


def with_named_file(
    tool: str,
    arguments: JsonObject,
    images: Sequence[ImagePart],
    files: Sequence[AttachedFile],
) -> JsonObject:
    """Give a tool call's arguments with the image or file they name by number.

    Only the zoom names an image and only the look at a page a file, and only
    the session's log knows which one a number is. A number that names none
    adds nothing, and the tool says so.
    """
    named: Mapping[str, tuple[str, Sequence[ImagePart | AttachedFile]]] = {
        _ZOOM_IMAGE: ("image", images),
        _LOOK_AT_PAGE: ("file", files),
    }
    if tool not in named:
        return arguments
    key, numbered = named[tool]
    number = arguments.get(key)
    if type(number) is not int or not 1 <= number <= len(numbered):
        return arguments
    return {**arguments, "kept": to_plain(numbered[number - 1])}


def first_numbers(events: Sequence[Event]) -> Mapping[int, FirstNumbers]:
    """Give the numbers each message's and result's images and files start at, by seq.

    `events` are the session's, from its first. Images are numbered from 1
    through the whole session, and files too, so one number names one image in
    every request, and in what you and the model say of it.
    """
    numbers: dict[int, FirstNumbers] = {}
    image = file = 1
    for event in events:
        if event.type in _MAY_HOLD_IMAGES:
            numbers[event.seq] = FirstNumbers(image, file)
            image += len(images_of(event.payload))
            file += len(files_of(event.payload))
    return numbers


def image_labels(payload: JsonObject, first: FirstNumbers) -> tuple[str, ...]:
    """Give the label of each image an event shows, in the order of `images_of`."""
    labels = [
        image_label(number, image.width, image.height)
        for number, image in enumerate(own_images(payload), first.image)
    ]
    for file, sent in enumerate(files_of(payload), first.file):
        for picture in sent.file.pictures[: sent.pictured]:
            number, image = first.image + len(labels), picture.image
            size = (image.width, image.height)
            labels.append(page_label(number, *size, picture.page, file))
    return tuple(labels)


def shown_images(
    payload: JsonObject, first: FirstNumbers
) -> tuple[TextPart | ImagePart, ...]:
    """Give an event's images as the model is shown them, each after its label."""
    parts: list[TextPart | ImagePart] = []
    labels = image_labels(payload, first)
    for label, image in zip(labels, images_of(payload), strict=True):
        parts.extend((TextPart(label), image))
    return tuple(parts)


def shown_result_images(
    payload: JsonObject, first: FirstNumbers
) -> tuple[TextPart | ImagePart, ...]:
    """Give a tool result's images as the model is shown them, then the note on them."""
    images = shown_images(payload, first)
    return (*images, TextPart(IMAGE_WORDS_NOTE)) if images else ()
