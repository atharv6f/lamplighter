"""The port for the image preparer: it makes any image safe and right to send."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.model import ImagePart

type ImageMediaType = Literal["image/png", "image/jpeg"]

# A model sees an image in squares of 28 pixels and pays one token for each.
# These are the largest sizes Claude takes without shrinking the image itself
# (https://platform.claude.com/docs/en/build-with-claude/vision). An image
# within them is the same pixels to the model as to you.
IMAGE_SQUARE = 28
MOST_IMAGE_SIDE = 2576
MOST_IMAGE_SQUARES = 4784
# An image this long or this large is refused before it is opened up. A phone's
# 48 megapixel photo fits, and a small file that unpacks to fill the memory
# does not.
MOST_IMAGE_BYTES = 50_000_000
MOST_IMAGE_PIXELS = 100_000_000
# Claude takes 10 MB for one image as base64, which adds a third.
MOST_PREPARED_BYTES = 7_400_000
# A part of an image is made at most this many times larger. More adds tokens
# and no detail.
MOST_ENLARGED = 2


@dataclass(frozen=True, slots=True)
class PreparedImage:
    """An image written new, ready for any model: its bytes, format and size.

    `shrunk` says that the image it was made from has more detail.
    """

    data: bytes
    media_type: ImageMediaType
    width: int
    height: int
    shrunk: bool


@dataclass(frozen=True, slots=True)
class ImageRegion:
    """A part of an upright image, in thousandths of its width and its height.

    `left` is less than `right` and `top` less than `bottom`, each from 0 to
    1,000.
    """

    left: int
    top: int
    right: int
    bottom: int


class ImagePreparer(Protocol):
    """Turns the bytes of an image from anywhere into one a model can be sent.

    Callers can rely on this:

    - It takes PNG, JPEG, WebP and GIF, and goes by the bytes, never by a name.
      Of an image that moves it takes the first frame.
    - What it gives is a PNG or a JPEG that every model provider reads. No byte
      of the original is copied into it, so a photo's place and camera, and
      anything hidden beside the pixels, are gone.
    - It is upright, in sRGB colours, and white where the original was see
      through.
    - Each side is from 28 to 2,576 pixels, it covers at most 4,784 squares of
      28 pixels, and it is at most 7,400,000 bytes.
    - It is shrunk only when it does not fit those sizes, with its shape kept,
      and never enlarged. A side under 28 pixels gets white added at the right
      or the bottom, so a pixel keeps its place.
    - A part of an image is cut from it at its full size, then made up to twice
      as large where that fits, and is within the same sizes as a whole one.
    - The same bytes give the same image each time, so a call may be made again
      after a kill. It changes nothing.
    - A Failure is `too_large` for more than 50,000,000 bytes or 100,000,000
      pixels, `invalid_input` for bytes that are no such image, a damaged one
      or one made to take forever, and `unavailable` when the preparer itself
      could not run. Only the last is worth trying again.
    - An expected failure is never raised, and a cancelled call leaves nothing
      running.
    """

    async def prepare(self, data: bytes) -> PreparedImage | Failure:
        """Prepare one image."""
        ...

    async def prepare_part(
        self, data: bytes, region: ImageRegion
    ) -> PreparedImage | Failure:
        """Prepare one part of an image, to be seen from closer."""
        ...


# Prepares an image that came in and keeps its file, for a message or a
# tool's result to name.
type KeepImage = Callable[[bytes], Awaitable[ImagePart | Failure]]
# Does the same for a part of an image that was kept before.
type KeepImagePart = Callable[[ImagePart, ImageRegion], Awaitable[ImagePart | Failure]]


def image_squares(width: int, height: int) -> int:
    """Count the squares of 28 pixels that cover an image, one token each."""
    return -(-width // IMAGE_SQUARE) * -(-height // IMAGE_SQUARE)
