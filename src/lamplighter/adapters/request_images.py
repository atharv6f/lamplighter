"""Reads the images a model request points at, for the adapters that send them."""

import base64
import dataclasses
from collections.abc import Mapping

from lamplighter.ports import (
    BlobStore,
    Failure,
    ImagePart,
    Message,
    ModelRequest,
    Part,
    TextPart,
)

IMAGE_GONE = "[An image was here. Its file can't be read any more.]"

# Each image's bytes as base64 text, the form both wire formats take, by the
# hash in its handle.
type LoadedImages = Mapping[str, str]


async def with_images(
    blobs: BlobStore, request: ModelRequest
) -> tuple[ModelRequest, LoadedImages]:
    """Read every image of the request, and give the request with what was read.

    An image that cannot be read is replaced by a line of text. It would not
    come back by asking again, and failing the call would leave the session
    with no way on, since every later request holds the same image.
    """
    loaded: dict[str, str] = {}
    for message in request.messages:
        for part in message.parts:
            if isinstance(part, ImagePart) and part.handle.sha256 not in loaded:
                data = await blobs.get(part.handle)
                if not isinstance(data, Failure):
                    loaded[part.handle.sha256] = base64.b64encode(data).decode("ascii")
    messages = tuple(_readable(message, loaded) for message in request.messages)
    return dataclasses.replace(request, messages=messages), loaded


def _readable(message: Message, loaded: LoadedImages) -> Message:
    def shown(part: Part) -> Part:
        gone = isinstance(part, ImagePart) and part.handle.sha256 not in loaded
        return TextPart(IMAGE_GONE) if gone else part

    return Message(message.role, tuple(shown(part) for part in message.parts))
