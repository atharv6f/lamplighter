"""An image preparer that opens nothing: it reads a PNG's size and draws a blank."""

import struct
import zlib

from lamplighter.ports import (
    IMAGE_SQUARE,
    MOST_IMAGE_BYTES,
    MOST_IMAGE_PIXELS,
    MOST_IMAGE_SIDE,
    MOST_IMAGE_SQUARES,
    Failure,
    FailureKind,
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
        if len(data) > MOST_IMAGE_BYTES:
            return _failure("too_large", "too_many_bytes")
        if not data.startswith(_SIGNATURE):
            return _failure("invalid_input", "not_an_image")
        if not data.endswith(_chunk(b"IEND", b"")):
            return _failure("invalid_input", "damaged")
        width, height = struct.unpack_from(">II", data, _SIZE_AT)
        if width * height > MOST_IMAGE_PIXELS:
            return _failure("too_large", "too_many_pixels")
        width, height = _shrunk(width, height)
        return PreparedImage(_white_png(width, height), "image/png", width, height)


def _shrunk(width: int, height: int) -> tuple[int, int]:
    by = 1
    while True:
        size = max(IMAGE_SQUARE, width // by), max(IMAGE_SQUARE, height // by)
        if max(size) <= MOST_IMAGE_SIDE and image_squares(*size) <= MOST_IMAGE_SQUARES:
            return size
        by += 1


def _white_png(width: int, height: int) -> bytes:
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
