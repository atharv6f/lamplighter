"""How many of a server's images are opened, whatever becomes of them."""

import asyncio
import base64

from lamplighter.adapters.mcp.result_images import kept_images
from lamplighter.ports import MOST_MESSAGE_IMAGES, Failure, ImagePart


def test_broken_images_count_toward_the_most_that_are_tried() -> None:
    tried: list[bytes] = []

    async def broken(data: bytes) -> ImagePart | Failure:
        tried.append(data)
        return Failure("invalid_input", "none", "Made-up.", "test")

    held = base64.b64encode(b"no image").decode("ascii")
    result = {"content": [{"type": "image", "data": held}] * 100}
    assert asyncio.run(kept_images(result, broken)) == {}
    assert tried == [b"no image"] * MOST_MESSAGE_IMAGES
