"""The capability `images`: an image added in pieces, then named by a message."""

import dataclasses
from collections.abc import Mapping, Sequence

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.pieces import Pieces
from lamplighter.core.kept_image import keep_image
from lamplighter.core.link import message_image
from lamplighter.ports import (
    MOST_IMAGE_BYTES,
    BlobStore,
    Failure,
    ImagePart,
    ImagePreparer,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

# The most bytes held of images whose pieces are still coming: two of the
# largest.
MOST_HELD_BYTES = 2 * MOST_IMAGE_BYTES

_TOO_LARGE = f"This image is over {MOST_IMAGE_BYTES // 1_000_000} MB."
IMAGE_NOT_HERE = "An image of this message isn't here any more. Add it again."


class ImageParts:
    """The images clients are adding, and those that are ready to send."""

    def __init__(self, preparer: ImagePreparer, blobs: BlobStore) -> None:
        """Hold no image yet. `blobs` is where a ready one is saved."""
        self.preparer = preparer
        self.blobs = blobs
        self.pieces = Pieces(MOST_HELD_BYTES)
        # Every image made ready since the service started, by its blob's id.
        # Only these can be sent: a message that named any other file would
        # be refused by the provider at every later step of its chat.
        self.ready: dict[str, ImagePart] = {}


async def image_add(
    context: LinkContext, params: records.ImageAddParams
) -> records.ImageAddReturns | Refusal | Failure:
    """Take one piece of an image, and make the image ready with the last.

    Refused with `bad_image` when it cannot be opened or is too large. A
    piece out of order is `bad_request`, and the client starts it over.
    """
    parts = context.own.get(ImageParts)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    if params.size > MOST_IMAGE_BYTES:
        return refusal("bad_image", _TOO_LARGE)
    held = parts.pieces.add(params.upload, params.size, params.offset, params.base64)
    if isinstance(held, Refusal):
        return held
    received = len(held)
    if received < params.size:
        return records.ImageAddReturns(received=received, image=None, at_pos=head)
    image = await _made_ready(parts, bytes(held))
    if isinstance(image, Refusal | Failure):
        return image
    return records.ImageAddReturns(
        received=received, image=message_image(image), at_pos=head
    )


async def _made_ready(parts: ImageParts, data: bytes) -> ImagePart | Refusal | Failure:
    image = await keep_image(parts.preparer, parts.blobs, data)
    if isinstance(image, Failure):
        if image.kind in ("invalid_input", "too_large"):
            return refusal("bad_image", image.message)
        return image
    parts.ready[image.handle.sha256] = image
    return image


async def images_named(
    context: LinkContext,
    ids: Sequence[str] | None,
    held: Sequence[ImagePart] = (),
) -> tuple[ImagePart, ...] | Refusal | Failure:
    """Give the images a message names, each kept until the message is saved.

    `held` are those of the message it is sent in place of, which its log
    keeps, so they need not be added again.

    Refused as `no_such` when one is not here, as after the service was
    started again: the client then adds it again.
    """
    if not ids:
        return ()
    parts = context.own.get(ImageParts)
    found: list[ImagePart] = []
    by_id = {image.handle.sha256: image for image in held}
    for name in ids:
        if name in by_id:
            found.append(by_id[name])
            continue
        image = parts.ready.get(name)
        kept = None if image is None else await _renewed(parts.blobs, image)
        if isinstance(kept, Failure):
            return kept
        if kept is None:
            return refusal("no_such", IMAGE_NOT_HERE)
        found.append(kept)
    return tuple(found)


async def _renewed(blobs: BlobStore, image: ImagePart) -> ImagePart | None | Failure:
    # Its files may be gone when it was added more than an hour ago. Without
    # its original the image is still good, and a closer look then has only
    # the image's own detail to give.
    held = await blobs.renew(image.handle)
    if isinstance(held, Failure):
        return held
    if not held:
        return None
    if image.original is None:
        return image
    original = await blobs.renew(image.original)
    if isinstance(original, Failure):
        return original
    return image if original else dataclasses.replace(image, original=None)


READS: Mapping[str, ReadHandler] = {"image.add": image_add}
