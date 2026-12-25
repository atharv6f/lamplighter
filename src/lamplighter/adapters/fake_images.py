"""An image preparer that opens nothing: it reads a PNG's size and draws a blank."""

import struct
import zlib

from lamplighter.ports import (
    IMAGE_SQUARE,
    MOST_ENLARGED,
    MOST_IMAGE_BYTES,
    MOST_IMAGE_PIXELS,
    MOST_IMAGE_SIDE,
    MOST_IMAGE_SQUARES,
    Failure,
    FailureKind,
    ImageRegion,
    PreparedImage,
    image_squares,
)

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# The signature, the first chunk's length and name, then the two sides.
_SIZE_AT = 16
_SOURCE = "fake_images"


class FakeImagePreparer:
    """Gives a white PNG of the size the real one would about give.

    It takes PNG alone, and shrinks by the smallest whole number that fits, so
    a side can be shorter than the real one's. Satisfies ImagePreparer.
    """

    async def prepare(self, data: bytes) -> PreparedImage | Failure:
        """Read the PNG's size, and draw a blank one that fits."""
        size = _size_of(data)
        return size if isinstance(size, Failure) else _blank(size, size)

    async def prepare_part(
        self, data: bytes, region: ImageRegion
    ) -> PreparedImage | Failure:
        """Work out the part's size, and draw a blank one that fits."""
        size = _size_of(data)
        if isinstance(size, Failure):
            return size
        width = max(1, (region.right - region.left) * size[0] // 1000)
        height = max(1, (region.bottom - region.top) * size[1] // 1000)
        larger = (width * MOST_ENLARGED, height * MOST_ENLARGED)
        return _blank((width, height), larger if _fits(larger) else (width, height))


def _size_of(data: bytes) -> tuple[int, int] | Failure:
    if len(data) > MOST_IMAGE_BYTES:
        return _failure("too_large", "too_many_bytes")
    if not data.startswith(_SIGNATURE):
        return _failure("invalid_input", "not_an_image")
    if not data.endswith(_chunk(b"IEND", b"")):
        return _failure("invalid_input", "damaged")
    width, height = struct.unpack_from(">II", data, _SIZE_AT)
    if width * height > MOST_IMAGE_PIXELS:
        return _failure("too_large", "too_many_pixels")
    return width, height


def _blank(before: tuple[int, int], wanted: tuple[int, int]) -> PreparedImage:
    width, height = _shrunk(*wanted)
    drawn = white_png(width, height)
    return PreparedImage(drawn, "image/png", width, height, width < before[0])


def _shrunk(width: int, height: int) -> tuple[int, int]:
    by = 1
    while True:
        size = max(IMAGE_SQUARE, width // by), max(IMAGE_SQUARE, height // by)
        if _fits(size):
            return size
        by += 1


def _fits(size: tuple[int, int]) -> bool:
    return max(size) <= MOST_IMAGE_SIDE and image_squares(*size) <= MOST_IMAGE_SQUARES


def white_png(width: int, height: int) -> bytes:
    """Give a white PNG of this size."""
    # One grey byte a pixel, and a byte before each row for its filter.
    rows = (b"\0" + b"\xff" * width) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"".join(
        (
            _SIGNATURE,
            _chunk(b"IHDR", header),
            _chunk(b"IDAT", zlib.compress(rows, 1)),
            _chunk(b"IEND", b""),
        )
    )


def _chunk(name: bytes, body: bytes) -> bytes:
    checked = name + body
    return (
        struct.pack(">I", len(body)) + checked + struct.pack(">I", zlib.crc32(checked))
    )


def _failure(kind: FailureKind, problem: str) -> Failure:
    message = f"The fake can't open this image: {problem}."
    return Failure(kind, "none", message, _SOURCE, detail={"problem": problem})
