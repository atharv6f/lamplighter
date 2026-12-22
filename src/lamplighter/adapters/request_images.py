"""Reads the images a model request points at, for the adapters that send them."""

import base64
import dataclasses
from collections.abc import Mapping

from lamplighter.ports import (
    BlobStore,
    Failure,
    ImagePart,
    Message,
    ModelProfile,
    ModelRequest,
    Part,
    TextPart,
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
    for message in request.messages:
        for part in message.parts:
            if isinstance(part, ImagePart) and part.handle.sha256 not in loaded:
                data = await blobs.get(part.handle)
                if not isinstance(data, Failure):
                    loaded[part.handle.sha256] = base64.b64encode(data).decode("ascii")
    return _with_words(request, loaded, IMAGE_GONE), loaded


def words_and_images(message: Message) -> list[str | ImagePart]:
    """Give a user message's texts and images in order, neighbouring texts joined.

    Each image keeps its place, since the text before it is its label.
    """
    pieces: list[str | ImagePart] = []
    for part in message.parts:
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
    def shown(part: Part) -> Part:
        missing = isinstance(part, ImagePart) and part.handle.sha256 not in loaded
        return TextPart(words) if missing else part

    messages = tuple(
        Message(message.role, tuple(shown(part) for part in message.parts))
        for message in request.messages
    )
    return dataclasses.replace(request, messages=messages)
