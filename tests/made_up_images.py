"""Images made up for the tests of what opens them. Every pixel is drawn here."""

# Pillow's types name numpy's, which is not installed.
# pyright: reportUnknownMemberType=false

import io
import os
import struct
import zlib

from PIL import Image, ImageDraw


def written(image: Image.Image, form: str, **options: object) -> bytes:
    """Give the image's bytes in one format."""
    out = io.BytesIO()
    image.save(out, form, **options)
    return out.getvalue()


def png(width: int, height: int, colour: str = "steelblue") -> bytes:
    """Give a plain PNG of this size."""
    return written(Image.new("RGB", (width, height), colour), "PNG")


def noise(width: int, height: int) -> Image.Image:
    """Give an image no format can make small."""
    return Image.frombytes("RGB", (width, height), os.urandom(width * height * 3))


def two_halves(width: int, height: int) -> Image.Image:
    """Give an image that is red on the left and blue on the right."""
    image = Image.new("RGB", (width, height), "red")
    ImageDraw.Draw(image).rectangle((width // 2, 0, width, height), fill="blue")
    return image


def claiming_png(width: int, height: int) -> bytes:
    """Give a PNG of a few bytes whose header claims any size."""
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunks = (b"IHDR", header), (b"IDAT", zlib.compress(b"\0" * 1000)), (b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(body))
        + name
        + body
        + struct.pack(">I", zlib.crc32(name + body))
        for name, body in chunks
    )
