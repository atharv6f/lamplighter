"""Prepares an image that came in, and keeps it for a message or a result to name."""

from lamplighter.ports import (
    BlobHandle,
    BlobStore,
    Failure,
    ImagePart,
    ImagePreparer,
    ImageRegion,
    PreparedImage,
)

# An original is only ever opened by the preparer, which goes by the bytes.
ORIGINAL = "application/octet-stream"


async def keep_image(
    preparer: ImagePreparer, blobs: BlobStore, data: bytes
) -> ImagePart | Failure:
    """Give the prepared image, once its file is in the blob store.

    An image that was shrunk keeps its original too, for a closer look at a
    part of it. `invalid_input` and `too_large` say the image itself is why,
    so the same bytes never do better. After any other failure they may.
    """
    made = await preparer.prepare(data)
    if isinstance(made, Failure):
        return made
    if not made.shrunk:
        return await _kept(blobs, made, None)
    original = await blobs.put(data, ORIGINAL)
    # A store may hold no blob as large as the original. The image is still
    # good, and a closer look then has only its own detail to give.
    return await _kept(blobs, made, None if isinstance(original, Failure) else original)


async def keep_image_part(
    preparer: ImagePreparer, blobs: BlobStore, image: ImagePart, region: ImageRegion
) -> ImagePart | Failure:
    """Give one part of a kept image as an image of its own, once it is kept too."""
    data = await blobs.get(image.original or image.handle)
    if isinstance(data, Failure):
        return data
    made = await preparer.prepare_part(data, region)
    return made if isinstance(made, Failure) else await _kept(blobs, made, None)


async def _kept(
    blobs: BlobStore, made: PreparedImage, original: BlobHandle | None
) -> ImagePart | Failure:
    handle = await blobs.put(made.data, made.media_type)
    if isinstance(handle, Failure):
        return handle
    return ImagePart(handle, made.width, made.height, original)
