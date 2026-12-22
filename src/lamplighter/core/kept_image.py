"""Prepares an image that came in, and keeps it for a message to name."""

from lamplighter.ports import BlobStore, Failure, ImagePart, ImagePreparer


async def keep_image(
    preparer: ImagePreparer, blobs: BlobStore, data: bytes
) -> ImagePart | Failure:
    """Give the prepared image, once its file is in the blob store.

    `invalid_input` and `too_large` say the image itself is why, so the same
    bytes never do better. After any other failure they may.
    """
    made = await preparer.prepare(data)
    if isinstance(made, Failure):
        return made
    handle = await blobs.put(made.data, made.media_type)
    if isinstance(handle, Failure):
        return handle
    return ImagePart(handle, made.width, made.height)
