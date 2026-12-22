"""Reads the images a model request points at, for the adapters that send them."""

import base64
import dataclasses
from collections.abc import Mapping
from itertools import pairwise

from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Failure,
    ImagePart,
    Message,
    ModelProfile,
    ModelRequest,
    Part,
    TextPart,
    ToolResultPart,
)

IMAGE_GONE = "[This image's file can't be read any more.]"
IMAGE_NOT_SEEN = "[You can't see this image. Images need another model.]"

# Each image's bytes as base64 text, the form both wire formats take, by the
# hash in its handle.
type LoadedImages = Mapping[str, str]


async def with_images(
    blobs: BlobStore, profile: ModelProfile, request: ModelRequest
) -> tuple[ModelRequest, LoadedImages]:
    """Read every image of the request, and give the request with what was read.

    An image that cannot be read, or that this model can't see, is replaced
    by a line of text. Failing the call would leave the session with no way
    on, since every later request holds the same image, and a session may
    move from a model that sees to one that doesn't.
    """
    if not profile.images:
        return _with_words(request, {}, IMAGE_NOT_SEEN), {}
    loaded: dict[str, str] = {}
    for handle in _handles(request):
        data = await blobs.get(handle)
        if not isinstance(data, Failure):
            loaded[handle.sha256] = base64.b64encode(data).decode("ascii")
    return _with_words(request, loaded, IMAGE_GONE), loaded


def result_words(result: ToolResultPart) -> str:
    """Give a result's text and its images' labels, for a field that takes only text.

    The images themselves stand in the message after the results, each after
    the same label, so the model knows which call gave which image. What is
    said in place of an image that isn't sent stays here.
    """
    if _holds_image(result):
        labels = [
            before.text
            for before, shown in pairwise(result.images)
            if isinstance(before, TextPart) and isinstance(shown, ImagePart)
        ]
    else:
        labels = [shown.text for shown in result.images if isinstance(shown, TextPart)]
    return "\n\n".join((result.text, *labels))


def words_and_images(message: Message) -> list[str | ImagePart]:
    """Give a user message's texts and images in order, neighbouring texts joined.

    The images of its tool results come first, for a wire format whose
    results hold only text. Each image keeps its place, since the text
    before it is its label.
    """
    shown = [
        image
        for result in message.parts
        if isinstance(result, ToolResultPart) and _holds_image(result)
        for image in result.images
    ]
    pieces: list[str | ImagePart] = []
    for part in (*shown, *message.parts):
        if isinstance(part, ImagePart):
            pieces.append(part)
        elif isinstance(part, TextPart):
            if pieces and isinstance(pieces[-1], str):
                pieces[-1] = f"{pieces[-1]}\n\n{part.text}"
            else:
                pieces.append(part.text)
    return pieces


def _with_words(
    request: ModelRequest, loaded: LoadedImages, words: str
) -> ModelRequest:
    # Every image that was not loaded gives its place to `words`.
    def shown[P: Part](part: P) -> P | TextPart:
        missing = isinstance(part, ImagePart) and part.handle.sha256 not in loaded
        return TextPart(words) if missing else part

    def whole(part: Part) -> Part:
        if isinstance(part, ToolResultPart):
            return dataclasses.replace(part, images=tuple(map(shown, part.images)))
        return shown(part)

    messages = tuple(
        Message(message.role, tuple(whole(part) for part in message.parts))
        for message in request.messages
    )
    return dataclasses.replace(request, messages=messages)


def _holds_image(result: ToolResultPart) -> bool:
    return any(isinstance(shown, ImagePart) for shown in result.images)


def _handles(request: ModelRequest) -> list[BlobHandle]:
    # Each image once, whatever number of times the request shows it.
    found: dict[str, BlobHandle] = {}
    for message in request.messages:
        for part in message.parts:
            shown = part.images if isinstance(part, ToolResultPart) else (part,)
            for image in shown:
                if isinstance(image, ImagePart):
                    found[image.handle.sha256] = image.handle
    return list(found.values())
