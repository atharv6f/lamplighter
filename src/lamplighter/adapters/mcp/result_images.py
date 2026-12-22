"""The images in a connector tool's result, each made safe and kept."""

import base64
from collections.abc import Mapping
from typing import Any, cast

from lamplighter.ports import MOST_MESSAGE_IMAGES, Failure, ImagePart, KeepImage


async def kept_images(
    result: Mapping[str, Any], keep: KeepImage
) -> Mapping[int, ImagePart]:
    """Keep the result's images, and give each by its block's place in the result.

    At most as many are tried as one of your messages may hold, so a server
    cannot start a program for each of a thousand broken ones. One that
    cannot be opened is left out, and the result's text then says it is not
    shown: the call has been made, so its result is given whatever its images
    are.
    """
    kept: dict[int, ImagePart] = {}
    tried = 0
    blocks: object = result.get("content")
    if not isinstance(blocks, list):
        return kept
    for place, block in enumerate(cast(list[object], blocks)):
        data = _image_bytes(block)
        if data is None or tried == MOST_MESSAGE_IMAGES:
            continue
        tried += 1
        image = await keep(data)
        if not isinstance(image, Failure):
            kept[place] = image
    return kept


def _image_bytes(block: object) -> bytes | None:
    # An image comes as a block of its own, or as a file the server embeds.
    # Whether the bytes are an image at all, the preparer finds out.
    if not isinstance(block, dict):
        return None
    held = cast(dict[str, object], block)
    data = held.get("data") if held.get("type") == "image" else None
    resource = held.get("resource")
    if held.get("type") == "resource" and isinstance(resource, dict):
        inner = cast(dict[str, object], resource)
        if str(inner.get("mimeType")).startswith("image/"):
            data = inner.get("blob")
    if not isinstance(data, str):
        return None
    try:
        return base64.b64decode(data)
    except ValueError:
        return None
